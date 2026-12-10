// Writes the admin app's approved colour screens (#108): AD01 Slot plan, AD02 Vault, AD03 Picture, AD04 Displays,
// AD05 Templates and AD06 Plug-ins into design/screens/13- to 18-, at 390 and 1440, light and dark; checks every frame at 320, 375, 390 and 1440: no sideways
// scroll, 44 px targets, one filled button, text contrast 4.5. Also exports the menu CO28, the tag pill CO29 and the icons
// for components/build.cjs. Usage: node design/sources/admin/build.cjs <path to the playwright module>.
// The content is invented and the pictures are the public-domain ones in screens/pics/ and blocks/pics/. Approved with
// Ulf's own vault pictures in a private review artifact (deviation W10); those never come into the repo.
const fs = require('fs'), os = require('os'), path = require('path');
const OUT = path.resolve(__dirname, '../../screens'), R = '../../';

const ICON = {
  remove: '<path d="M6 6l12 12M18 6L6 18"/>',
  add: '<path d="M12 5v14M5 12h14"/>',
  done: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  drag: '<path d="M9 6h0M15 6h0M9 12h0M15 12h0M9 18h0M15 18h0" stroke-width="3.5"/>',
  edit: '<path d="M14.5 5.5l4 4L9 19H5v-4z"/>',
  open: '<path d="M9 6l6 6-6 6"/>',
};
const ic = n => `<svg class="ic" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter">${ICON[n]}</svg>`;

// Pictures: public domain, from screens/pics/ and blocks/pics/. Kind: a painting is an Artwork, a print a Poster.
const S = 'sources/screens/pics/', B = 'sources/blocks/pics/';
const PIC = {
  snow: [B + 'snow.jpg', 'Evening Snow at Kambara', 'Poster', '#E8E2D4', ['Woodblock', 'Winter', 'Snow', 'Evening', 'Village'], 'Utagawa Hiroshige', '1833, colour woodblock print', 2400, 1546],
  winter: [S + 'winter.jpg', 'The Boulevard Montmartre on a Winter Morning', 'Artwork', '#D9D3C6', ['Winter', 'City', 'Morning'], 'Camille Pissarro', '1897, oil on canvas'],
  mountain: [B + 'mountain.jpg', 'The Jungfrau', 'Poster', '#F1EDE4', ['Woodcut', 'Winter', 'Mountains'], 'Félix Vallotton', '1892, woodcut'],
  wave: [S + 'wave.jpg', 'The Great Wave', 'Poster', '#E7DEC8', ['Woodblock', 'Sea', 'Waves'], 'Katsushika Hokusai', 'about 1831, colour woodblock print'],
  clouds: [B + 'clouds.jpg', 'Storm Clouds', 'Artwork', '#CEC8BC', ['Clouds', 'Storm', 'Autumn'], 'John Henry Twachtman', '1880, oil on canvas'],
  rain: [B + 'rain.jpg', 'Sudden Shower over Shin-Ōhashi Bridge', 'Poster', '#E5E0D2', ['Woodblock', 'Rain', 'Bridge'], 'Utagawa Hiroshige', '1857, colour woodblock print'],
  twilight: [S + 'twilight.jpg', 'Twilight in the Wilderness', 'Artwork', '#D6CBB8', ['Evening', 'Forest', 'Autumn'], 'Frederic Edwin Church', '1860, oil on canvas'],
  flowers: [B + 'flowers.jpg', 'Flowers in a Glass', 'Artwork', '#D2CABB', ['Spring', 'Flowers'], 'Ambrosius Bosschaert', '1606, oil on copper'],
};
const P = id => { const [f, title, kind, colour, tags, artist, year, w, h] = PIC[id]; return { f, title, kind, colour, tags, artist, year, w, h }; };
// Tag colours: a topic picks one of eight (--wb-tag-1 to -8); these are the defaults.
const TOPIC = { Seasons: 1, Weather: 2, Nature: 3, Doing: 4, Family: 5, Places: 6, Style: 7, 'Family friendly': 8 };
const OF = {}; const put = (t, xs) => xs.forEach(x => { OF[x] = TOPIC[t]; });
put('Seasons', ['Spring', 'Summer', 'Autumn', 'Winter']); put('Weather', ['Sun', 'Clouds', 'Rain', 'Snow', 'Storm', 'Fog']);
put('Nature', ['Mountains', 'Sea', 'Waves', 'Flowers', 'Forest']); put('Doing', ['Skiing', 'Surfing', 'Hiking', 'Cycling']);
put('Family', ['Birthday', 'Christmas', 'Easter', 'Halloween']); put('Places', ['City', 'Village', 'Bridge']);
put('Style', ['Woodblock', 'Woodcut', 'Illustration', 'Photo', 'Abstract', 'Text', 'Map']); OF.Evening = OF.Morning = TOPIC.Seasons;
const pill = (t, extra = '') => `<span class="tg tg-${OF[t] || 7}">${t}${extra}</span>`;

