"""Sign-in through the web server.

Apache (or another web server) signs people in with campus single sign-on, then forwards
each request to this app with two headers:

- the signed-in username, and optionally their groups
- a shared secret, so the app only trusts headers that came from the web server

The app never sees passwords. See docs/server-installation.md.
"""

import hmac
import os
from dataclasses import dataclass
from typing import FrozenSet, Mapping

SECRET_HEADER = "X-Proxy-Secret"
# Sent by the app's own pages. Other websites can't add it without the app's permission,
# which stops them from sending requests using someone's sign-in.
REQUEST_HEADER = "X-Snapicat-Request"


@dataclass(frozen=True)
class User:
    name: str
    groups: FrozenSet[str]
    # True when DEV_USER is set: sign-in is turned off for local testing
    local_testing: bool = False


class AuthError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _list_setting(name: str) -> FrozenSet[str]:
    return frozenset(item.strip() for item in os.environ.get(name, "").split(",") if item.strip())


def _header_value(headers: Mapping[str, str], name: str) -> str:
    value = (headers.get(name) or "").strip()
    # Apache sends "(null)" when the variable it copies is empty
    return "" if value == "(null)" else value


def check_settings() -> None:
    """Refuse to start with settings that would turn off sign-in on a real server"""
    if os.environ.get("DEV_USER", "").strip() and os.environ.get("AUTH_PROXY_SECRET", ""):
        raise RuntimeError(
            "DEV_USER turns off sign-in and is only for testing on your own computer. "
            "Remove it from the settings: AUTH_PROXY_SECRET is set, so this looks like a server."
        )


def authenticate(headers: Mapping[str, str]) -> User:
    """Return the signed-in user, or raise AuthError"""
    dev_user = os.environ.get("DEV_USER", "").strip()
    if dev_user:
        user = User(dev_user, frozenset(), local_testing=True)
    else:
        secret = os.environ.get("AUTH_PROXY_SECRET", "")
        if not secret:
            raise AuthError(503, "Sign-in isn't set up on the server. Ask the server administrator to set AUTH_PROXY_SECRET.")
        sent = (headers.get(SECRET_HEADER) or "").encode()
        if not hmac.compare_digest(sent, secret.encode()):
            raise AuthError(403, "Requests must come through the web server.")

        name = _header_value(headers, os.environ.get("AUTH_USER_HEADER", "X-Remote-User"))
        if not name:
            raise AuthError(401, "You're not signed in. Reload the page to sign in again.")
        groups_text = _header_value(headers, os.environ.get("AUTH_GROUPS_HEADER", "X-Remote-Groups"))
        groups = frozenset(g.strip() for g in groups_text.replace(";", ",").split(",") if g.strip())
        user = User(name, groups)

    allowed_users = _list_setting("ALLOWED_USERS")
    allowed_groups = _list_setting("ALLOWED_GROUPS")
    if user.local_testing and not allowed_users and not allowed_groups:
        return user
    if (
        "*" in allowed_users
        or user.name.casefold() in {u.casefold() for u in allowed_users}
        or user.groups & allowed_groups
    ):
        return user
    raise AuthError(
        403,
        f"You're signed in as {user.name}, but this account isn't allowed to use snAPIcat. "
        "Ask the server administrator to add it to ALLOWED_USERS or ALLOWED_GROUPS.",
    )
