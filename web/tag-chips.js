// A picture's tags as chips (frames 14 and 58, #365): main tags filled, other tags outlined with a dot in the topic's
// colour. The outline alone tells a screen reader nothing, so an other tag also says "other tag", hidden from the eye.
import { html } from './vendor/htm-preact-3.1.1.module.js';

const HIDDEN = 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap';

const list = value => Array.isArray(value) ? [...new Set(value)] : [];

// With `onPick` (the Vault, #398) each tag is a 44 px button that sets or clears that tag as the filter, `active` being the one
// that filters; without it (Art review) the small pills stay plain labels.
export const TagChips = ({ card, shade, colourOf, onPick, active }) => {
  const mains = list(card.words);
  const others = list(card.also).filter(name => !mains.includes(name));
  if (!onPick) {
    return html`<div class="tgs">
  ${mains.map(name => html`<span class=${'tg ' + shade(colourOf[name])} key=${'main ' + name}>${name}</span>`)}
  ${others.map(name => html`<span class=${'tg oth ' + shade(colourOf[name])} key=${'other ' + name}>${name}<span style=${HIDDEN}>, other tag</span></span>`)}</div>`;
  }
  return html`<div class="tgs flt">
  ${mains.map(name => html`<button type="button" class=${'chip tg ' + shade(colourOf[name])} key=${'main ' + name} aria-pressed=${active === name} onClick=${() => onPick(name)}>${name}</button>`)}
  ${others.map(name => html`<button type="button" class=${'chip tg oth ' + shade(colourOf[name])} key=${'other ' + name} aria-pressed=${active === name} aria-label=${name + ', other tag'} onClick=${() => onPick(name)}>${name}</button>`)}</div>`;
};