const doc = (title, w, body) => `<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${title} · Wandbild</title><meta name="frame-size" content="${w}"><link rel="stylesheet" href="${R}tokens/tokens.css"><link rel="stylesheet" href="${R}tokens/wandbild-tokens.css"><link rel="stylesheet" href="${R}components/components.css"><link rel="stylesheet" href="${R}components/admin.css"></head><body class="wb">${body}</body></html>\n`;
const GROUPS = [['Plan', ['Slot plan', 'Day types', 'Preview']], ['Art', ['Import', 'Review', 'Vault', 'Selection', 'Tags']], ['Look', ['Templates', 'Art settings']], ['Data', ['Plug-ins', 'Relevance']], ['Setup', ['Start', 'Displays', 'People', 'Settings']]];
const menu = cur => { const g = GROUPS.find(([, xs]) => xs.includes(cur));
  return `<header class="ad-top"><nav class="ad-groups" aria-label="Sections">${GROUPS.map(([n]) => `<button${n === g[0] ? ' aria-current="true"' : ''}>${n}</button>`).join('')}</nav><span class="ad-logo"><img class="on-light" src="${R}logo/lockup.svg" alt="Wandbild"><img class="on-dark" src="${R}logo/lockup-on-dark.svg" alt="Wandbild"></span><button class="ad-acct">[Alex] · Sign out</button></header>
<nav class="ad-sub" aria-label="${g[0]}">${g[1].map(x => `<button${x === cur ? ' aria-current="page"' : ''}>${x}</button>`).join('')}</nav>`; };

// a TV miniature: the white wall, the picture in a frame in its mat colour, grey bars for the data
const fr = id => `<span class="fr" style="--m:${P(id).colour}"><img src="${R}${P(id).f}" alt=""></span>`;
const mini = (tpl, id) => {
  if (tpl === 'off') return '<div class="tv"><div class="tv-off" style="aspect-ratio:16/9">Off</div></div>';
  if (tpl === 'art') return `<div class="tv"><div class="scr mat" style="background:${P(id).colour}">${fr(id)}</div></div>`;
  const art = `<div style="flex:${tpl === 'half' ? 1 : 2};display:flex;justify-content:center">${fr(id)}</div>`;
  const data = tpl === 'half' ? '<div class="cols"><div class="data"><i></i><i></i><i></i></div><div class="data"><i></i><i></i></div></div>' : '<div class="data"><i></i><i></i><i></i><i></i></div>';
  return `<div class="tv"><div class="scr">${art}${data}</div></div>`;
};

