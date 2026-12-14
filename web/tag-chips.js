// A picture's tags as chips (frames 14 and 58, #365): main tags filled, other tags outlined with a dot in the topic's
// colour. The outline alone tells a screen reader nothing, so an other tag also says "other tag", hidden from the eye.
import { html } from './vendor/htm-preact-3.1.1.module.js';

const HIDDEN = 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap';

export const TagChips = ({ card, shade, colourOf }) => html`<div class="tgs">
  ${(card.words || []).map(name => html`<span class=${'tg ' + shade(colourOf[name])} key=${name}>${name}</span>`)}
  ${(card.also || []).filter(name => !(card.words || []).includes(name)).map(name => html`<span class=${'tg oth ' + shade(colourOf[name])} key=${'other-' + name}>${name}<span style=${HIDDEN}>, other tag</span></span>`)}</div>`;
