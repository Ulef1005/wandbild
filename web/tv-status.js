// The TV status (CO25): what each TV does now, at the top of the preview pane. Read-only: it only GETs /api/v1/displays and
// our own pictures, and never asks a TV for anything. It is always the TV now, also when the pane previews another
// time with ?at=. The look is CO25's, approved as S5 with PP06 and PP07.
import { html, useState, useEffect } from './vendor/htm-preact-3.1.1.module.js';

const REFRESH = 60_000;  // the engine checks once a minute
const time = iso => (iso ? iso.slice(11, 16) : '');
const WORDS = { art: 'Art Mode', off: 'TV off' };
// Made new for each use: one vnode object is never mounted in two bars at once.
const BOX = {
  art: () => html`<span class="art-mode">Art Mode</span>`,
  off: () => html`<span class="tv-off">Off</span>`,
  tv: () => html`<span class="tv-off">Normal TV</span>`,
  unknown: () => html`<span class="ph">Not known</span>`,
  none: () => html`<span class="ph">No answer</span>`,
};
// The token goes only to this app's own origin.
const ours = src => { try { return new URL(src, location.origin).origin === location.origin; } catch { return false; } };

// Our picture, read with the token: the picture route sits behind it, so an <img src> cannot load it.
function Thumbnail({ token, src, alt }) {
  const [url, setUrl] = useState(null);  // null while loading, '' when the picture cannot be read
  useEffect(() => {
    const controller = new AbortController();
    let made = null;
    let current = true;  // a picture that arrives after the screen changed is never shown
    setUrl(null);
    if (!ours(src)) { setUrl(''); return undefined; }
    fetch(src, { headers: { Authorization: `Bearer ${token}` }, signal: controller.signal })
      .then(response => { if (!response.ok) throw new Error('No picture'); return response.blob(); })
      .then(blob => { if (current) { made = URL.createObjectURL(blob); setUrl(made); } })
      .catch(() => { if (current) setUrl(''); });
    return () => { current = false; controller.abort(); if (made) URL.revokeObjectURL(made); };
  }, [token, src]);
  if (url === '') return BOX.unknown();
  return url ? html`<img src=${url} alt=${alt} />` : html`<span class="ph">Loading</span>`;
}

// One TV's bar. titles maps a screen id to its title, from the preview's timeline.
export function describe(tv, titles = {}, previewFailed = false) {
  const name = id => (Object.hasOwn(titles, id) && titles[id]) || (Object.hasOwn(WORDS, id) && WORDS[id]) || id;
  // A time that is not known is left out, never shown as a word (design, 2026-12-09).
  const since = [tv.since && `Since ${time(tv.since)}`, tv.last_answer && `TV answered ${time(tv.last_answer)}`]
    .filter(Boolean).join(' · ');
  const works = previewFailed ? '' : 'The preview still works.';  // only when it is true
  if (tv.shown === 'never') return { loading: true };  // before the first check: the loading box, no lines
  if (tv.shown === 'no-answer' || tv.stale) {
    const last = tv.last_answer ? `Last answer ${time(tv.last_answer)}.` : '';
    return { box: 'none', title: 'The TV does not answer', line: [last, works].filter(Boolean).join(' '), error: true };
  }
  const mismatch = tv.mismatch ? `Not as planned: the playlist says ${name(tv.screen_expected)}` : '';
  if (tv.shown === 'tv') return { box: 'tv', title: 'Normal TV, Wandbild waits', line: since };
  if (tv.shown === 'unknown') return { box: 'unknown', title: 'Something else', line: since, mismatch };
  if (tv.shown === 'art' || tv.shown === 'off') return { box: tv.shown, title: name(tv.shown), line: since, mismatch };
  return { box: null, title: name(tv.shown), line: since, mismatch, picture: tv.picture };
}

// The approved loading box (CO05) with no lines: before the first answer, and while /api/v1/displays cannot be read.
function Waiting({ label }) {
  return html`<div class="status"><section class="tvstate" aria-label=${label}>
    <div class="tv"><span class="ph">Loading</span></div></section></div>`;
}

function Bar({ tv, token, titles, previewFailed }) {
  const bar = describe(tv, titles, previewFailed);
  if (bar.loading) return html`<${Waiting} label=${`TV status, ${tv.name}`} />`;
  const box = bar.box ? BOX[bar.box]()
    : bar.picture ? html`<${Thumbnail} token=${token} src=${bar.picture} alt=${bar.title} />` : BOX.unknown();
  return html`<div class=${bar.error ? 'status err' : 'status'} role=${bar.error ? 'alert' : undefined}>
    <section class="tvstate" aria-label=${`TV status, ${tv.name}`}>
      <div class="tv">${box}</div>
      <p><b>${bar.title}</b>${bar.line && html`<small>${bar.line}</small>`}${bar.mismatch && html`<span class="off">${bar.mismatch}</span>`}</p>
    </section>
  </div>`;
}

export function TvStatus({ token, titles, previewFailed = false }) {
  const [tvs, setTvs] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const load = () => fetch('/api/v1/displays', { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', signal: controller.signal })
      .then(response => { if (!response.ok) throw new Error('TV status failed'); return response.json(); })
      .then(body => { if (!controller.signal.aborted) { setTvs(body.displays); setFailed(false); } })
      .catch(() => { if (!controller.signal.aborted) { setTvs(null); setFailed(true); } });  // never an old picture as current
    load();
    const timer = setInterval(load, REFRESH);
    return () => { controller.abort(); clearInterval(timer); };
  }, [token]);
  // Not read yet, or /api/v1/displays cannot be read: the loading box, so the bar keeps its place and claims nothing (design).
  if (failed || !tvs) return html`<${Waiting} label="TV status" />`;
  return tvs.map(tv => html`<${Bar} key=${tv.id} tv=${tv} token=${token} titles=${titles} previewFailed=${previewFailed} />`);
}