// ---------- AD01 Slot plan
const SLOTS = [['Early', '06:00', 'early'], ['Day', '08:00', 'day'], ['Afternoon', '13:00', 'afternoon'], ['Evening', '18:00', 'evening'], ['Night', '22:00', 'night']];
const TYPES = ['School day', 'Free day', 'School holidays', 'Public holiday'];
const C = { // [template, picture, items, relevant items]
  'School day': { Early: ['day', 'snow', 'Today, Weather, Timetables', 2], Day: ['art', 'winter', '', 0], Afternoon: ['art', 'flowers', '', 1], Evening: ['half', 'twilight', 'Tomorrow, Timetables tomorrow, Bin', 2], Night: ['off'] },
  'Free day': { Early: ['art', 'snow', '', 1], Day: ['art', 'mountain', '', 1], Afternoon: ['day', 'wave', 'Weather, Appointments', 2], Evening: ['half', 'twilight', 'Tomorrow, Bin', 2], Night: ['off'] },
  'School holidays': { Early: ['art', 'mountain', '', 1], Day: ['art', 'winter', '', 1], Afternoon: ['day', 'rain', 'Weather, Countdown', 1], Evening: ['half', 'twilight', 'Tomorrow', 2], Night: ['off'] },
  'Public holiday': { Early: ['art', 'snow', '', 1], Day: ['art', 'clouds', '', 1], Afternoon: ['art', 'flowers', '', 1], Evening: ['half', 'twilight', 'Tomorrow', 1], Night: ['off'] },
};
const TPLN = { day: 'Art and the day', half: 'Half and half', art: 'Art only', off: 'TV off' };
const cell = c => `<div class="cell">${mini(c[0], c[1])}<b>${TPLN[c[0]]}</b>${c[2] ? `<div class="items">${c[2]}</div>` : ''}${c[0] !== 'off' ? `<div class="muted">Relevant items: ${c[3] ? 'up to ' + c[3] : 'none'}</div>` : '<div class="muted">Nothing enters</div>'}<button class="btn sm">Edit</button></div>`;
const DAYS = [['Mon 7.', 'School day'], ['Tue 8.', 'Public holiday'], ['Wed 9.', 'School day'], ['Thu 10.', 'School day'], ['Fri 11.', 'School day'], ['Sat 12.', 'Free day'], ['Sun 13.', 'Free day']];
const timeline = `<div class="timeline">${[['Night', 6, 'night'], ['Early', 2, 'early'], ['Day', 5, 'day'], ['Afternoon', 5, 'afternoon'], ['Evening', 4, 'evening'], ['', 2, 'night']].map(([n, h, w]) => `<span class="wall-${w}" style="flex:${h}">${n}</span>`).join('')}</div><div class="ticks muted"><span>0:00</span><span>6:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>`;
const editor = `<section class="panel ed" aria-label="Edit a slot"><h2 class="first">School day, Early</h2>
${mini('day', 'snow')}
<div class="row tight" style="margin-top:var(--tw-s-3)"><select class="grow" aria-label="Template"><option>Art and the day: art 2/3, data 1/3</option><option>Half and half: art 1/2, data in 2 columns</option><option>Art only</option></select><button class="btn sm">Edit templates</button></div>
<p class="muted" style="margin-top:var(--tw-s-2)">Hallway, tomorrow at 06:00. Changes show here before you save. <button class="link">Open in Preview</button></p>
<label class="f">What the TV does</label><div class="range" role="group" aria-label="What the TV does"><button aria-pressed="true">Info</button><button aria-pressed="false">Art only</button><button aria-pressed="false">TV off</button></div>
<label class="f">Information, and where it goes</label>
${[['Weather', 'Weather card', 1, 'Weather'], ['Today', 'Data 1', 1, 'Calendar'], ['Timetables', 'Data 1', 1, 'Timetables'], ['Appointments', 'Data 1', 0, 'Calendar'], ['Bin', 'Data 1', 0, 'Waste collection'], ['Birthdays', 'Data 1', 0, 'Calendar']].map(([x, a, on, src]) => `<div class="itemrow"><label class="chk"><input type="checkbox"${on ? ' checked' : ''}> <span>${x}<span class="src">from ${src} plug-in</span></span></label><select aria-label="Area for ${x}"><option>${a}</option><option>Data 1</option></select></div>`).join('')}
<label class="f">Relevant items: how many may enter</label><div class="range" role="group" aria-label="How many"><button aria-pressed="false">None</button><button aria-pressed="false">1</button><button aria-pressed="true">2</button><button aria-pressed="false">3</button></div>
<label class="f">Which may enter</label><div class="row">${['Football club', 'Bin', 'School', 'Calendar'].map((x, i) => `<label class="chk"><input type="checkbox"${i !== 1 ? ' checked' : ''}> ${x}</label>`).join('')}</div>
<p class="muted">Relevance sets when an item counts and which one wins.</p>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button></div></section>`;
const slotPlan = () => `${menu('Slot plan')}<main class="ad-main">
<div class="note row" style="justify-content:space-between;margin-bottom:var(--tw-s-4)"><p><b>Set-up: 3 of 7 steps done</b>Next: pair a display.</p><button class="btn">Continue set-up</button></div>
<div class="ad-h"><h1>Slot plan</h1><div class="row"><label for="disp" class="muted">Display</label><select id="disp" style="width:auto"><option>Hallway · The Frame</option><option>Living room · The Frame</option></select></div></div>
<div class="week">${DAYS.map(([d, t]) => `<div><b>${d}</b><span class="muted">${t}</span></div>`).join('')}</div>
<p class="muted">Day types come from the calendar plug-in. Shown in this plan:</p>
<div class="row">${['School day', 'Free day', 'School holidays', 'Public holiday', 'Day off'].map((t, i) => `<label class="chk"><input type="checkbox"${i < 4 ? ' checked' : ''}> ${t}</label>`).join('')}</div>
${timeline}
<div class="plan only-d"><div><table class="sp"><thead><tr><th>Slot and start</th>${TYPES.map((t, i) => `<th>${t}${i ? `<label class="chk"><input type="checkbox"${t === 'School holidays' ? ' checked' : ''}> Own times</label>` : '<div class="muted">Times on the left</div>'}</th>`).join('')}</tr></thead>
<tbody>${SLOTS.map(([s, t, w]) => `<tr><th class="slot wall-${w}"><input type="text" value="${s}" aria-label="Slot name"><div class="row tight"><input class="time" type="text" value="${t}" aria-label="Start of ${s}"><button class="icbtn" aria-label="Remove ${s}" title="Remove">${ic('remove')}</button></div></th>${TYPES.map(d => `<td>${cell(C[d][s])}${d === 'School holidays' && s === 'Early' ? '<div class="muted">From 07:30</div>' : ''}</td>`).join('')}</tr>`).join('')}</tbody></table>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn sm">${ic('add')}Add a slot</button><span class="muted">Each slot runs until the next one starts.</span></div></div>${editor}</div>
<div class="only-m" style="margin-top:var(--tw-s-4)"><label class="f" for="dt">Day type</label><select id="dt"><option>School day</option><option>Free day</option><option>School holidays</option><option>Public holiday</option></select>
${SLOTS.map(([s, t, w]) => `<section class="panel slotcard"><div class="wall-${w} row tight"><input type="text" value="${s}" aria-label="Slot name"><input class="time" type="text" value="${t}" aria-label="Start of ${s}"></div><div>${cell(C['School day'][s])}</div></section>`).join('')}
<div class="foot"><button class="btn">${ic('add')}Add a slot</button></div></div>
<p class="muted" style="margin-top:var(--tw-s-4)">Evening follows tomorrow's day type.</p></main>`;

