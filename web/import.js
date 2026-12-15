import { html, useState, useEffect, useRef } from './vendor/htm-preact-3.1.1.module.js';
import { api, when } from './api.js';

// Art import (AD52 to AD54, frames 65 to 67 and 72, 88 to 92): add pictures or a zip, see each step, resume what an
// outage, a key, the cap or a missing price paused. Admin only: every route is. The server does the work and keeps
// going when the app is closed; this page starts it (POST /imports), watches it (GET /imports/{id}) and resumes it.
const PROVIDER = { anthropic: 'Anthropic', openrouter: 'OpenRouter', 'on-device': 'On the device' };
const MODEL = { 'claude-sonnet-5-5': 'Claude Sonnet 5.5', 'claude-haiku-5-5': 'Claude Haiku 5.5', 'claude-opus-5-5': 'Claude Opus 5.5' };
const AI_KEY = 'AI_API_KEY';
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const ACTIVE = ['queued', 'running'];
const KINDS = [['', 'The AI decides per picture'], ['poster', 'All posters'], ['artwork', 'All artworks'], ['drawing', 'All drawings'], ['photo', 'All photos']];
const eur = n => String(Number(n.toFixed(n < 0.1 ? 3 : 2)));
const say = failure => failure.status ? failure.message : 'Cannot reach the server. Try again when connected.';
const isZip = file => /\.zip$/i.test(file.name) || file.type === 'application/zip' || file.type === 'application/x-zip-compressed';
const plural = (n, one, many) => n === 1 ? one : many;
const day = iso => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : `${d.getDate()} ${SHORT[d.getMonth()]}`; };

// The first paused job of the batch and the totals over all of them.
export function summarise(jobs) {
  const total = { all: 0, skipped: 0, done: 0, waiting: 0, failed: [], paused: null, mat: 0, review: 0 };
  for (const job of jobs) {
    if (!job) continue;
    total.mat += Number(job.with_mat) || 0;
    total.review += Number(job.to_review) || 0;
    for (const item of job.items || []) {
      total.all += 1;
      if (item.state === 'skipped') total.skipped += 1;
      else if (item.state === 'done') total.done += 1;
      else if (item.state === 'failed') total.failed.push({ name: item.name, error: item.error || '' });
      else total.waiting += 1;
    }
    if (job.state === 'paused' && !total.paused) total.paused = job;
  }
  return total;
}

