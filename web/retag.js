import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api, when } from './api.js';

// Re-tag in the Vault (#472, frames 126 to 143): the AI looks again at pictures already in the vault for some tags. This file is
// the panel under the bulk bar: the question before it starts, the progress while it runs, and every state after (paused,
// stopped, done). The texts are the frames'; the provider's name, the cost and the mode come from the server.
const AI_KEY = 'AI_API_KEY';
const PROVIDER = { anthropic: 'Anthropic', openrouter: 'OpenRouter' };
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const eur = n => String(Number(n.toFixed(n < 0.1 ? 3 : 2)));
const money = n => n.toFixed(2);
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const pictures = n => `${n} ${n === 1 ? 'picture' : 'pictures'}`;
const ACTIVE = ['queued', 'running'];
const day = iso => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : `${d.getDate()} ${SHORT[d.getMonth()]}`; };

// "Fog added to 4, Hiking to 2, Bridge to 1": the tags a run added, most pictures first.
export function addedText(added) {
  const found = Object.entries(added || {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  return found.map(([tag, n], i) => i === 0 ? `${tag} added to ${n}` : `${tag} to ${n}`).join(', ');
}

export function RetagArea({ token, want, onClose, chosen, cards, topics, onChanged }) {
  const [preview, setPreview] = useState(null);
  const [job, setJob] = useState(null);           // the re-tag the page knows: its status with `retag: {tags, mode, added}`
  const [others, setOthers] = useState(0);        // pictures an Art import running or queued still has to tag
  const [seen, setSeen] = useState(0);            // the id of a re-tag that ran while this page was open: its end is shown
  const [gone, setGone] = useState(0);            // the id of a re-tag whose panel was closed
  const [resumed, setResumed] = useState(0);
  const [onSelected, setOnSelected] = useState(false);  // the run is for selected pictures: its end says so
  const [ticked, setTicked] = useState(null);     // the new tags that stay ticked; null: all of them
  const [choosing, setChoosing] = useState(false); // the picker is open (frame 148)
  const [custom, setCustom] = useState(null);      // the tags picked there; null: the question's own list
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const told = useRef(0);
  const current = useRef(0);                   // the job the page follows: a late answer about an older one is dropped
  current.current = job ? job.id : 0;
  const allTags = topics.flatMap(topic => topic.tags.map(item => item.name));

  async function readPreview(loud = true) {
    try { const found = await api(token, '/retag/preview'); setPreview(found); return found; } catch (failure) { if (loud) setError(say(failure)); return null; }
  }
  async function readJob(id) {
    try { const found = await api(token, `/imports/${id}`); if (current.current === 0 || current.current === id) setJob(found); return found; } catch (failure) { setError(say(failure)); return null; }
  }
  useEffect(() => { setChoosing(false); setCustom(null); setTicked(null); }, [want]);
  useEffect(() => { setError(''); readPreview(!!want).then(found => { if (found && found.running) { setSeen(found.running); readJob(found.running); } }); }, [token, want]);
  useEffect(() => {  // while it runs: the status every 2 seconds, and whether an Art import is ahead of it
    if (!job || !ACTIVE.includes(job.state)) return undefined;
    const poll = async () => {
      const found = await readJob(job.id);
      if (found && found.state === 'queued') {
        try {
          const ahead = ((await api(token, '/imports')).imports || []).filter(item => item.source !== 'retag' && item.id < job.id && ACTIVE.includes(item.state));
          setOthers(ahead.reduce((sum, item) => sum + ((item.counts || {}).waiting || 0) + ((item.counts || {}).working || 0), 0));
        } catch (_) { /* the panel stays as it is */ }
      } else setOthers(0);
    };
    poll();
    const timer = setInterval(poll, 2000);
    return () => clearInterval(timer);
  }, [job && job.id, job && job.state]);
  useEffect(() => {  // a run ended: the cards are read again, once
    if (!job || seen !== job.id || ACTIVE.includes(job.state)) return;
    const over = job.state === 'done' || job.state === 'failed';  // a pause is not the end: the run's end is told once it comes
    if (!over || told.current !== job.id) { if (over) told.current = job.id; onChanged(); readPreview(); }
  }, [job && job.id, job && job.state]);

  async function start(body) {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const found = await api(token, '/retag', { method: 'POST', body });
      setJob(found); setSeen(found.id); setGone(0); setResumed(0); setOnSelected(!!body.card_ids); onClose();
    } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }
  async function act(path, then) {
    if (busy || !job) return;
    setBusy(true); setError('');
    try { const found = await api(token, `/imports/${job.id}/${path}`, { method: 'POST' }); setJob(before => ({ ...found, retag: found.retag || (before && before.retag) })); if (then) then(); } catch (failure) { setError(say(failure)); }
    setBusy(false);
  }

  const provider = preview && preview.provider;
  const name = PROVIDER[provider] || provider || '';
  const next = MONTHS[(new Date().getMonth() + 1) % 12];
  const link = (label, to) => html`<a class="btn sm" href=${to}>${label}</a>`;
  const note = (title, text, buttons) => html`<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>${title}</b></p><p class="muted">${text}</p><div class="row" style="margin-top:var(--tw-s-2)">${buttons}</div></div>`;
  const problem = error && html`<p class="error" role="alert">${error}</p>`;

  // A run that is over gives way to the start panel when the admin asks for another; a paused one stays (a second re-tag is refused).
  const ended = job && (job.state === 'done' || job.state === 'failed');
  const shownJob = job && gone !== job.id && seen === job.id && !(ended && want) ? job : null;
  if (shownJob) {
    const counts = shownJob.counts || {};
    const total = (shownJob.items || []).length || Object.values(counts).reduce((sum, n) => sum + n, 0);
    const waits = (counts.waiting || 0) + (counts.working || 0);
    const processed = total - waits;
    const added = addedText(shownJob.retag && shownJob.retag.added);
    const close = () => setGone(shownJob.id);
    if (ACTIVE.includes(shownJob.state)) {
      if (shownJob.state === 'queued' && others > 0) {
        return html`<div>${problem}<div class="panel" role="status" style="margin-bottom:var(--tw-s-3)"><h2 class="first">Re-tagging waits for Art import</h2><p class="muted">Art import is tagging ${others} new ${others === 1 ? 'picture' : 'pictures'}. Re-tagging starts after it, with ${pictures(total)}.</p><div class="row"><button type="button" class="btn sm" disabled=${busy} onClick=${() => act('stop')}>Cancel</button></div></div></div>`;
      }
      return html`<div>${problem}${resumed === shownJob.id && shownJob.state === 'queued' && html`<p class="done" role="status"><span class="done"></span><b>Resumed · ${waits} ${waits === 1 ? 'picture' : 'pictures'} to go</b></p>`}
        <div class="panel" role="status" style="margin-bottom:var(--tw-s-3)"><h2 class="first">Re-tagging: ${processed} of ${pictures(total)}</h2><progress max=${total} value=${processed}></progress>
          ${added && html`<p>So far: ${added}.</p>`}<p class="muted">You can close the app. Re-tagging goes on.</p>
          <div class="row"><button type="button" class="btn sm" disabled=${busy} onClick=${() => act('stop')}>Stop</button></div></div></div>`;
    }
    if (shownJob.state === 'paused') {
      const resume = html`<button type="button" class="btn sm" disabled=${busy} onClick=${() => act('resume', () => setResumed(shownJob.id))}>Resume</button>`;
      const at = when(shownJob.updated_at);
      const left = `Re-tagging is paused after ${processed} of ${pictures(total)}, and ${waits} wait.`;
      switch (shownJob.pause_reason) {
        case 'stopped': return html`<div>${problem}<div class="panel" role="status" style="margin-bottom:var(--tw-s-3)"><h2 class="first">Re-tagging stopped after ${processed} of ${pictures(total)}</h2>
          <p class="muted">You stopped it. The tags added so far stay. Resume to go on with the other ${waits}.</p><div class="row">${resume}<button type="button" class="btn sm" onClick=${close}>Close</button></div></div></div>`;
        case 'key': return html`<div>${problem}${note(`Not allowed: ${AI_KEY} was refused at ${at}`, `${left} Replace the value in Settings, then resume here.`, html`${link('Replace the value', '#/setup/settings')}${resume}`)}</div>`;
        case 'cap': return html`<div>${problem}${note(`The monthly cap of ${eur((preview && preview.cap_eur) ?? 5)} EUR is reached`, `Re-tagging stopped after ${processed} of ${pictures(total)}. It goes on on 1 ${next}, or raise the cap in Settings and resume here.`, html`${link('Raise the cap', '#/setup/settings')}${resume}`)}</div>`;
        case 'no_price': return html`<div>${problem}${note('The prices of the AI model are missing', `${left} Set the prices in Settings, under AI for tagging, then resume here.`, html`${link('Set the prices', '#/setup/settings')}${resume}`)}</div>`;
        case 'provider': return html`<div>${problem}${note(`${name || 'The provider'} did not answer at ${at}`, `${left} Resume in a few minutes.`, resume)}</div>`;
        case 'not_set': return html`<div>${problem}${note('AI for tagging is not set up', `${left} Choose a provider in Settings, under AI for tagging, then resume here.`, html`${link('Set it up', '#/setup/settings')}${resume}`)}</div>`;
        default: return null;
      }
    }
    if (shownJob.state === 'done') {
      const failedItems = (shownJob.items || []).filter(item => item.state === 'failed');
      if (failedItems.length) {
        const titles = failedItems.map(item => (cards.find(card => card.card_id === item.card_id) || {}).title || item.card_id);
        return html`<div>${problem}${note(`${pictures(failedItems.length)} could not be re-tagged`, `They stay as they were: ${titles.join(', ')}.`,
          shownJob.retag && shownJob.retag.tags && html`<button type="button" class="btn sm" disabled=${busy} onClick=${() => start({ tags: shownJob.retag.tags, card_ids: failedItems.map(item => item.card_id) })}>Try them again</button>`)}</div>`;
      }
      const done = (counts.done || 0) + (counts.skipped || 0);
      return html`<div>${problem}<p class="done" role="status"><span class="done"></span><b>Re-tagged ${done} of ${total}${onSelected ? ' selected' : ''} ${total === 1 ? 'picture' : 'pictures'}${added ? ` · ${added}` : ''}</b></p></div>`;
    }
  }

  if (!want) return problem || null;
  if (!preview) return html`<div>${problem}${!error && html`<p class="muted">Loading</p>`}</div>`;

  // Before it starts: the new tags, the whole list (first run, or selected pictures), or nothing new.
  const selectedRun = want === 'selected';
  const first = !selectedRun && preview.since == null;
  const fresh = preview.new || [];
  if (!selectedRun && !first && fresh.length === 0) {
    return html`<div>${problem}<div class="panel" style="margin-bottom:var(--tw-s-3)"><h2 class="first">Re-tag for new tags</h2><p>No tags were added since the last re-tag${preview.since_at ? ` on ${day(preview.since_at)}` : ''}.</p>
      <p class="muted">Add tags in Tags, or select pictures to re-tag them with the whole tag list.</p><div class="row"><a class="btn sm" href="#/art/tags">Open Tags</a><button type="button" class="btn sm" onClick=${onClose}>Close</button></div></div></div>`;
  }
  const ownList = selectedRun || first ? allTags : fresh.filter(tag => !ticked || ticked.includes(tag));
  const picked = custom || ownList;
  const count = selectedRun ? chosen.length : preview.pictures;
  const per = preview.pictures > 0 && provider && provider !== 'on-device' ? preview.estimate_eur / preview.pictures : 0;
  const cost = per * count;
  const left = (preview.cap_eur ?? 5) - (preview.spent_eur ?? 0);
  const over = provider && provider !== 'on-device' && per > 0 && cost > left;
  const body = selectedRun ? { tags: picked, card_ids: chosen } : { tags: picked };
  const pickAll = on => setCustom(on ? allTags : []);
  const pick = tag => setCustom(before => { const now = before || ownList; return now.includes(tag) ? now.filter(item => item !== tag) : [...now, tag]; });
  const toggle = tag => setTicked(before => { const now = before || fresh; return now.includes(tag) ? now.filter(item => item !== tag) : [...now, tag]; });
  const chooser = !selectedRun && html`<div class="row"><button type="button" class="btn sm" aria-expanded=${choosing} onClick=${() => { setChoosing(true); setCustom(before => before || ownList); }}>Choose other tags</button></div>`;
  const ready = !busy && picked.length > 0 && count > 0;
  const modeText = preview.mode === 'replace'
    ? 'Replace the AI\'s tags is on: tags the AI set that no longer fit are taken off. Tags you set yourself always stay, and so do all tags from before the first re-tag. Change this in Settings, under AI for tagging.'
    : 'Tags are only added, never removed. Change this in Settings, under AI for tagging.';
  return html`<div>${problem}<div class="panel" style="margin-bottom:var(--tw-s-3)"><h2 class="first">${selectedRun ? `Re-tag ${chosen.length} selected ${chosen.length === 1 ? 'picture' : 'pictures'}` : 'Re-tag for new tags'}</h2>
    ${choosing ? html`<p>Choose the tags the AI checks every picture for.</p>
        <label class="chk"><input type="checkbox" checked=${picked.length === allTags.length && allTags.length > 0} onChange=${event => pickAll(event.target.checked)} /> Select all</label>
        ${topics.filter(topic => topic.tags.length).map(topic => html`<fieldset key=${topic.id} style="border:0;padding:0;margin:var(--tw-s-2) 0 0"><legend class="row" style="gap:var(--tw-s-2)"><b>${topic.name}</b></legend>
          <div class="row">${topic.tags.map(item => html`<label class="chk" key=${item.name}><input type="checkbox" checked=${picked.includes(item.name)} onChange=${() => pick(item.name)} /> ${item.name}</label>`)}</div></fieldset>`)}`
      : selectedRun ? html`<p>The AI checks them against the whole tag list.</p>`
      : first ? html`<p>The first re-tag: the AI checks every picture against the whole tag list.</p>${chooser}`
      : html`<p>Tags added since the last re-tag${preview.since_at ? ` on ${day(preview.since_at)}` : ''}:</p>
        <div class="row">${fresh.map(tag => html`<label class="chk" key=${tag}><input type="checkbox" checked=${picked.includes(tag)} onChange=${() => toggle(tag)} /> ${tag}</label>`)}</div><p class="muted">Untick a tag to leave it out.</p>${chooser}`}
    ${(() => { const heads = choosing ? `${pictures(count)}, ${picked.length} of ${allTags.length} tags` : pictures(count);
      return provider === 'on-device' ? html`<p><b>${heads}. No cost: the AI runs on the device.</b></p><p class="muted">No picture leaves the house.</p>`
      : provider ? html`<p><b>${heads}. Expected cost: about ${money(cost)} EUR.</b></p><p class="muted">${choosing ? 'The tag count and the cost change as you tick tags. ' : ''}One 1024 px copy of each, EXIF removed, goes to ${name}, private cards included. ${money(preview.spent_eur ?? 0)} of ${eur(preview.cap_eur ?? 5)} EUR are used this month.</p>`
      : html`<p><b>${pictures(count)}.</b></p>`; })()}
    <p class="muted">${modeText}</p>
    ${over && html`<div class="note err" role="alert"><p><b>More than is left of the monthly cap</b></p><p class="muted">${money(Math.max(left, 0))} EUR is left this month. Re-tagging stops at the cap after about ${Math.max(Math.floor(left / per), 0)} pictures and goes on on 1 ${next}, or when you raise the cap.</p></div>`}
    <div class="row"><button type="button" class="btn sm" disabled=${!ready} onClick=${() => start(body)}>Start re-tagging</button>${over && html`<a class="btn sm" href="#/setup/settings">Raise the cap</a>`}<button type="button" class="btn sm" onClick=${onClose}>Cancel</button></div></div></div>`;
}
