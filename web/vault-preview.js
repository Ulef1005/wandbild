import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { ShowCard } from './show-card.js';
import { WallLarge, readSettings } from './wall-thumb.js';

// The Vault's preview panel (#425, frames 115 and 116): one picture large, as on the display chosen in "Show on" with
// that display's own Art settings (else the house's), then Show it now (#353, `ShowCard`) and a link to the picture's page.
// An Admin chooses the display in ShowCard; Family, who cannot show a picture, sees the first display's look.
const CHEVRON = html`<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M9 6l6 6-6 6"/></svg>`;

export function VaultPreview({ token, card, canEdit, house, onClose, heading, fallback = '' }) {
  const [displays, setDisplays] = useState([]);
  const [display, setDisplay] = useState('');
  const [own, setOwn] = useState({});  // display id -> its Art settings (the house's when it has none of its own)
  useEffect(() => {
    let live = true;
    api(token, '/displays').then(body => {
      if (!live) return;
      const list = Array.isArray(body && body.displays) ? body.displays.filter(row => row && !row.retired_at) : [];
      setDisplays(list); setDisplay(before => before || (list[0] ? String(list[0].id) : ''));
    }).catch(() => {});
    return () => { live = false; };
  }, [token]);
  useEffect(() => {
    if (!display || own[display]) return undefined;  // a failed look (null) is tried again when the display is chosen again
    let live = true;
    api(token, `/displays/${encodeURIComponent(display)}/art-settings`).then(readSettings, () => null).then(found => { if (live) setOwn(before => ({ ...before, [display]: found })); });
    return () => { live = false; };
  }, [token, display]);
  const shown = displays.find(row => String(row.id) === display);
  const settings = (display && own[display]) || house;
  const link = `#/art/vault/${encodeURIComponent(card.card_id)}`;
  return html`<section class="panel vshow" aria-label=${'Preview: ' + card.title} style="margin-bottom:var(--tw-s-3)">
    <div class="ad-h" style="margin-bottom:var(--tw-s-2)"><h2 class="first" ref=${heading} tabindex="-1">${card.title}</h2><button type="button" class="btn sm" onClick=${onClose}>Close</button></div>
    <div class="two" style="align-items:start">
      <div><${WallLarge} token=${token} card=${card} settings=${settings} name=${card.title + ', as on ' + (shown && own[display] ? shown.name : 'the wall')} fallback=${fallback} />
        ${shown && own[display] && html`<p class="muted" style="margin-top:var(--tw-s-1)">As on ${shown.name}, with its Art settings.</p>`}</div>
      <div>${canEdit && html`<${ShowCard} key=${card.card_id} token=${token} id=${card.card_id} always=${true} onDisplay=${setDisplay} />`}
        <div class="row" style="margin-top:var(--tw-s-3)"><a class="btn sm" href=${link}>${CHEVRON}Open the picture</a></div></div></div></section>`;
}
