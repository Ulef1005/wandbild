// Talking to the server. Every failure becomes an Error whose message can be shown to a person.
import { useCallback, useEffect, useRef, useState } from '/vendor/htm-preact-3.1.1.module.js';

export async function api(method, path, body, more = {}) {
  let answer;
  try {
    answer = await fetch(`/api/v1${path}`, {
      method, headers: { 'X-Wandbild': '1', ...more, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error('Wandbild does not answer. Check that you are on your home network.');
  }
  const data = await answer.json().catch(() => ({}));
  if (answer.status === 401 && path !== '/session' && path !== '/password') dispatchEvent(new Event('signed-out'));
  if (!answer.ok) throw new Error(data.error || 'That did not work. Try again.');
  return data;
}
export const get = path => api('GET', path);

/** One file with its progress, 0 to 1. fetch cannot tell how much was sent. */
export function send(file, { tags, isPrivate }, onProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', '/api/v1/pictures');
    request.setRequestHeader('X-Wandbild', '1');
    request.setRequestHeader('X-File-Name', encodeURIComponent(file.name));
    request.setRequestHeader('X-Private', isPrivate ? '1' : '0');
    request.setRequestHeader('X-Tags', tags.map(encodeURIComponent).join(','));
    request.upload.onprogress = event => event.lengthComputable && onProgress(event.loaded / event.total);
    request.onerror = () => reject(new Error('The connection was lost.'));
    request.onload = () => {
      let data = {};
      try { data = JSON.parse(request.responseText); } catch { /* told below */ }
      if (request.status === 200) resolve(data);
      else reject(new Error(data.error || 'This picture was not added.'));
    };
    request.send(file);
  });
}

/** A backup with its progress. `started` gets the request, so it can be broken off. */
export function sendBackup(file, ticket, onProgress, started) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', '/api/v1/restore');
    request.setRequestHeader('X-Wandbild', '1');
    request.setRequestHeader('X-Ticket', ticket);
    request.upload.onprogress = event => event.lengthComputable && onProgress(event.loaded / event.total);
    request.onerror = () => reject(new Error('The connection was lost. Nothing was changed.'));
    request.onload = () => {
      let data = {};
      try { data = JSON.parse(request.responseText); } catch { /* told below */ }
      if (request.status === 200) resolve(data);
      else reject(new Error(data.error || 'This backup was not accepted. Nothing was changed.'));
    };
    started(request);
    request.send(file);
  });
}

/** Loads a path: [data, error, reload, put]. Again on every `reload()`, and every `every` ms while the page is visible. */
export function useLoad(path, every = 0) {
  const [state, set] = useState({ data: null, error: null });
  const last = useRef(0);
  const reload = useCallback(async () => {
    if (!path) return;
    const mine = ++last.current; // a slow answer never replaces a newer one
    const keep = next => { if (mine === last.current) set(next); };
    try { const data = await get(path); keep({ data, error: null }); } catch (error) { keep(old => ({ data: old.data, error: error.message })); }
  }, [path]);
  useEffect(() => { set({ data: null, error: null }); reload(); }, [reload]);
  useEffect(() => {
    if (!every) return undefined;
    const tick = () => document.visibilityState === 'visible' && reload();
    const timer = setInterval(tick, every);
    document.addEventListener('visibilitychange', tick);
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', tick); };
  }, [reload, every]);
  /** Changes what is shown without asking the server again. An answer still on its way is older and does not count. */
  const put = useCallback(update => { last.current += 1; set(old => ({ ...old, data: update(old.data) })); }, []);
  return [state.data, state.error, reload, put];
}

export const image = (picture, size = 'small') => `/api/v1/pictures/${picture.sha}/${size}.jpg`;
