// Today: what hangs now, why, and what comes next. One display fills the wall; several hang side by side.
import { html, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api, image, useLoad } from './api.js';
import { Button, Empty, Icon, Loading, Row, Sheet, attempt, go, say } from './ui.js';
import { SHOWS, label, status, when, why } from './words.js';

export function Today() {
  const [data, error, reload] = useLoad('/today', 5000);
  if (!data) return html`<${Loading} error=${error} reload=${reload} />`;
  if (!data.displays.length) return html`<header class="top"><h1>Today</h1></header><${Empty} icon="today" title="Where should the art hang?">
    <p>Add a TV, a tablet or any screen with a browser.</p><${Button} kind="main" icon="plus" onClick=${() => go('setup/displays/new')}>Add a display<//><//>`;
  return html`<header class="top"><h1>Today</h1><p>${new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })}</p></header>
    ${error && html`<p class="banner" role="status">${error}</p>`}
    <div class="gallery ${data.displays.length > 1 ? 'many' : ''}">${data.displays.map(display => html`<${Wall} key=${display.id} display=${display} reload=${reload} />`)}</div>
    <div class="notices">${data.new > 0 && html`<${Row} icon="art" title=${`${data.new} new ${data.new === 1 ? 'picture' : 'pictures'}`} text="Say what is on them" onClick=${() => go('art/new')} />`}
    ${data.problems.map(name => html`<${Row} key=${name} icon="puzzle" title=${name} text="This card has a problem" alert onClick=${() => go('setup/cards')} />`)}</div>`;
}

function Wall({ display, reload }) {
  const [choosing, setChoosing] = useState(false);
  const [state, sentence, tone] = status(display);
  const now = display.now || {};
  const { picture } = display;
  const dark = ['resting', 'going_to_sleep', 'off_by_hand', 'rest', 'in_use'].includes(now.state) || ['rest', 'leave'].includes(now.show) || !now.drawn;
  const act = (path, method, body, told) => async () => { await api(method, `/displays/${display.id}/${path}`, body); say(told); await reload(); };
  const pick = id => { setChoosing(false); return attempt(act('hold', 'POST', { picture: id }, `It hangs in a moment on ${display.name}.`)); };
  return html`<article class="wall ${dark ? 'dark-now' : ''}" aria-label=${display.name}>
    <div class="scene"><div class="screen">${dark ? html`<span class="off"><${Icon} name=${now.state === 'in_use' ? 'display' : 'off'} />${state}</span>`
      : html`<img src=${`/api/v1/displays/${display.id}/wall.jpg?v=${now.drawn}`} alt=${now.pictures ? `A collage on ${display.name}` : picture ? `${picture.title || 'A picture'} on ${display.name}` : `Information on ${display.name}`} />`}</div></div>
    <div class="plate">
      <p class="where"><i class="dot ${tone}" />${display.name}<span>${state}</span></p>
      ${picture && !dark && now.pictures ? html`<h2>${now.tag ? label(now.tag) : 'Collage'}</h2><p class="by">A collage of ${now.pictures.length} pictures</p>` : picture && !dark ? html`<h2>${picture.title || 'Untitled'}</h2><p class="by">${[picture.artist, picture.date].filter(Boolean).join(', ')}</p>` : html`<h2>${dark ? state : SHOWS[now.show]?.[0] || state}</h2>`}
      <p class="because">${tone === 'good' && now.why?.kind ? `${why(now.why, now.name)}. ` : ''}${sentence}${/[.!]$/.test(sentence) ? '' : '.'}</p>
      ${display.needs === 'pairing' ? html`<div class="acts"><${Button} kind="main" onClick=${() => go(`setup/displays/${display.id}`)}>Connect the TV<//></div>`
      : html`<div class="acts"><${Button} kind="main" icon="art" onClick=${() => setChoosing(true)}>Choose<//>
        ${display.hold ? html`<${Button} icon="undo" onClick=${act('hold', 'DELETE', undefined, `${display.name} follows the plan again in a moment.`)}>Back to the plan<//>`
        : ['art', 'art_info', 'collage'].includes(now.show) && html`<${Button} icon="shuffle" onClick=${act('another', 'POST', undefined, `Another picture hangs in a moment on ${display.name}.`)}>Another<//>`}
        ${display.hold?.show !== 'rest' && now.state !== 'resting' && html`<${Button} icon="off" aria-label=${`Darken ${display.name}`} title="Go dark" onClick=${act('hold', 'POST', { rest: true, hours: 4 }, `${display.name} goes dark for 4 hours.`)} />`}</div>`}
      ${display.next && html`<p class="next">${display.next_picture && html`<img src=${image(display.next_picture)} alt="" />`}<span><b>${when(display.next.start)}</b> ${display.next.name}
        <small>${display.next_picture ? display.next_picture.title || 'A picture of yours' : display.next.show === 'new' ? 'A new picture' : SHOWS[display.next.show][0]}</small></span></p>`}
    </div>
    ${choosing && html`<${Chooser} title=${`On ${display.name}`} display=${display} onPick=${pick} onClose=${() => setChoosing(false)} />`}</article>`;
}

export function Chooser({ title, display, onPick, onClose }) {
  const [text, setText] = useState('');
  const [data, error, reload] = useLoad('/pictures');
  const words = text.toLowerCase().split(' ').filter(Boolean);
  const found = (data?.pictures || []).filter(picture => (display.shows_private || !picture.private) && words.every(word => `${picture.title} ${picture.artist} ${picture.tags.join(' ')}`.toLowerCase().includes(word)));
  return html`<${Sheet} title=${title} onClose=${onClose} wide><label class="search"><${Icon} name="search" /><input type="search" placeholder="Title, artist or tag" aria-label="Search" value=${text} onInput=${event => setText(event.target.value)} /></label>
    ${!data ? html`<${Loading} error=${error} reload=${reload} />` : html`<div class="grid">${found.map(picture => html`<button type="button" class="tile" key=${picture.id} onClick=${() => onPick(picture.id)}>
      <img src=${image(picture)} alt=${picture.title || 'Untitled picture'} loading="lazy" /></button>`)}</div>${!found.length && html`<p class="note">Nothing found.</p>`}`}<//>`;
}