export function Import({ token, canEdit }) {
  const [ai, setAi] = useState(null);             // the AI connection: provider, model, estimate, spent, limits
  const [recent, setRecent] = useState(null);     // the last imports, newest first
  const [kind, setKind] = useState('');           // '' = the AI decides per picture
  const [chosen, setChosen] = useState([]);       // files picked, not yet sent
  const [batch, setBatch] = useState([]);         // ids of the imports on screen
  const [jobs, setJobs] = useState({});           // id -> the import as the server shows it
  const [refused, setRefused] = useState([]);     // files the server turned down: {name, error}
  const [resumed, setResumed] = useState(null);   // {baseline: {id: updated_at}} after a Resume click
  const [showFiles, setShowFiles] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');  // the first load failed: only Try again clears it
  const [tries, setTries] = useState(0);
  const seq = useRef(0);                          // a poll answer older than the last Resume or new batch is dropped
  const [drag, setDrag] = useState(false);
  const [tab, setTab] = useState('files');        // 'files' or 'commons' (frame 68)
  const [query, setQuery] = useState('');         // the Commons search text, a Category: or a File: title
  const [hits, setHits] = useState(null);         // {q, results} as the server answered, or null before a search
  const [looking, setLooking] = useState(false);
  const [lookError, setLookError] = useState(null);  // {title, text} when Commons did not answer
  const [off, setOff] = useState({});             // id -> true for a result the person unchecked
  const [held, setHeld] = useState({});           // id -> true for a result the server found already in the vault while importing
  const looks = useRef(0);                        // a search answer older than the last search is dropped
  const picker = useRef(null), camera = useRef(null), mine = useRef(true);
  useEffect(() => () => { mine.current = false; }, []);

  async function loadRecent(adopt) {
    const answer = await api(token, '/imports');
    if (!mine.current) return;
    const list = Array.isArray(answer && answer.imports) ? answer.imports : [];
    setRecent(list);
    if (adopt) { const running = list.find(row => ACTIVE.includes(row.state) || row.state === 'paused'); if (running) setBatch([running.id]); }
  }
  useEffect(() => {
    let live = true;
    Promise.all([api(token, '/connections/ai'), loadRecent(true)])
      .then(([connection]) => { if (live) { setAi(connection); setLoadError(''); } })
      .catch(failure => { if (live) setLoadError(say(failure)); });
    return () => { live = false; };
  }, [token, tries]);

  const watching = batch.join(',');
  const open = batch.some(id => !jobs[id] || ACTIVE.includes(jobs[id].state)) || (!!resumed && batch.some(id => jobs[id] && jobs[id].state === 'paused' && jobs[id].updated_at === resumed.baseline[id]));
  useEffect(() => {
    if (!batch.length) return undefined;
    let live = true;
    async function poll() {
      const turn = seq.current;
      try {
        const found = await Promise.all(batch.map(id => api(token, `/imports/${id}`)));
        if (live && turn === seq.current) { setJobs(before => ({ ...before, ...Object.fromEntries(found.map(job => [job.id, job])) })); setError(''); }
      } catch (failure) { if (live && turn === seq.current) setError(say(failure)); }
    }
    poll();
    const timer = open ? setInterval(poll, 2000) : null;
    return () => { live = false; if (timer) clearInterval(timer); };
  }, [token, watching, open]);

  function take(list) {
    const files = Array.from(list || []).filter(file => file && file.name);
    if (files.length) { setChosen(files); setError(''); }
  }
  async function start() {
    if (busy || !chosen.length) return;
    setBusy(true);
    const ids = [], bad = [];
    for (const file of chosen) {
      try {
        const response = await fetch(`/api/v1/imports?name=${encodeURIComponent(file.name)}${kind ? `&kind=${kind}` : ''}`, { method: 'POST', cache: 'no-store', headers: { Authorization: `Bearer ${token}` }, body: file });
        const data = await response.json().catch(() => null);
        if (response.ok && data && data.id) ids.push(data.id);
        else { const detail = data && data.detail; bad.push({ name: file.name, error: typeof detail === 'string' ? detail : `The server answered ${response.status}` }); }
      } catch (_) { bad.push({ name: file.name, error: 'Cannot reach the server. Try again when connected.' }); }
    }
    if (!mine.current) return;
    seq.current += 1;
    setBusy(false); setChosen([]); setBatch(ids); setJobs({}); setRefused(bad); setResumed(null); setShowFiles(false);
    try { await loadRecent(false); } catch (_) { /* the list is refreshed at the next visit */ }
  }
  async function resume(job) {
    if (busy) return;
    setBusy(true);
    seq.current += 1;  // an answer to a poll sent before this click is stale
    const baseline = {};
    try {
      const paused = batch.filter(id => jobs[id] && jobs[id].state === 'paused');
      for (const id of paused) {
        const answer = await api(token, `/imports/${id}/resume`, { method: 'POST' });
        baseline[id] = answer.updated_at;  // a pause after this moment is a new one; kept for each job that did resume
        setJobs(before => ({ ...before, [answer.id]: answer }));
      }
      setError('');
    } catch (failure) { setError(say(failure)); }
    if (Object.keys(baseline).length) setResumed(before => ({ baseline: { ...(before ? before.baseline : {}), ...baseline } }));
    seq.current += 1;
    if (mine.current) setBusy(false);
  }
  async function look(event) {
    if (event) event.preventDefault();
    if (looking || busy || !query.trim()) return;
    const turn = ++looks.current;
    setLooking(true); setLookError(null); setHits(null);  // the old pictures never stay beside a new question
    try {
      const answer = await api(token, `/art-search?source=commons&q=${encodeURIComponent(query.trim())}`);
      if (!mine.current || turn !== looks.current) return;
      setHits({ q: answer.q, results: Array.isArray(answer.results) ? answer.results : [] }); setOff({}); setHeld({});
    } catch (failure) {
      if (!mine.current || turn !== looks.current) return;
      const status = failure.status;
      setLookError(status === 429 ? { title: failure.message, text: 'Try again in a minute.' } : status === 422 || status === 401 || status === 403 ? { title: failure.message, text: '' } : { title: 'Wikimedia Commons does not answer.', text: 'Try again later.' });
    }
    if (mine.current && turn === looks.current) setLooking(false);
  }
  async function bring() {
    const wanted = hits.results.filter(hit => !hit.vault && !held[hit.id] && !off[hit.id]);
    if (busy || !wanted.length) return;
    setBusy(true);
    const ids = [], bad = [], already = {};
    for (const hit of wanted) {
      try {
        const response = await fetch(`/api/v1/art-search/import`, { method: 'POST', cache: 'no-store', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ source: 'commons', id: hit.id }) });
        const data = await response.json().catch(() => null);
        if (response.ok && data && data.id) ids.push(data.id);
        else if (response.ok && data && data.skipped === 'duplicate') already[hit.id] = true;  // the vault holds it since the search
        else { const detail = data && data.detail; bad.push({ name: hit.title, error: !response.ok && typeof detail === 'string' ? detail : `The server answered ${response.status}` }); }
      } catch (_) { bad.push({ name: hit.title, error: 'Cannot reach the server. Try again when connected.' }); }
    }
    if (!mine.current) return;
    seq.current += 1;
    setBusy(false); setBatch(ids); setJobs({}); setRefused(bad); setResumed(null); setShowFiles(false);
    setOff(before => ({ ...before, ...Object.fromEntries(wanted.map(hit => [hit.id, true])) }));  // sent: not asked for again by the same click
    setHeld(before => ({ ...before, ...already }));
    try { await loadRecent(false); } catch (_) { /* the list is refreshed at the next visit */ }
  }
  function openOne(id) { seq.current += 1; setBatch([id]); setJobs({}); setRefused([]); setResumed(null); setShowFiles(false); }

  const head = html`<div class="ad-h"><h1>Art import</h1></div>`;
  const problem = (loadError || error) && html`<p class="error" role="alert">${loadError || error}${loadError && html` <button type="button" class="btn sm" onClick=${() => { setLoadError(''); setTries(tries + 1); }}>Try again</button>`}</p>`;
  if (!ai || !recent) return html`<div class="wb"><div class="ad-main">${head}${problem}${!loadError && !error && html`<p class="muted">Loading</p>`}</div></div>`;

  const lim = ai.limits || {};
  const provider = ai.provider, name = PROVIDER[provider] || provider || '';
  const sum = summarise(batch.map(id => jobs[id]));
  const failed = [...refused, ...sum.failed];
  const pausedJob = sum.paused;
  const waits = sum.waiting;
  const still = !!(resumed && pausedJob && pausedJob.updated_at !== resumed.baseline[pausedJob.id]);
  const goesOn = !!resumed && !pausedJob && batch.some(id => jobs[id] && ACTIVE.includes(jobs[id].state));
  const pricesMissing = provider === 'anthropic' && (lim.price_in_eur == null || lim.price_out_eur == null);
  const pictures = chosen.filter(file => !isZip(file)).length, hasZip = chosen.some(isZip);
  const month = new Date(), next = MONTHS[(month.getMonth() + 1) % 12];

  const note = (title, text, buttons) => html`<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>${title}</b></p>
    <p class="muted">${text}</p><div class="row" style="margin-top:var(--tw-s-2)">${buttons}</div></div>`;
  const resumeButton = html`<button type="button" class="btn sm" disabled=${busy} onClick=${resume}>Resume</button>`;
  const link = (label, to) => html`<a class="btn sm" href=${to}>${label}</a>`;
  const pause = () => {
    if (!pausedJob) return null;
    const at = when(pausedJob.updated_at), lead = still ? 'Still paused: ' : '';
    const wait = `Tagging is paused and ${waits} ${plural(waits, 'picture waits', 'pictures wait')}.`;
    switch (pausedJob.pause_reason) {
      case 'key': return note(still ? `${lead}${AI_KEY} was refused at ${at}` : `Not allowed: ${AI_KEY} was refused at ${at}`, `${wait} Replace the value in Settings, then resume here.`, html`${link('Replace the value', '#/setup/settings')}${resumeButton}`);
      case 'cap': return note(still ? `${lead}the monthly cap of ${eur(lim.cap_eur ?? 5)} EUR is reached` : `The monthly cap of ${eur(lim.cap_eur ?? 5)} EUR is reached`, `${wait} It goes on on 1 ${next}, or raise the cap in Settings and resume here.`, html`${link('Raise the cap', '#/setup/settings')}${resumeButton}`);
      case 'no_price': return note(still ? `${lead}the prices of the AI model are missing` : 'The prices of the AI model are missing', `${wait} Set the prices in Settings, under AI for tagging, then resume here.`, html`${link('Set the prices', '#/setup/settings')}${resumeButton}`);
      case 'provider': return note(`${lead}${name} did not answer at ${at}`, `${wait} Resume in a few minutes.`, resumeButton);
      case 'not_set': return note(still ? `${lead}AI for tagging is not set up` : 'AI for tagging is not set up', `${wait} Choose a provider in Settings, under AI for tagging, then resume here.`, html`${link('Set it up', '#/setup/settings')}${resumeButton}`);
      default: return null;
    }
  };

  const commons = tab === 'commons';  // the Commons tab words its progress for pictures from Wikimedia (frames 111 to 113)
  const running = (batch.length > 0 || refused.length > 0) && html`<h2>Running now</h2>
        <table class="t"><thead><tr><td><b>Step</b></td><td><b>Pictures</b></td></tr></thead><tbody>
          <tr><td>${commons ? 'From Wikimedia Commons' : 'Uploaded'}</td><td>${sum.all + refused.length}</td></tr>
          <tr><td>Already in the vault, skipped</td><td>${sum.skipped}</td></tr>
          <tr><td>Mat colour (on the server)</td><td>${sum.mat} of ${Math.max(0, sum.all - sum.skipped - sum.failed.length)}</td></tr>
          <tr><td>Tags, title, artist, Family friendly (AI)</td><td>${sum.done} of ${Math.max(0, sum.all - sum.skipped - sum.failed.length)}</td></tr>
          <tr><td>Need you in Art review</td><td>${sum.review}</td></tr></tbody></table>
        ${!pausedJob && batch.some(id => jobs[id] && ACTIVE.includes(jobs[id].state)) && html`<p class="muted" style="margin-top:var(--tw-s-1)">You can close the app. The import goes on and Art review shows what needs you.</p>`}
        ${failed.length > 0 && html`<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>${failed.length} ${plural(failed.length, 'picture', 'pictures')} could not be ${commons ? 'imported' : 'read'}</b></p>
          <p class="muted">${failed[0].name}${failed.length > 1 ? ` and ${failed.length - 1} more` : ''}. The rest went on.</p>
          <div class="row" style="margin-top:var(--tw-s-2)"><button type="button" class="btn sm" aria-expanded=${showFiles} onClick=${() => setShowFiles(!showFiles)}>${commons ? 'Show the pictures' : 'Show the files'}</button></div>
          ${showFiles && html`<ul>${failed.map(item => html`<li>${item.name}${item.error ? html` <span class="muted">${item.error}</span>` : ''}</li>`)}</ul>`}</div>`}
        ${pause()}
        ${goesOn && html`<p class="done" role="status" style="margin-top:var(--tw-s-3)"><span class="done"><svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span><b>Resumed · ${waits} ${plural(waits, 'picture', 'pictures')} to go</b></p>`}`;
  const model = MODEL[ai.model] || ai.model || '';
  const per = ai.estimate_per_picture_eur;
  const used = ai.spent ? ai.spent.eur : 0;
  const tabs = html`<div class="range" role="tablist" aria-label="Source">${[['files', 'Your files'], ['commons', 'Wikimedia Commons']].map(([key, label]) => html`<button type="button" role="tab" key=${key}
    aria-selected=${tab === key} aria-pressed=${tab === key} onClick=${() => setTab(key)}>${label}</button>`)}</div>`;
  if (tab === 'commons') {
    const results = hits ? hits.results : [];
    const chosenHits = results.filter(hit => !hit.vault && !held[hit.id] && !off[hit.id]);
    const cost = per != null && !pricesMissing ? ` Expected cost: about ${eur(chosenHits.length * per)} EUR.` : '';
    return html`<div class="wb"><div class="ad-main">${head}${tabs}${problem}
      <div class="two" style="margin-top:var(--tw-s-4)"><section><h2 class="first">Find pictures</h2>
        <form onSubmit=${look}><label class="f" for="cq">A file title or a category</label>
          <input type="text" id="cq" value=${query} maxlength="200" onInput=${e => setQuery(e.target.value)} />
          <div class="row" style="margin-top:var(--tw-s-2)"><button type="submit" class="btn sm" disabled=${!canEdit || looking || busy || !query.trim()}>Search</button></div></form>
        <p class="muted" style="margin-top:var(--tw-s-1)">Only public-domain pictures and licences that allow showing them are offered. Each card keeps its licence, author and source link.</p></section>
        <section><h2 class="first">Credit</h2><p>The picture page shows the credit. A template with room shows it on the screen.</p></section></div>
      ${lookError && html`<div class="note err" role="status" style="margin-top:var(--tw-s-3)"><p><b>${lookError.title}</b></p>${lookError.text && html`<p class="muted">${lookError.text}</p>`}</div>`}
      ${hits && results.length === 0 && html`<h2>No pictures found</h2><p class="muted">Check the spelling, or search for a category, for example Category:Paintings of winter.</p>`}
      ${hits && results.length > 0 && html`<h2>${results.length} ${plural(results.length, 'picture', 'pictures')} found</h2>
        <div class="cards">${results.map(hit => html`<article class="card" key=${hit.id}>
          <div class="mount"><img src=${/^https:\/\//.test(hit.thumb || '') ? hit.thumb : undefined} alt=${hit.title || ''} loading="lazy" referrerpolicy="no-referrer" /></div>
          <h3>${hit.title || ''}</h3><p class="muted">${hit.author || ''}</p>
          <p><b>${(hit.licence && hit.licence.name) || ''}</b> · ${hit.author || ''} · Wikimedia Commons</p>
          <div class="row">${hit.vault || held[hit.id] ? html`<span class="muted">Already in the vault</span>`
            : html`<label class="chk"><input type="checkbox" checked=${!off[hit.id]} disabled=${!canEdit || busy} onChange=${e => setOff(before => ({ ...before, [hit.id]: !e.target.checked }))} /> Import</label>`}</div></article>`)}</div>
        ${chosenHits.length > 0 && html`<div class="note" style="margin-top:var(--tw-s-3)"><p><b>${chosenHits.length} selected.${cost}</b></p>
          <div class="row" style="margin-top:var(--tw-s-2)"><button type="button" class="btn sm" disabled=${!canEdit || busy} onClick=${bring}>${chosenHits.length === 1 ? 'Import the picture' : `Import the ${chosenHits.length} pictures`}</button></div></div>`}`}
      ${running}</div></div>`;
  }
  return html`<div class="wb"><div class="ad-main">${head}${tabs}${problem}
    <div class="two" style="margin-top:var(--tw-s-4)"><section><h2 class="first">Add pictures</h2>
      <div class="panel" style=${drag ? 'outline:2px solid currentColor' : ''} onDragOver=${e => { e.preventDefault(); setDrag(true); }} onDragLeave=${() => setDrag(false)}
        onDrop=${e => { e.preventDefault(); setDrag(false); if (canEdit) take(e.dataTransfer && e.dataTransfer.files); }}>
        <p><b>Drop pictures or a zip here</b></p><p class="muted">JPEG, PNG or HEIC, or a zip of them. From the phone: the photo library or the camera.</p>
        <div class="row" style="margin-top:var(--tw-s-2)"><button type="button" class="btn sm" disabled=${!canEdit || busy} onClick=${() => picker.current.click()}>Choose files</button>
          <button type="button" class="btn sm" disabled=${!canEdit || busy} onClick=${() => camera.current.click()}>Take a photo</button></div>
        <input type="file" ref=${picker} multiple accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif,.zip,application/zip" hidden aria-label="Choose files" onChange=${e => { take(e.target.files); e.target.value = ''; }} />
        <input type="file" ref=${camera} accept="image/*" capture="environment" hidden aria-label="Take a photo" onChange=${e => { take(e.target.files); e.target.value = ''; }} /></div>
      <label class="f" id="lKind">Kind</label><div class="range kindpick" role="group" aria-labelledby="lKind">${KINDS.map(([id, text]) => html`<button type="button" key=${id} aria-pressed=${kind === id} disabled=${busy} onClick=${() => setKind(id)}>${text}</button>`)}</div>
      <p class="muted" style="margin-top:var(--tw-s-1)">A mixed batch is fine: the AI sets the kind of each picture, and you change it in Art review. For drawings, Art review asks who drew it.</p>
      ${chosen.length > 0 && html`<div class="note" style="margin-top:var(--tw-s-3)">
        <p><b>${hasZip ? `${chosen.length} ${plural(chosen.length, 'file', 'files')} chosen.` : `${pictures} ${plural(pictures, 'picture', 'pictures')} chosen.`}${!hasZip && per != null && !pricesMissing ? ` Expected cost: about ${eur(pictures * per)} EUR.` : ''}</b></p>
        ${provider && provider !== 'on-device' && html`<p class="muted">One 1024 px copy of each, EXIF removed, goes to ${name}, private cards included. ${eur(used)} of ${eur(lim.cap_eur ?? 5)} EUR are used this month.</p>`}
        <div class="row" style="margin-top:var(--tw-s-2)"><button type="button" class="btn sm" disabled=${busy} onClick=${start}>Start the import</button>
          <button type="button" class="btn sm" disabled=${busy} onClick=${() => setChosen([])}>Cancel</button></div></div>`}
      ${running}
    </section>
    <section><h2 class="first">How it works</h2><ol class="howto"><li>Wandbild skips pictures the vault already has.</li><li>The server finds the mat colour for the frame. A picture always hangs whole.</li>
      <li>The AI writes the tags from your tag list, the title, artist and year, a Family friendly tag, and a proposal for the framing.</li>
      <li>Marked pictures and pictures it is unsure about go to Art review. The rest are ready to show.</li></ol>
      <h2>AI model</h2><p class="muted">${name ? `Uses the AI for tagging in Settings: ${name}${model ? `, ${model}` : ''}.` : 'AI for tagging is not set up.'}${name && per != null && !pricesMissing ? ` About ${eur(per)} EUR a picture.` : ''}${provider && provider !== 'on-device' ? ` One 1024 px copy of each picture, EXIF removed, goes to that provider. Private cards are included. Monthly cap: ${eur(lim.cap_eur ?? 5)} EUR.` : ''}</p>
      ${recent.length > 0 && html`<h2>Last imports</h2>${recent.map(row => html`<div class="panel row" style="justify-content:space-between;margin-bottom:var(--tw-s-2)" key=${row.id}>
        <div><b>${day(row.created_at)} · ${row.total} ${plural(row.total, 'picture', 'pictures')}</b><br /><span class="muted">${row.counts.done} ready${row.counts.skipped ? ` · ${row.counts.skipped} skipped` : ''}${row.counts.failed ? ` · ${row.counts.failed} could not be read` : ''}</span></div>
        <button type="button" class="btn sm" onClick=${() => openOne(row.id)}>Open</button></div>`)}`}</section></div></div></div>`;
}
