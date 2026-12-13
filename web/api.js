// One place for calls to /api/v1 with the signed-in token. A failed call throws an Error whose `status` is the HTTP
// status and whose message is the server's `detail`, a plain sentence the page may show.
export async function api(token, path, { method = 'GET', body } = {}) {
  const response = await fetch('/api/v1' + path, {
    method, cache: 'no-store',
    headers: { Authorization: `Bearer ${token}`, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data = null;
  try { data = await response.json(); } catch (_) { /* an answer with no body */ }
  if (!response.ok) {
    const error = new Error(typeof data?.detail === 'string' ? data.detail : `The server answered ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return data;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const pad = n => String(n).padStart(2, '0');

// "07:42" for today, "3 Dec" for another day, "never" for none.
export function when(iso, now = new Date()) {
  if (!iso) return 'never';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'never';
  return date.toDateString() === now.toDateString() ? `${pad(date.getHours())}:${pad(date.getMinutes())}` : `${date.getDate()} ${MONTHS[date.getMonth()]}`;
}