// ---------- AD02 Vault
const KINDS = [['Artwork', 96], ['Poster', 152], ['Photo', 0], ['Drawing', 0]];
const FILTERS = [['Seasons', [['Spring', 31], ['Summer', 44], ['Autumn', 28], ['Winter', 52]]], ['Weather', [['Sun', 22], ['Clouds', 18], ['Rain', 14], ['Snow', 39], ['Storm', 6], ['Fog', 4]]],
  ['Nature', [['Mountains', 41], ['Sea', 27], ['Flowers', 19], ['Forest', 23]]], ['Doing', [['Skiing', 12], ['Surfing', 9], ['Hiking', 7], ['Cycling', 3]]],
  ['Family', [['Birthday', 5], ['Christmas', 14], ['Easter', 4], ['Halloween', 6]]], ['Style', [['Woodblock', 61], ['Illustration', 88], ['Photo', 37], ['Abstract', 12], ['Text', 9], ['Map', 3]]],
  ['Family friendly', [['Yes', 236], ['Check first', 9], ['No', 3]]]];
const few = (n, t) => n < 5 && t !== 'Family friendly';
const vault = () => `${menu('Vault')}<main class="ad-main"><div class="ad-h"><h1>Vault</h1><small>248 pictures</small></div>
<div class="vault"><aside><h2 class="first">Kind</h2><div class="kindkey">${KINDS.map(([k, n]) => `<button class="chip k-${k.toLowerCase()}">${k} · ${n}</button>`).join('')}</div><p class="muted" style="margin-top:var(--tw-s-1)">Photo: family photos from Immich. Drawing: the children's drawings.</p>
<h2>Filter by tag</h2><p class="muted">The number is how many pictures have the tag. <b>Few</b> marks a tag with fewer than 5: rules that use it soon repeat a picture.</p>
${FILTERS.map(([t, xs]) => `<div class="topic"><h3>${t}</h3><div class="chips">${xs.map(([n, c]) => `<button class="chip tg tg-${TOPIC[t]}${few(c, t) ? ' few' : ''}" aria-pressed="${n === 'Winter'}">${n} · ${c}${few(c, t) ? ' · <em>Few</em>' : ''}</button>`).join('')}</div></div>`).join('')}
<label class="chk"><input type="checkbox"> Only Few tags</label></aside>
<section><div class="ad-h" style="margin-bottom:0"><h2 class="first">52 pictures · Seasons › Winter</h2><button class="btn sm">Clear filters</button></div>
<div class="bulk"><span class="muted">2 selected</span><button class="btn sm">${ic('add')}Add a tag</button><button class="btn sm">Remove a tag</button><button class="btn sm">Change kind</button><button class="btn sm">Family friendly</button></div>
<div class="cards">${['snow', 'winter', 'mountain', 'wave', 'clouds', 'rain', 'twilight', 'flowers'].map((id, i) => { const p = P(id);
  return `<article class="card k-${p.kind.toLowerCase()}" aria-label="${p.kind}: ${p.title}"><label class="chk"><input type="checkbox"${i < 2 ? ' checked' : ''}> Select</label><div class="mount"><img src="${R}${p.f}" alt="${p.title}"></div><h3>${p.title}</h3>
