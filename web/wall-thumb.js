import { html } from './vendor/htm-preact-3.1.1.module.js';
import { useThumb, useNear } from './thumb.js';
import { layout } from './picture.js';

// A Vault card's picture as it would hang on the wall (#424, frames 14 and 105): the miniature of the Art settings
// preview, drawn from the shared settings and the card's own framing. The picture is placed by the same `layout` the
// Picture page uses; a card whose mat is 0 shows edge to edge (no mat means no frame, #431). Nothing here is fetched
// but the thumbnail: the settings come from the page.
const WALL_PAINT = { white: '#FFFFFF', 'warm-grey': '#E4E0DA', slot: 'var(--wb-day)' };  // the walls of design/components/components.css
const MAT = '#E8E2D4';
const HEX = /^#[0-9a-fA-F]{6}$/;
const finite = (value, fallback) => typeof value === 'number' && Number.isFinite(value) ? value : fallback;
const positive = (value, fallback) => typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : fallback;

// The settings from GET /api/v1/art-settings, or null when they cannot be read (the cards then show the plain picture).
export function readSettings(body) {
  const found = body && typeof body === 'object' ? body.settings : null;
  if (!found || typeof found !== 'object' || typeof found.wall !== 'string') return null;
  return found;
}

// The miniature itself, from a picture URL (or none yet): `title` names it for a screen reader.
export function WallScreen({ url, card, settings, name, fallback = null, boxRef = null }) {
  const own = card.framing && typeof card.framing === 'object' ? card.framing : null;
  const mat = own ? Math.min(Math.max(finite(own.mat, 0), 0), 0.1) : 0;
  const matColour = own && HEX.test(own.mat_colour) ? own.mat_colour : MAT;
  const focus = Array.isArray(card.focus) ? [finite(card.focus[0], 0.5), finite(card.focus[1], 0.5)] : [0.5, 0.5];
  const place = layout({ w: positive(card.w, 4), h: positive(card.h, 3), mode: own && own.mode === 'fill' ? 'fill' : 'fit',
    zoom: own ? Math.min(Math.max(finite(own.zoom, 1), 1), 1.5) : 1, focus, mat });
  const wall = settings.art_full === 'approved' ? MAT : WALL_PAINT[settings.wall] || WALL_PAINT.white;
  const frame = HEX.test(settings.frame_colour) ? settings.frame_colour : matColour;
  // As the server composes it (#431): a card with framing and a mat of 0 px has no mat and no frame; a card without framing hangs in the house frame.
  const hung = own ? Math.round(mat * 1080) > 0 : true;
  const hang = `position:absolute;inset:${hung ? '7%' : '0'};background:${own && mat > 0 ? matColour : 'none'};overflow:hidden;`
    + (hung ? `border:2px solid ${frame};${settings.shadow_box ? 'box-shadow:0 2px 4px rgba(0,0,0,.35);' : ''}` : '');
  const area = Object.entries(place.area).map(([key, value]) => `${key}:${value}`).join(';');
  const picture = Object.entries(place.img).map(([key, value]) => `${key}:${value}`).join(';');
  return html`<div class="tv vt" role="img" aria-label=${name} ref=${boxRef}>
    <div class="scr mat" style=${`position:relative;padding:0;background:${wall}`}>
      <div style=${hang}>${url ? html`<div style=${`position:absolute;overflow:hidden;${area}`}><img src=${url} alt="" style=${`position:absolute;max-width:none;max-height:none;${picture}`} /></div>`
        : fallback && html`<span class="muted" style="position:absolute;inset:0;display:grid;place-content:center">${fallback}</span>`}</div></div></div>`;
}

export function WallMount({ token, card, settings, fallback = null }) {
  const [box, near] = useNear();
  const url = useThumb(token, card.card_id, near);
  return html`<${WallScreen} url=${url} card=${card} settings=${settings} name=${card.title + ', as on the wall'} fallback=${fallback} boxRef=${box} />`;
}

// The same, large and fetched at once: the Vault's preview panel (#425). Its name says which display it is drawn for.
export function WallLarge({ token, card, settings, name, fallback = null }) {
  const url = useThumb(token, card.card_id, true);
  return html`<${WallScreen} url=${url} card=${card} settings=${settings} name=${name} fallback=${fallback} />`;
}
