// Sent with every request to the snAPIcat server. The server rejects changes that don't
// include it, so other websites can't send requests using someone's sign-in.
export const REQUEST_HEADERS = { 'X-Snapicat-Request': '1' }