<div class="tgs">${p.tags.map(t => pill(t)).join('')}</div><div><button class="btn sm">${ic('edit')}Edit</button></div></article>`; }).join('')}</div>
<div class="foot"><button class="btn">Show more</button></div></section></div></main>`;

// ---------- AD03 Picture (edit)
const picture = () => { const E = P('snow');
  return `${menu('Vault')}<main class="ad-main"><div class="ad-h"><h1>${E.title}</h1><button class="btn sm">Back to the vault</button></div>
<div class="two"><div><div class="mount bigmount"><img src="${R}${E.f}" alt="${E.title}"></div>
<h2>On the wall</h2><p class="muted">Shown 12 times · last Mon 7., Early, Hallway · next Thu 10., Early, by the rule Winter</p>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Pin it</button><button class="btn sm">Show it now</button></div>
<h2>About the file</h2><dl class="meta"><dt>Size</dt><dd>Landscape, ${E.w} × ${E.h}</dd><dt>Mat</dt><dd><span class="sw" style="background:${E.colour}"></span>${E.colour}</dd><dt>Card</dt><dd>Written by the AI, not checked yet</dd><dt>Added</dt><dd>8.12., Art import</dd></dl></div>
<section class="panel"><h2 class="first">Card</h2>
<p class="chk-note"><b>Flagged for review:</b> the museum dates the print 1833; the card said 1832.</p>
<label class="f">Kind</label><div class="range" role="group" aria-label="Kind">${KINDS.map(([x]) => `<button aria-pressed="${x === E.kind}">${x}</button>`).join('')}</div>
<label class="f" for="ti">Title</label><input type="text" id="ti" value="${E.title}">
<label class="f" for="ar">Artist</label><input type="text" id="ar" value="${E.artist}">
<label class="f" for="yr">Year and technique</label><input type="text" id="yr" value="${E.year}">
<label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox"> Show the museum card</label>
<label class="f">Tags</label><div class="chips">${E.tags.map(t => pill(t, `<button class="icbtn" aria-label="Remove ${t}">${ic('remove')}</button>`)).join('')}<button class="chip add">${ic('add')} Add a tag</button></div>
<label class="f">Mood</label><div class="range wrap" role="group" aria-label="Mood">${['Calm', 'Cheerful', 'Cosy', 'Dramatic'].map(x => `<button aria-pressed="${x === 'Calm'}">${x}</button>`).join('')}</div>
<label class="f">Warmth</label><div class="range" role="group" aria-label="Warmth">${['Warm', 'Neutral', 'Cold'].map(x => `<button aria-pressed="${x === 'Cold'}">${x}</button>`).join('')}</div>
<label class="f" for="tx">Text on the picture</label><input type="text" id="tx" value="">
<label class="f">Family friendly</label><div class="range" role="group" aria-label="Family friendly"><button aria-pressed="true">Yes</button><button aria-pressed="false">Check first</button><button aria-pressed="false">No</button></div>
<label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox"> Screenshot or order template (never shown)</label>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button><button class="btn del">Delete from the vault</button></div></section></div></main>`; };

