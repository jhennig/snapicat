// Settings from apps/client/.env, read when the client is built. All are optional.
export const APP_TITLE = import.meta.env.VITE_APP_TITLE || 'snAPIcat'
export const APP_NAME = import.meta.env.VITE_APP_NAME || 'snAPIcat'
// Rows sent to the server in each search request. Smaller requests finish well within web server timeouts.
export const BATCH_SIZE = Number.parseInt(import.meta.env.VITE_BATCH_SIZE, 10) || 100
// The single sign-on logout address, such as /Shibboleth.sso/Logout. Without it, there's no Log out option.
export const LOGOUT_URL = import.meta.env.VITE_LOGOUT_URL || ''
