import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';

// A vault picture's small JPEG (GET /api/v1/pictures/{id}/thumb). An <img src> cannot send the token, so the picture is
// fetched with it and shown from a blob URL; the URL is freed when the picture leaves the screen. At most four are
// fetched at once, so a page of cards does not ask the server for 24 decodes together. No picture (a 404, a failed
// call): `fallback` stays.
const MOST = 4;
const waiting = [];
let active = 0;

function pump() {
  while (active < MOST && waiting.length) {
    const { task, resolve, reject } = waiting.shift();
    active += 1;
    task().then(resolve, reject).finally(() => { active -= 1; pump(); });
  }
}

function limited(task) {
  return new Promise((resolve, reject) => { waiting.push({ task, resolve, reject }); pump(); });
}

export function useThumb(token, id, when = true) {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    let live = true;
    let made = null;
    setUrl(null);
    if (!when) return () => { live = false; };  // not near the screen yet
    limited(async () => {
      if (!live) return null;  // it left the screen while it waited
      const response = await fetch(`/api/v1/pictures/${encodeURIComponent(id)}/thumb`, { cache: 'no-store', headers: { Authorization: `Bearer ${token}` } });
      if (!response.ok) throw new Error('No picture');
      return response.blob();
    }).then(blob => { if (blob && live) { made = URL.createObjectURL(blob); setUrl(made); } }, () => {});
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [token, id, when]);
  return url;
}

export function Thumb({ token, id, alt, fallback = null, when = true }) {
  const url = useThumb(token, id, when);
  return url ? html`<img src=${url} alt=${alt} />` : fallback;
}

// The picture box of a card: its thumbnail is fetched when the box comes within a screen's height of the viewport, and
// stays once fetched, so scrolling a long list does not ask the server for every card (#357).
export function useNear() {
  const box = useRef(null);
  const [near, setNear] = useState(typeof IntersectionObserver === 'undefined');
  useEffect(() => {
    if (near || !box.current) return undefined;
    const watch = new IntersectionObserver(entries => { if (entries.some(entry => entry.isIntersecting)) setNear(true); }, { rootMargin: '600px 0px' });
    watch.observe(box.current);
    return () => watch.disconnect();
  }, [near]);
  return [box, near];
}

export function Mount({ token, id, alt, fallback = null }) {
  const [box, near] = useNear();
  return html`<div class="mount" ref=${box}><${Thumb} token=${token} id=${id} alt=${alt} fallback=${fallback} when=${near} /></div>`;
}