// ---------- AD04 Displays
const displays = () => `${menu('Displays')}<main class="ad-main"><div class="ad-h"><h1>Displays</h1><button class="btn sm">Add a display</button></div>
<div class="disp"><aside><button class="dl" aria-current="true"><b>Hallway</b><span class="muted">The Frame · Art only, Evening Snow at Kambara · answered 07:42</span></button>
<button class="dl"><b>Living room</b><span class="muted">The Frame · TV off until 18:00 (slot plan)</span></button>
<button class="dl"><b>Kitchen</b><span class="err">Not reachable since 07:15</span><span class="muted"> Is the TV on and on the network?</span></button>
<p class="muted">Apple TV and Hisense CanvasTV come later, as their own kinds.</p></aside>
<section><h2 class="first">Hallway</h2>
<div class="status"><section class="tvstate" aria-label="Now on this display"><div class="tv"><div class="scr mat" style="background:${P('snow').colour}">${fr('snow')}</div></div><p><b>Art only · Evening Snow at Kambara</b><small>Slot Early, School day · since 06:00 · answered 07:42</small></p></section></div>
<h2>What happened</h2><table class="t"><tbody>${[['07:42', 'Picture changed: Evening Snow at Kambara (rule Winter)'], ['06:00', 'Slot Early started'], ['05:58', 'Presence sensor woke the display'], ['22:00', 'Slot Night: TV off']].map(r => `<tr><td style="width:72px">${r[0]}</td><td>${r[1]}</td></tr>`).join('')}</tbody></table>
<div class="two"><div><h2>Connection</h2><label class="f" for="k">Kind</label><select id="k"><option>Samsung The Frame</option><option disabled>Apple TV (later)</option></select>
<label class="f" for="ip">Network address</label><input type="text" id="ip" value="192.0.2.60">
<ol class="steps"><li><span>TV on, same network</span><span class="muted done">${ic('done')}Done</span></li><li><span>Pair</span><span class="muted done">${ic('done')}Done</span></li><li><span>Allow with the remote</span><span class="muted done">${ic('done')}Done</span></li></ol>
<p class="muted" style="margin-top:var(--tw-s-2)">The TV reports 3840 × 2160 and Art Mode.</p>
<label class="f" for="rf">Refresh the screen</label><select id="rf"><option>Every 5 min</option><option>Every 1 min</option><option>Every 15 min</option><option>Every hour</option><option>Only when the slot or its data change</option></select>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn sm">Show a test picture</button></div></div>
<div><h2>Own or shared</h2><table class="t"><tbody>${[['Slot plan', 1], ['Slot names and times', 0], ['Art selection rules', 0], ['Art settings', 1]].map(([n, own]) => `<tr><td>${n}</td><td style="width:170px"><div class="range" role="group" aria-label="${n}"><button aria-pressed="${!!own}">Own</button><button aria-pressed="${!own}">Shared</button></div></td></tr>`).join('')}</tbody></table>
<p class="muted" style="margin-top:var(--tw-s-2)">Templates, tags, plug-ins and people are always shared. Own starts as a copy.</p>
<h2>Sensors</h2><table class="t"><tbody>${[['Presence', 'Wakes the display; off after 10 min with nobody'], ['Motion', 'Refreshes the screen at once'], ['Light', 'Brightness follows the room; off below 5 lx']].map(([n, d], i) => `<tr><td><b>${n}</b><div class="muted">${d}</div></td><td style="width:72px"><label class="chk"><input type="checkbox"${i < 2 ? ' checked' : ''}> On</label></td><td style="width:72px"><button class="btn sm">Edit</button></td></tr>`).join('')}</tbody></table>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn sm">Add a sensor</button></div></div></div>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button><button class="btn del">Remove this display</button></div></section></div></main>`;

