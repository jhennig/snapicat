# Server installation

This guide installs snAPIcat on a Linux server behind Apache and campus single sign-on, the same way as the CSU textbook adoptions tool. Staff open one web address, sign in on the campus sign-in page, and use the app in their browser.

```
Browser ──HTTPS──> Apache ──────────────────────> snAPIcat (127.0.0.1:8080)
                   1. campus sign-in               3. checks the secret, then
                   2. adds the username,              the allowed users or groups
                      groups and a secret
```

The examples assume RHEL or Rocky Linux, Apache (`httpd`), Shibboleth and the address `https://SERVER/snapicat/`. **Lines marked "Confirm with the server administrator" are guesses based on a typical setup.** Check them before using them.

---

## 1. Before you start

Confirm these with the server administrator:

| Question | Why it matters |
|---|---|
| Which single sign-on does Apache use: Shibboleth, CAS, OpenID Connect or something else? | Changes the `AuthType` lines in step 5 |
| Which value identifies the user, such as `jsmith` or `jsmith@example.edu`? | `ALLOWED_USERS` must use the same form |
| Does sign-in provide groups, and in which attribute? | Lets you allow a group instead of listing usernames |
| Are `mod_proxy`, `mod_proxy_http` and `mod_headers` enabled? Is Apache 2.4.10 or later? | Needed to forward requests and pass the username |
| Is Python 3.12 available? | The server needs exactly Python 3.12 |
| Is Node.js 20 or later available, or will you build the pages on another computer? | Needed to build the client pages |
| Do you have the OCLC WSKey and secret? | Needed for real searches. Without them, you can only use demo mode |

---

## 2. Install the app

Run as root, or with `sudo`:

```sh
useradd --system --home-dir /opt/snapicat --shell /sbin/nologin snapicat
git clone https://github.com/jhennig/snapicat.git /opt/snapicat
cd /opt/snapicat/apps/server
python3.12 -m venv venv
venv/bin/pip install -r requirements.txt
```

Build the client pages. This creates `apps/client/dist`:

```sh
cd /opt/snapicat/apps/client
npx --yes yarn@1.22.22 install --frozen-lockfile --ignore-scripts
npm run build
```

If the server doesn't have Node.js, run the same two commands on another computer and copy `apps/client/dist` to `/opt/snapicat/apps/client/dist`.

Then give the service user access:

```sh
chown -R root:snapicat /opt/snapicat
chmod -R g+rX,o-rwx /opt/snapicat
```

---

## 3. Settings

Create a long random secret. Apache and snAPIcat both need it:

```sh
openssl rand -hex 32
```

Create `/etc/snapicat/snapicat.env`:

```sh
OCLC_WSKEY=your-oclc-wskey
OCLC_SECRET=your-oclc-secret
AUTH_PROXY_SECRET=the-random-secret
# Usernames as Apache sends them, separated by commas. Or use ALLOWED_GROUPS.
ALLOWED_USERS=jsmith,adoe
HOST=127.0.0.1
PORT=8080
```

Protect it, because it holds the OCLC secret:

```sh
chown root:snapicat /etc/snapicat/snapicat.env
chmod 640 /etc/snapicat/snapicat.env
```

**Never set `DEV_USER` or `DEMO_MODE` on the server.** `DEV_USER` turns off sign-in. The app refuses to start if `DEV_USER` and `AUTH_PROXY_SECRET` are both set. For all settings, see [Server](./server.md#2-settings).

---

## 4. Run it as a service

Create `/etc/systemd/system/snapicat.service`:

```ini
[Unit]
Description=snAPIcat
After=network.target

[Service]
User=snapicat
Group=snapicat
WorkingDirectory=/opt/snapicat/apps/server
EnvironmentFile=/etc/snapicat/snapicat.env
ExecStart=/opt/snapicat/apps/server/venv/bin/uvicorn app:app --host 127.0.0.1 --port 8080 --workers 1
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true

[Install]
WantedBy=multi-user.target
```

Use one worker. It handles searches in parallel, and it shares one OCLC token. Then start it and check that it's running:

```sh
systemctl daemon-reload
systemctl enable --now snapicat
curl http://127.0.0.1:8080/health
```

`/health` should show `"oclc_credentials": "configured"` and `"sign_in": "configured"`.

---

## 5. Apache

Create `/etc/httpd/conf.d/snapicat.conf`, and make it readable only by root because it contains the secret (`chmod 600`):

```apache
# Send /snapicat to /snapicat/, so the pages' relative links work
RedirectMatch 301 ^/snapicat$ /snapicat/

<Location "/snapicat/">
    # Campus sign-in. Confirm with the server administrator:
    # use the same lines as the textbook adoptions tool.
    AuthType shibboleth
    ShibRequestSetting requireSession 1
    Require valid-user

    # Pass the signed-in user to snAPIcat. "set" replaces anything the browser sent.
    RequestHeader set X-Remote-User "expr=%{REMOTE_USER}"
    # Optional: groups. Confirm with the server administrator which attribute holds them.
    # RequestHeader set X-Remote-Groups "expr=%{reqenv:isMemberOf}"
    RequestHeader set X-Proxy-Secret "the-random-secret"

    # Large searches can take several minutes
    ProxyPass "http://127.0.0.1:8080/" timeout=900
    ProxyPassReverse "http://127.0.0.1:8080/"
</Location>
```

If SELinux is on, Apache may need permission to connect to the app. Confirm with the server administrator:

```sh
setsebool -P httpd_can_network_connect 1
```

Check the setup and reload Apache:

```sh
apachectl configtest
systemctl reload httpd
```

---

## 6. Check it

1. Open `https://SERVER/snapicat/` and sign in. You should see "Welcome, *your username*".
2. If you see **"You're signed in as ..., but this account isn't allowed"**, copy the username from the message into `ALLOWED_USERS`, then run `systemctl restart snapicat`.
3. If you see **"Requests must come through the web server"**, `X-Proxy-Secret` in the Apache settings doesn't match `AUTH_PROXY_SECRET`.
4. If you see **"You're not signed in"**, Apache isn't passing the username. Check the `RequestHeader set X-Remote-User` line with the server administrator.
5. Search a few rows and export a small file.

Logs: `journalctl -u snapicat` for the app, and Apache's error log for sign-in and proxy problems.

---

## 7. Updates

```sh
cd /opt/snapicat
git pull
apps/server/venv/bin/pip install -r apps/server/requirements.txt
(cd apps/client && npx --yes yarn@1.22.22 install --frozen-lockfile --ignore-scripts && npm run build)
systemctl restart snapicat
```

The client pages and the server must always come from the same version.

---

## Security notes

- **The app only listens on `127.0.0.1`,** so other computers can only reach it through Apache.
- **The secret stops forged usernames:** anyone or anything on the server can connect to port 8080, but without the secret, the app ignores their username header. Keep the secret only in `snapicat.env` and the Apache settings, and change both if it leaks.
- **Allowed users:** if `ALLOWED_USERS` and `ALLOWED_GROUPS` are both empty, no one can use the app. `ALLOWED_USERS=*` allows everyone the campus sign-in lets through, which may be the whole campus.
- **Forged requests from other websites:** the app only accepts changes that include the `X-Snapicat-Request` header, which other websites can't add.
- **Data:** staff's spreadsheets and results are stored in their own browser, not on the server.