// ---------- AD05 Templates (WF03): where art and data sit; which data goes where is set per slot
// a template preview: the picture in its frame on the white wall, data areas as labelled boxes, a custom area dashed
const tpv = (id, areas, art = 2, cols = false) => `<div class="tv"><div class="scr tpv"><div style="flex:${art};display:flex;justify-content:center">${fr(id)}</div><div class="tpa${cols ? ' cols2' : ''}">${areas.map(([k, t]) => `<div class="${k}"><span>${t}</span>${k === 'cust' ? '' : '<i></i><i></i><i></i>'}</div>`).join('')}</div></div></div>`;
const USED = t => { const ss = []; for (const d of TYPES) for (const [sl, c] of Object.entries(C[d])) if (c[0] === t) ss.push(`${d} › ${sl}`); return ss; };
const usedBy = t => { const n = USED(t).length; return `Used by ${n} slot${n === 1 ? '' : 's'}`; };
const tpvArt = id => `<div class="tv"><div class="scr mat" style="background:${P(id).colour}">${fr(id)}</div></div>`;
const SPLITS = ['Art 100 %', 'Art 3/4 · Data 1/4', 'Art 2/3 · Data 1/3', 'Art 1/2 · Data 1/2', 'Art 1/3 · Data 2/3'];
const templates = () => `${menu('Templates')}<main class="ad-main"><div class="ad-h"><h1>Templates</h1><button class="btn sm">New template</button></div>
<div class="plan"><section class="panel ed" aria-label="Edit a template"><h2 class="first">Art and the day</h2>
<label class="f" for="tn">Name</label><input type="text" id="tn" value="Art and the day">
<label class="f">Art and data</label><div class="range wrap" role="group" aria-label="Art and data">${SPLITS.map((x, i) => `<button aria-pressed="${i === 2}">${x}</button>`).join('')}</div>
<div class="two"><div><label class="f">Art on the</label><div class="range" role="group" aria-label="Art on the"><button aria-pressed="true">Left</button><button aria-pressed="false">Right</button></div></div>
<div><label class="f">Data columns</label><div class="range" role="group" aria-label="Data columns"><button aria-pressed="true">1</button><button aria-pressed="false" disabled>2</button></div><p class="muted">2 columns from Art 1/2 on.</p></div></div>
<label class="f">Custom design areas</label><div class="tpl row" style="justify-content:space-between"><div><b>Top of the data column, 1/3 high</b><div class="muted">Shows the Weather card from the Weather plug-in</div></div><div class="row tight"><button class="btn sm">Edit</button><button class="btn sm del">${ic('remove')}Remove</button></div></div>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">${ic('add')}Add a custom design area</button></div>
<p class="muted" style="margin-top:var(--tw-s-2)">A custom design area shows one plug-in's own approved design. Without one, or with nothing to show, the area falls back to the standard blocks.</p>
<h2>Preview</h2>${tpv('winter', [['cust', 'Custom: Weather card'], ['d', 'Data 1']])}
<p class="muted" style="margin-top:var(--tw-s-2)">A template only sets where art and data sit. What goes into Data 1, Data 2 or a custom area is set per slot, in Slot plan. Used by: ${USED('day').join(', ')}.</p>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button></div></section>
<aside aria-label="All templates"><h2 class="first">All templates</h2>
${[['Art only', tpvArt('mountain'), usedBy('art')], ['Art and the day', tpv('winter', [['cust', 'Weather'], ['d', 'Data 1']]), usedBy('day'), 1], ['Half and half', tpv('wave', [['d', 'Data 1'], ['d', 'Data 2']], 1, true), usedBy('half')]].map(([n, v, u, cur]) => `<div class="tpl${cur ? ' cur' : ''}">${v}<div class="row" style="justify-content:space-between"><div><b>${n}</b><div class="muted">${u}</div></div><div class="row tight"><button class="btn sm">Edit</button><button class="btn sm del">${ic('remove')}Remove</button></div></div></div>`).join('')}
</aside></div></main>`;

// ---------- AD06 Plug-ins (WF04): every data source, its state, and adding one by its settings
const PLUGS = [['Calendar', 'Standard · Home Assistant calendar · every 1 h', 'ok', '06:40'], ['Weather', 'Code · every 1 h · 2 own designs', 'ok', '06:42'], ['Timetables', 'Code · WebUntis · every 6 h · one login per person', 'ok', '06:00'],
  ['Pollen', 'Config · only when a screen needs it · plain text', 'Old: the 06:40 fetch failed (timeout)', '05:10'], ['Bin days', 'Config · every 24 h', 'ok', '05:00'], ['Birthdays', 'Standard · from People · every 24 h', 'ok', '05:00'],
  ['Energy dashboard', 'Standard · Home Assistant dashboard as a picture · every 1 h', 'ok', '06:40'], ['Family photos', 'Standard · Immich · albums you pick, kind Photo · every 6 h', 'ok', '06:10']];
const plugins = () => `${menu('Plug-ins')}<main class="ad-main"><div class="ad-h"><h1>Plug-ins</h1><button class="btn sm">${ic('add')}Add a plug-in</button></div>
<div class="plan"><section aria-label="All plug-ins">${PLUGS.map(([n, d, st, t], i) => `<button class="dl pl"${i === 3 ? ' aria-current="true"' : ''}><b>${n}</b><span class="muted">${d}</span><span class="${st === 'ok' ? 'muted ok' : 'err'}">${st === 'ok' ? `${ic('done')}Last fetch ${t}` : `${st} · last good ${t}`}</span></button>`).join('')}
<p class="muted">Standard plug-ins come with Wandbild and need only their settings; the Home Assistant ones use the connection in Settings. Code and Config plug-ins are added ones.</p></section>
<section class="panel ed" aria-label="Edit a plug-in"><h2 class="first">Pollen</h2><p class="chk-note">The 06:40 fetch failed (timeout). The TV shows the values from 05:10, the last good fetch, until they are 12 h old.</p>
<label class="f" for="pn">Name</label><input type="text" id="pn" value="Pollen">
<label class="f" for="pu">Address</label><input type="text" id="pu" value="https://api.example.org/pollen?lat=…">
<label class="f" for="ps">Secret, from Settings › Secrets</label><select id="ps"><option>POLLEN_API_KEY</option><option>None</option></select>
<div class="two"><div><label class="f" for="pe">Fetch every</label><select id="pe"><option>1 h</option><option>6 h</option><option>12 h</option><option>24 h</option><option selected>Only when a screen needs it</option></select></div><div><label class="f" for="po">Old after</label><select id="po"><option>12 h</option></select></div></div>
<label class="f">Fields</label><table class="t"><tbody><tr><td class="muted">In the answer</td><td class="muted">Data key</td></tr><tr><td>data.birch</td><td>pollen_birch</td></tr><tr><td>data.grass</td><td>pollen_grass</td></tr></tbody></table>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">${ic('add')}Add a field</button><button class="btn sm">Test fetch</button></div>
<p class="muted" style="margin-top:var(--tw-s-1)">Last test: pollen_birch = 2, pollen_grass = 0.</p>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button><button class="btn del">Remove this plug-in</button></div></section></div></main>`;

const SCREENS = [['13-admin-slot-plan', 'Slot plan', slotPlan], ['14-admin-vault', 'Vault', vault], ['15-admin-picture', 'Picture', picture], ['16-admin-displays', 'Displays', displays], ['17-admin-templates', 'Templates', templates], ['18-admin-plugins', 'Plug-ins', plugins]];
// For components/build.cjs: the menu, a tag pill row and the icon sheet, with the same markup as the screens.
module.exports = { ICON, ic, menu, pill, TOPIC };

if (require.main === module) (async () => {
  if (!process.argv[2]) { console.error('usage: node design/sources/admin/build.cjs <path to the playwright module>'); process.exit(2); }
  const { chromium } = require(path.resolve(process.argv[2]));
  const b = await chromium.launch(); const log = [];
  try {
  for (const [dir, title, page] of SCREENS) for (const theme of ['light', 'dark']) for (const [w, h, keep] of [[390, 844, 1], [1440, 900, 1], [375, 667, 0], [320, 568, 0]]) {
    const name = `${dir}/${theme}${w === 390 ? '' : '-' + w}`, f = keep ? path.join(OUT, name + '.html') : path.join(os.tmpdir(), `wandbild-${dir}-${theme}-${w}.html`);
    fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, doc(title, w, page()).replace(/\.\.\/\.\.\//g, keep ? '../../' : path.resolve(__dirname, '../..') + '/'));
    const p = await b.newPage({ viewport: { width: w, height: h }, colorScheme: theme, deviceScaleFactor: 2 });
    p.on('requestfailed', r => { log.push('missing ' + r.url()); process.exitCode = 1; });
    await p.goto(require('url').pathToFileURL(f).href); await p.evaluate(() => Promise.all([400, 600, 800].map(x => document.fonts.load(`${x} 16px 'Hanken Grotesk'`))));
    const bad = await p.evaluate(() => { const o = []; if (document.documentElement.scrollWidth > innerWidth) o.push('sideways');
      for (const e of document.querySelectorAll('button,select,input[type=text]')) { const q = e.getBoundingClientRect(); if (q.width && q.height < 43.5) o.push('target ' + (e.textContent || e.value || e.tagName).trim().slice(0, 20)); }
      if ([...document.querySelectorAll('.btn.pri')].filter(e => e.offsetParent).length > 1) o.push('two filled buttons');
      const rgb = c => (c.match(/[\d.]+/g) || []).map(Number), lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
      const bgOf = e => { for (; e; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c.length === 3 || (c.length === 4 && c[3] > .5)) return c.slice(0, 3); } return [255, 255, 255]; };
      for (const e of document.querySelectorAll('body *')) { if (!e.offsetParent || e.closest('.scr,.tv,svg')) continue; if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
        if (parseFloat(getComputedStyle(e).fontSize) < 12) o.push('small ' + e.textContent.trim().slice(0, 18));
        const a = lum(rgb(getComputedStyle(e).color)), c = lum(bgOf(e)), cr = (Math.max(a, c) + .05) / (Math.min(a, c) + .05); if (cr < 4.5) o.push('contrast ' + cr.toFixed(1) + ' ' + e.textContent.trim().slice(0, 18)); }
      return [...new Set(o)]; });
    log.push(`${name} ${bad.join('; ') || 'ok'}`); if (bad.length) process.exitCode = 1;
    if (keep) await p.screenshot({ path: path.join(OUT, name + '.png'), fullPage: true, animations: 'disabled' }); else fs.unlinkSync(f);
    await p.close();
  }
  } finally { await b.close(); }
  console.log(log.join('\n'));
})();
