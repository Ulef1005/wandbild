// Writes the admin app's approved colour screens (#108): AD01 Slot plan, AD02 Vault, AD03 Picture, AD04 Displays,
// AD05 Templates, AD06 Plug-ins and the milestone 1 screens AD07 to AD22 (sign-in, Start, Displays, People, Settings, API access) into design/screens/13- to 34-, at 390 and 1440, light and dark; checks every frame at 320, 375, 390 and 1440: no sideways
// scroll, 44 px targets, one filled button, text contrast 4.5. Also exports the menu CO28, the tag pill CO29 and the icons
// for components/build.cjs. Usage: node design/sources/admin/build.cjs <path to the playwright module>.
// The content is invented and the pictures are the public-domain ones in screens/pics/ and blocks/pics/. Approved with
// Ulf's own pictures in a private review; those never come into the repo.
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
put('Style', ['Woodblock', 'Woodcut', 'Illustration', 'Photo', 'Abstract', 'Text', 'Map']); OF.Evening = OF.Morning = TOPIC.Seasons; OF.Calm = 6; // Moods, as in the app
const pill = (t, extra = '') => `<span class="tg tg-${OF[t] || 7}">${t}${extra}</span>`;

// The two kinds of tag: a main tag (the card's `words`: Wandbild picks the picture for it) is filled; an other tag (`also`: seen in the
// picture, never a reason to pick it) is outlined and keeps its topic's colour as a dot.
const OTHER = { snow: ['Village'], winter: ['Morning'], mountain: ['Snow'], clouds: ['Sea'], rain: ['Summer'], twilight: ['Mountains'] };
const oth = (t, extra = '') => `<span class="tg oth tg-${OF[t] || 7}">${t}${extra}</span>`;
const bothTags = id => { const o = OTHER[id] || []; return P(id).tags.filter(t => !o.includes(t)).map(t => pill(t)).join('') + o.map(t => oth(t)).join(''); };
const tagBtn = (t, kind, open) => `<span class="tg${kind ? ' oth' : ''} tg-${OF[t] || 7}"><button class="tgb" aria-expanded="${open === t}">${t}</button><button class="icbtn" aria-label="Remove ${t}">${ic('remove')}</button></span>`;
const moveRow = (t, to) => `<div class="bulk inl"><b>${t}</b><button class="btn sm">${to}</button></div>`;
const addRow = '<div class="bulk inl"><label class="f" for="nt">Tag</label><select id="nt"><option>Choose a tag</option></select><button class="btn sm">Cancel</button></div>';
const tagsPart = v => { const main = ['Woodblock', 'Winter', 'Snow', 'Evening', 'Calm'], add = `<button class="chip add">${ic('add')} Add a tag</button>`, open = v === 'tagmove' ? 'Evening' : '';
  return `<h3 class="tgh">Main tags</h3><p class="muted">Wandbild picks the picture for these tags. Press a tag to move it.</p><div class="chips">${main.map(t => tagBtn(t, 0, open)).join('')}${add}</div>${open ? moveRow(open, 'Move to other tags') : ''}
<h3 class="tgh">Other tags</h3><p class="muted">You can see these in the picture, but Wandbild does not pick it for them.</p><div class="chips">${tagBtn('Village', 1, open)}${add}</div>${v === 'tagadd' ? addRow : ''}`; };

const doc = (title, w, body) => `<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${title} · Wandbild</title><meta name="frame-size" content="${w}"><link rel="stylesheet" href="${R}tokens/tokens.css"><link rel="stylesheet" href="${R}tokens/wandbild-tokens.css"><link rel="stylesheet" href="${R}components/components.css"><link rel="stylesheet" href="${R}components/admin.css"></head><body class="wb">${body}</body></html>\n`;
const GROUPS = [['Plan', ['Slot plan', 'Day types', 'Preview']], ['Art', ['Import', 'Review', 'Vault', 'Selection', 'Tags']], ['Look', ['Templates', 'Art settings']], ['Data', ['Plug-ins', 'Relevance']], ['Setup', ['Start', 'Displays', 'People', 'Settings', 'API access']]];
// A Family user (family = 1) sees every section, Setup without API access, and its name with the role.
// Up to 999 px the header is one row (#323): the mark, the sections and the account box, whose panel holds the name, the role and
// Sign out. `open` shows the panel, `safe` the installed app's safe area at the top, which the app takes from the phone.
const menu = (cur, family, { open, safe } = {}) => { const g = GROUPS.find(([, xs]) => xs.includes(cur)), sub = family ? g[1].filter(x => x !== 'API access') : g[1];
  return `<header class="ad-top slim"${safe ? ` style="--ad-safe:${safe}px"` : ''}><span class="ad-mark"><img class="on-light" src="${R}logo/mark.svg" alt="Wandbild"><img class="on-dark" src="${R}logo/mark-on-dark.svg" alt="Wandbild"></span><nav class="ad-groups" aria-label="Sections">${GROUPS.map(([n]) => `<button${n === g[0] ? ' aria-current="true"' : ''}>${n}</button>`).join('')}</nav><span class="ad-logo"><img class="on-light" src="${R}logo/lockup.svg" alt="Wandbild"><img class="on-dark" src="${R}logo/lockup-on-dark.svg" alt="Wandbild"></span><button class="ad-acct">${family ? '[Sam] · Family' : '[Alex]'} · Sign out</button><button class="ad-me" aria-label="Account: ${family ? 'Sam' : 'Alex'}" aria-expanded="${!!open}"><span>${family ? 'S' : 'A'}</span></button>${open ? `<div class="ad-mepanel"><b>${family ? 'Sam' : 'Alex'}</b><span class="muted">${family ? 'Family' : 'Admin'}</span><button class="btn">Sign out</button></div>` : ''}</header>
<nav class="ad-sub" aria-label="${g[0]}">${sub.map(x => `<button${x === cur ? ' aria-current="page"' : ''}>${x}</button>`).join('')}</nav>`; };

// a TV miniature: the white wall, the picture in a frame in its mat colour, grey bars for the data
const fr = id => `<span class="fr" style="--m:${P(id).colour}"><img src="${R}${P(id).f}" alt=""></span>`;
const mini = (tpl, id) => {
  if (tpl === 'off') return '<div class="tv"><div class="tv-off" style="aspect-ratio:16/9">Off</div></div>';
  if (tpl === 'art') return `<div class="tv"><div class="scr mat" style="background:${P(id).colour}">${fr(id)}</div></div>`;
  const art = `<div style="flex:${tpl === 'half' ? 1 : 2};display:flex;justify-content:center">${fr(id)}</div>`;
  const data = tpl === 'half' ? '<div class="cols"><div class="data"><i></i><i></i><i></i></div><div class="data"><i></i><i></i></div></div>' : '<div class="data"><i></i><i></i><i></i><i></i></div>';
  return `<div class="tv"><div class="scr">${art}${data}</div></div>`;
};

// ---------- AD01 Slot plan. The picture tag is the screen's `word` (one tag); it shows only for a screen with a template, not for Art only or TV off.
const SLOTS = [['Early', '06:00', 'early'], ['Day', '08:00', 'day'], ['Afternoon', '13:00', 'afternoon'], ['Evening', '18:00', 'evening'], ['Night', '22:00', 'night']];
const TYPES = ['School day', 'Free day', 'School holidays', 'Public holiday'];
const C = { // [template, picture, items, relevant items]
  'School day': { Early: ['day', 'snow', 'Today, Weather, Timetables', 2], Day: ['art', 'winter', '', 0], Afternoon: ['art', 'flowers', '', 1], Evening: ['half', 'twilight', 'Tomorrow, Timetables tomorrow, Bin', 2], Night: ['off'] },
  'Free day': { Early: ['art', 'snow', '', 1], Day: ['art', 'mountain', '', 1], Afternoon: ['day', 'wave', 'Weather, Appointments', 2], Evening: ['half', 'twilight', 'Tomorrow, Bin', 2], Night: ['off'] },
  'School holidays': { Early: ['art', 'mountain', '', 1], Day: ['art', 'winter', '', 1], Afternoon: ['day', 'rain', 'Weather, Countdown', 1], Evening: ['half', 'twilight', 'Tomorrow', 2], Night: ['off'] },
  'Public holiday': { Early: ['art', 'snow', '', 1], Day: ['art', 'clouds', '', 1], Afternoon: ['art', 'flowers', '', 1], Evening: ['half', 'twilight', 'Tomorrow', 1], Night: ['off'] },
};
C['Day off'] = { Early: ['art', 'snow'], Day: ['art', 'clouds'], Afternoon: ['art', 'flowers'], Evening: ['half', 'twilight', 'Tomorrow'], Night: ['off'] };
const noMatch = `<div class="cell"><div class="tv"><img src="${R}sources/admin/thumbs/school-early-none.jpg" alt="Preview: Free day, Early"></div><span class="err"><b>No picture matches Early on Sat 12.</b></span><div class="muted">The rule Weihnachten needs Family friendly › Yes pictures; 0 are left after the last 7 days.</div><button class="btn sm">Open Art selection</button></div>`;
// #396: every cell shows its screen, rendered small (480 px wide) for the next day of its type: the same picture a save would send. A cell whose
// change is not in the saved plan says "Not saved" and shows the change. Art only is the TV's own Art Mode: Wandbild does not know that picture.
const THUMB = { 'School day Early': 'school-early', 'School day Evening': 'school-evening', 'Free day Early': 'full-mountain', 'Free day Afternoon': 'free-afternoon', 'Free day Evening': 'free-evening', 'School holidays Afternoon': 'holidays-afternoon', 'School holidays Evening': 'holidays-evening', 'Public holiday Day': 'full-flowers', 'Public holiday Evening': 'public-evening', 'Day off Evening': 'public-evening' };
const shotOf = (name, alt) => `<div class="tv"><img src="${R}sources/admin/thumbs/${name}.jpg" alt="${alt}"></div>`;
const box = (cls, t) => `<div class="tv"><div class="${cls}">${t}</div></div>`;
const TPLN = { day: 'Art and the day', half: 'Half and half', art: 'Art only', off: 'TV off' };
// An Evening cell holds one screen for each day type that can follow (frame 104, Free day); such a day must come before the other one to have a preview.
const eveBefore = (next, state) => `<div class="cell"><p class="muted">Evening before ${next}</p>${box('tv-off', state)}<b>Half and half</b><div class="items">Tomorrow, Bin</div>${state === 'Loading' ? '' : `<p class="muted">No Free day right before ${next} in the next 14 days.</p>`}<div class="row tight"><button class="btn sm">Edit</button></div></div>`;
const cell = (c, d, sl, v) => { if (v === 'states' && d === 'Free day' && sl === 'Evening') return eveBefore('School day', 'Loading') + eveBefore('Public holiday', 'No preview');
  const key = `${d} ${sl}`, th = THUMB[key], off = c[0] === 'off', open = key === 'School day Early' && !['states', 'closed'].includes(v), draft = v === 'draft' && (open || key === 'Free day Afternoon');
  const wait = v === 'states' && th && ['School holidays', 'Free day'].includes(d), fail = v === 'states' && key === 'School day Evening', noday = v === 'states' && d === 'Public holiday' && th;
  const pic = off ? box('tv-off', 'Off') : !th ? box('art-mode', 'The TV shows its own art') : wait ? box('tv-off', 'Loading') : fail || noday ? box('tv-off', 'No preview') : shotOf(draft && open ? 'school-early-clouds' : th, `Preview: ${d}, ${sl}`);
  const name = off ? 'TV off' : th && th.startsWith('full') ? 'Art, whole screen' : TPLN[c[0]];
  return `<div class="cell${open ? ' editing' : ''}">${pic}${draft ? '<p><b>Not saved</b></p>' : ''}<b>${name}</b>${c[2] ? `<div class="items">${c[2]}</div>` : ''}${noday ? '<p class="muted">No Public holiday in the next 14 days.</p>' : ''}<div class="row tight">${fail ? '<button class="btn sm">Try again</button>' : ''}<button class="btn sm">Edit</button></div></div>`; };
const DAYS = [['Mon 7.', 'School day'], ['Tue 8.', 'Public holiday'], ['Wed 9.', 'School day'], ['Thu 10.', 'School day'], ['Fri 11.', 'School day'], ['Sat 12.', 'Free day'], ['Sun 13.', 'Free day']];
const timeline = `<div class="timeline">${[['Night', 6, 'night'], ['Early', 2, 'early'], ['Day', 5, 'day'], ['Afternoon', 5, 'afternoon'], ['Evening', 4, 'evening'], ['', 2, 'night']].map(([n, h, w]) => `<span class="wall-${w}" style="flex:${h}"${n ? ` title="${n}"` : ''}><span class="tl">${n}</span></span>`).join('')}</div><div class="ticks muted"><span>0:00</span><span>6:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div><ul class="tlkey" aria-label="Day parts">${[['Night', '0:00', 'night'], ['Early', '6:00', 'early'], ['Day', '8:00', 'day'], ['Afternoon', '13:00', 'afternoon'], ['Evening', '18:00', 'evening'], ['Night', '22:00', 'night']].map(([n, t, w]) => `<li><span class="sw wall-${w}" aria-hidden="true"></span>${n} ${t}</li>`).join('')}</ul>`;
const editor = (draft, m = '') => `<section class="panel ed" aria-label="Edit a slot"><h2 class="first">School day, Early</h2>
${m ? '' : shotOf(draft ? 'school-early-clouds' : 'school-early', 'Preview: School day, Early')}
<div class="row tight" style="margin-top:var(--tw-s-3)"><select class="grow" aria-label="Template"><option>Art and the day: art 2/3, data 1/3</option><option>Half and half: art 1/2, data in 2 columns</option><option>Art only</option></select><button class="btn sm">Edit templates</button></div>
<p class="muted" style="margin-top:var(--tw-s-2)">Hallway, tomorrow at 06:00. ${m ? 'Changes show above before you save.' : 'Changes show here and in the plan before you save.'} <button class="link">Open in Preview</button></p>
<label class="f" for="pt${m}">Picture tag</label><select id="pt${m}">${['Seasons', 'Weather', 'Nature'].map(t => `<optgroup label="${t}">${Object.entries(OF).filter(([k, n]) => n === TOPIC[t] && !['Evening', 'Morning'].includes(k)).map(([k]) => `<option${k === (draft ? 'Clouds' : 'Winter') ? ' selected' : ''}>${k}</option>`).join('')}</optgroup>`).join('')}</select><p class="muted">Wandbild picks pictures with this main tag, unless a rule in Art selection matches.</p>
<label class="f">What the TV does</label><div class="range" role="group" aria-label="What the TV does"><button aria-pressed="true">Info</button><button aria-pressed="false">Art only</button><button aria-pressed="false">TV off</button></div>
<label class="f">Information, and where it goes</label>
${[['Weather', 'Weather card', 1, 'Weather'], ['Today', 'Data 1', 1, 'Calendar'], ['Timetables', 'Data 1', 1, 'Timetables'], ['Appointments', 'Data 1', 0, 'Calendar'], ['Bin', 'Data 1', 0, 'Waste collection'], ['Birthdays', 'Data 1', 0, 'Calendar']].map(([x, a, on, src]) => `<div class="itemrow"><label class="chk"><input type="checkbox"${on ? ' checked' : ''}> <span>${x}<span class="src">from ${src} plug-in</span></span></label><select aria-label="Area for ${x}"><option>${a}</option><option>Data 1</option></select></div>`).join('')}
<div class="foot"><button class="btn pri">Apply</button><button class="btn">Cancel</button></div></section>`;
// A display without a plan (#234): the note, and for an Admin a way to give it one; a Family user sees the note only.
const noPlan = (family, alone) => `${menu('Slot plan', family)}<main class="ad-main">
<div class="ad-h"><h1>Slot plan</h1><div class="row"><label for="disp" class="muted">Display</label><select id="disp" style="width:auto"><option>Living room · The Frame</option><option>Hallway · The Frame</option></select></div></div>
<div class="note" style="margin-bottom:var(--tw-s-4)"><p><b>Living room has no plan yet.</b></p>${family ? '' : '<p class="muted">Until it has one, it shows nothing from a plan.</p>'}</div>
${family ? '' : `<div class="panel"><h2 class="first">Give it a plan</h2>${alone ? '' : `<label class="f" for="usep">Use the plan of</label><select id="usep" style="max-width:24em"><option>Hallway · Family plan</option></select><div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">Use this plan</button><span class="muted">Both displays then share the plan. You can make an own copy later.</span></div>`}
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn${alone ? ' pri' : ''}">Start its own plan</button><span class="muted">${alone ? 'It begins as a copy of the starter plan and changes only for this display.' : 'It begins as a copy of the plan chosen above and changes only for this display.'}</span></div></div>`}</main>`;
const slotPlan = (v = 'own') => { const TY = v === 'dayoff' ? [...TYPES, 'Day off'] : TYPES; return `${menu('Slot plan')}<main class="ad-main">
<div class="note row" style="justify-content:space-between;margin-bottom:var(--tw-s-4)"><p><b>Set-up: 3 of 7 steps done</b>Next: pair a display.</p><button class="btn">Continue set-up</button></div>
<div class="ad-h"><h1>Slot plan</h1><div class="row"><label for="disp" class="muted">Display</label><select id="disp" style="width:auto"><option>Hallway · The Frame</option><option>Living room · The Frame</option></select></div></div>
${v === 'shared' ? `<div class="note row" style="justify-content:space-between;margin-bottom:var(--tw-s-4)"><p><b>Hallway and Living room share the plan Family plan</b>A change here changes both displays.</p><button class="btn">Make an own copy for Hallway</button></div>` : `<p class="muted">Hallway has its own plan, Hallway plan.</p>`}
<div class="week">${DAYS.map(([d, t]) => `<div><b>${d}</b><span class="muted">${t}</span></div>`).join('')}</div>
<p class="muted">Day types come from the calendar plug-in. Shown in this plan:</p>
<div class="row">${['School day', 'Free day', 'School holidays', 'Public holiday', 'Day off'].map((t, i) => `<label class="chk"><input type="checkbox"${i < 4 || v === 'dayoff' ? ' checked' : ''}> ${t}</label>`).join('')}</div>
<p class="muted">A day type without a column uses Free day.</p>
${timeline}
<div class="plan only-d"${v === 'states' ? ' style="grid-template-columns:1fr"' : ''}><div><table class="sp eq"><thead><tr><th>Slot and start</th>${TY.map((t, i) => `<th>${t}${i ? `<label class="chk"><input type="checkbox"${t === 'School holidays' || t === 'Day off' ? ' checked' : ''}> Own times</label>` : '<div class="muted">Times on the left</div>'}</th>`).join('')}</tr></thead>
<tbody>${SLOTS.map(([s, t, w]) => `<tr><th class="slot wall-${w}"><input type="text" value="${s}" aria-label="Slot name"><div class="row tight"><input class="time" type="text" value="${t}" aria-label="Start of ${s}"><button class="icbtn" aria-label="Remove ${s}" title="Remove">${ic('remove')}</button></div></th>${TY.map(d => `<td>${v === 'nomatch' && d === 'Free day' && s === 'Early' ? noMatch : cell(C[d][s], d, s, v)}${d === 'School holidays' && s === 'Early' ? '<div class="muted">From 07:30</div>' : ''}</td>`).join('')}</tr>`).join('')}</tbody></table>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn sm">${ic('add')}Add a slot</button><span class="muted">Each slot runs until the next one starts.</span></div><p class="muted" style="margin-top:var(--tw-s-3)">Each preview shows the next day of its type.</p><div class="foot"><button class="btn"${v === 'draft' ? '' : ' disabled'}>Save plan</button><button class="btn"${v === 'draft' ? '' : ' disabled'}>Discard changes</button></div></div>${v === 'states' ? '' : editor(v === 'draft')}</div>
<div class="only-m" style="margin-top:var(--tw-s-4)"><label class="f" for="dt">Day type</label><select id="dt">${TY.map(t => `<option>${t}</option>`).join('')}</select>
${SLOTS.map(([s, t, w]) => `<section class="panel slotcard"><div class="wall-${w} row tight"><input type="text" value="${s}" aria-label="Slot name"><input class="time" type="text" value="${t}" aria-label="Start of ${s}"><button class="icbtn" aria-label="Remove ${s}" title="Remove">${ic('remove')}</button></div><div>${cell(C['School day'][s], 'School day', s, ['draft', 'states'].includes(v) ? v : 'closed')}</div></section>${v === 'draft' && s === 'Early' ? editor(1, 'm') : ''}`).join('')}
<div class="foot"><button class="btn">${ic('add')}Add a slot</button></div><p class="muted" style="margin-top:var(--tw-s-3)">Each preview shows the next day of its type.</p><div class="foot"><button class="btn"${v === 'draft' ? '' : ' disabled'}>Save plan</button><button class="btn"${v === 'draft' ? '' : ' disabled'}>Discard changes</button></div></div>
<p class="muted" style="margin-top:var(--tw-s-4)">Evening follows tomorrow's day type. Night runs until the first slot of the next day, so on Sunday it ends when Monday's School day starts, at 06:00.</p></main>`; };


// ---------- AD26 Day types (#11): calendars, ordered rules, the next 14 days
const CALS = [['Public holidays', 'Home Assistant', 'calendar.feiertage', '38 entries, 8 Dec to 14 Feb'], ['Family', 'Home Assistant', 'calendar.familie', '12 entries, 8 Dec to 14 Feb'], ['School', 'iCal link', 'WANDBILD_CAL_SCHOOL', '21 entries, 8 Dec to 6 Jan']];
const RULES = [['Public holiday', 'Any entry in Public holidays'], ['School holidays', 'An all-day School entry containing Ferien'], ['Day off for Mia', 'An all-day Family entry containing Mia schulfrei'], ['Day off for Jonas', 'An all-day Family entry containing Jonas schulfrei'], ['Free day', 'Saturday and Sunday'], ['School day', 'Every other day']];
const NEXT = [['Sun 13.', 'Free day', 'Free day', 'Free day'], ['Mon 14.', 'School day', 'School day', 'School day'], ['Tue 15.', 'School day', 'School day', 'School day'], ['Wed 16.', 'School day', 'Day off', 'School day'], ['Thu 17.', 'School day', 'School day', 'School day'], ['Fri 18.', 'School day', 'School day', 'School day'], ['Sat 19.', 'Free day', 'Free day', 'Free day'], ['Sun 20.', 'Free day', 'Free day', 'Free day'],
  ['Mon 21.', 'School day', 'School day', 'School day'], ['Tue 22.', 'School day', 'School day', 'School day'], ['Wed 23.', 'School day', 'School day', 'School day'], ['Thu 24.', 'School holidays', 'School holidays', 'School holidays'], ['Fri 25.', 'Public holiday', 'Public holiday', 'Public holiday'], ['Sat 26.', 'Public holiday', 'Public holiday', 'Public holiday']];
// A test writes nothing (#226): the column keeps no result and reads "Last read"; a click puts its result in that row. e = an error line.
const TESTED = { normal: [null, ['12 entries, 8 Dec to 14 Feb'], null], error: [['No answer', 1], ['No answer', 1], null], test: [['38 entries, 8 Dec to 14 Feb'], ['0 entries in the next 60 days'], ['Not a secure link. It must start with https.', 1]] };
const calRow = ([n, k, ref], t) => `<tr><td data-l="Name"><b>${n}</b></td><td data-l="Source">${k}</td><td data-l="Where" style="overflow-wrap:anywhere">${ref}${k === 'iCal link' ? '<span class="src">A secret. Set 4 Dec in Settings.</span>' : ''}</td><td data-l="Last read">${t ? `<span class="${t[1] ? 'errt' : 'muted'}">${t[0]}</span>` : '<span class="muted">—</span>'}</td><td><button class="btn sm">Test fetch</button></td></tr>`;
const ruleRow = ([t, d], i, on) => `<li class="rule${on === i ? ' sel' : ''}"><button class="icbtn" aria-label="Drag ${t}" title="Drag to reorder">${ic('drag')}</button><span class="rn">${i + 1}</span><div><b>${t}</b><span class="muted">${d}</span></div><div class="row tight"><button class="btn sm">Edit</button><button class="btn sm del">Delete</button></div></li>`;
const ruleEd = `<section class="panel ed" aria-label="Edit a rule"><h2 class="first">Rule 3: Day off for Mia</h2>
<label class="f" for="rt">Day type</label><select id="rt"><option>Day off</option><option>School day</option><option>Free day</option><option>School holidays</option><option>Public holiday</option></select>
<label class="f" for="rp">For</label><select id="rp"><option>Mia</option><option>Jonas</option><option>Everyone</option></select><p class="muted">The people come from People. A day off for one child leaves the others alone.</p>
<label class="f" for="rc">When this calendar has an entry</label><select id="rc"><option>Family</option><option>Public holidays</option><option>School</option></select>
<label class="f" for="rx">that contains</label><input type="text" id="rx" value="Mia schulfrei">
<label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox" checked> Only all-day entries</label>
<p class="muted">Wandbild keeps an entry's title only when a rule or a block reads it.</p>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button></div></section>`;
const dayTypes = (v = 'normal') => {
  if (v === 'empty') return `${menu('Day types')}<main class="ad-main"><div class="ad-h"><h1>Day types</h1></div><div class="panel empty"><h2 class="first">No calendar and no child yet</h2><p>Every day is a Free day until Wandbild knows the week. Add a child in People, then a calendar here. A calendar can be Home Assistant, an iCal link or CalDAV.</p><div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">Add a child</button><button class="btn">Add a calendar</button></div></div></main>`;
  const bad = v === 'error';
  return `${menu('Day types')}<main class="ad-main"><div class="ad-h"><h1>Day types</h1></div>
${bad ? `<div class="note err" style="margin-bottom:var(--tw-s-4)"><p><b>Home Assistant does not answer</b></p><p class="muted">Calendars, the dashboard and sensors wait. Until it answers, day types follow the Free day rules.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Test the connection</button></div></div>` : ''}
<div class="note" style="margin-bottom:var(--tw-s-4)"><p><b>Today, Sun 13 Dec: Free day</b>Rule 5: Saturday and Sunday.</p></div>
<h2 class="first">Calendars</h2><table class="t cals"><thead><tr><td><b>Name</b></td><td><b>Source</b></td><td><b>Where</b></td><td><b>Last read</b></td><td></td></tr></thead><tbody>${CALS.map((c, i) => calRow(c, (TESTED[v] || TESTED.normal)[i])).join('')}</tbody></table>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">${ic('add')}Add a calendar</button><span class="muted">Up to 4. An iCal or CalDAV link is a secret: Wandbild asks for its name, and the link itself is set in Settings and never shown.</span></div>
<div class="${v === 'rule' ? 'two' : ''}" style="margin-top:var(--tw-s-5)"><section><h2 class="first">Rules</h2><ol class="rules">${RULES.map((r, i) => ruleRow(r, i, v === 'rule' ? 2 : -1)).join('')}</ol>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">${ic('add')}Add a rule</button><span class="muted">The first rule that matches wins. Drag to change the order.</span></div></section>${v === 'rule' ? ruleEd : ''}</div>
<h2>Next 14 days</h2><table class="t"><thead><tr><td><b>Day</b></td><td><b>Mia</b></td><td><b>Jonas</b></td><td><b>On the TV</b></td></tr></thead><tbody>${NEXT.map(r => `<tr><td><b>${r[0]}</b></td><td>${r[1]}</td><td>${r[2]}</td><td>${r[3]}</td></tr>`).join('')}</tbody></table>
<p class="muted" style="margin-top:var(--tw-s-2)">When people differ, the TV uses the school day if one of them has school.</p></main>`; };

// ---------- AD02 Vault
const KINDS = [['Artwork', 96], ['Poster', 152], ['Photo', 0], ['Drawing', 0]];
const FILTERS = [['Seasons', [['Spring', 31], ['Summer', 44], ['Autumn', 28], ['Winter', 52]]], ['Weather', [['Sun', 22], ['Clouds', 18], ['Rain', 14], ['Snow', 39], ['Storm', 6], ['Fog', 10, 2]]],
  ['Nature', [['Mountains', 41], ['Sea', 27], ['Flowers', 19], ['Forest', 23]]], ['Doing', [['Skiing', 12], ['Surfing', 9], ['Hiking', 7], ['Cycling', 3]]],
  ['Family', [['Birthday', 5], ['Christmas', 14], ['Easter', 4], ['Halloween', 6]]], ['Style', [['Woodblock', 61], ['Illustration', 88], ['Photo', 37], ['Abstract', 12], ['Text', 9], ['Map', 3]]],
  ['Family friendly', [['Yes', 236], ['Check first', 9], ['No', 3]]]];
// Few counts main tags only (a third number in FILTERS; without one every picture has it as a main tag), because rules pick by main tags
const few = (n, t) => n < 5 && t !== 'Family friendly';
// #398: a tag on a Vault card is a filter, so it is the 44 px chip of the side list, pressed while it is the filter; a small pill stays a label (Art review).
// Frame 105: two filters together, Poster and Snow; Snow is a main tag of one picture and an other tag of the other.
const cardTags = (id, on) => { const o = OTHER[id] || []; const c = (t, x) => `<button class="chip tg${x} tg-${OF[t] || 7}" aria-pressed="${t === on}"${x ? ` aria-label="${t}, other tag"` : ''}>${t}</button>`;
  return `<div class="tgs flt">${P(id).tags.filter(t => !o.includes(t)).map(t => c(t, '')).join('')}${o.map(t => c(t, ' oth')).join('')}</div>`; };
// #425: Preview on a Vault card opens this panel above the cards: the picture as on the chosen display, and Show it now (#353).
const vaultShow = v => { const p = P('snow'); return `<section class="panel vshow" aria-label="Preview: ${p.title}" style="margin-bottom:var(--tw-s-3)"><div class="ad-h" style="margin-bottom:var(--tw-s-2)"><h2 class="first">${p.title}</h2><button class="btn sm">Close</button></div><div class="two" style="align-items:start">
<div><div class="tv" role="img" aria-label="${p.title}, as on Hallway"><div class="scr mat" style="background:${p.colour}">${fr('snow')}</div></div><p class="muted" style="margin-top:var(--tw-s-1)">As on Hallway, with its Art settings.</p></div>
<div>${showCard('preview')}${v === 'shown' ? `<p class="done" role="status" style="margin-top:var(--tw-s-2)">${ic('done')}Showing on Hallway until 17:30.</p>` : ''}
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn sm">${ic('open')}Open the picture</button></div></div></div></section>`; };
const vault = v => `${menu('Vault')}<main class="ad-main"><div class="ad-h"><h1>Vault</h1><small>248 pictures</small></div>
<div class="vault"><aside><h2 class="first">Kind</h2><div class="kindkey">${KINDS.map(([k, n]) => `<button class="chip k-${k.toLowerCase()}" aria-pressed="${v === 'snow' && k === 'Poster'}">${k} · ${n}</button>`).join('')}</div><p class="muted" style="margin-top:var(--tw-s-1)">Photo: family photos from Immich. Drawing: the children's drawings.</p>
<h2>Filter by tag</h2><p class="muted">The number is how many pictures have the tag. <b>Few</b> marks a tag that is a main tag on fewer than 5 pictures: rules that use it soon repeat a picture.</p>
${FILTERS.map(([t, xs]) => `<div class="topic"><h3>${t}</h3><div class="chips">${xs.map(([n, c, m = c]) => `<button class="chip tg tg-${TOPIC[t]}${few(m, t) ? ' few' : ''}" aria-pressed="${v === 'snow' && n === 'Snow'}">${few(m, t) ? `<span>${n} · ${c} · <em>Few${m < c ? `: ${m} main` : ''}</em></span>` : `${n} · ${c}`}</button>`).join('')}</div></div>`).join('')}
<label class="chk"><input type="checkbox"> Only Few tags</label></aside>
<section><div class="ad-h" style="margin-bottom:0"><h2 class="first">${v === 'snow' ? '2 pictures · Poster · Weather › Snow' : '248 pictures'}</h2>${v === 'snow' ? '<button class="btn sm">Clear filters</button>' : ''}</div>
<div class="bulk"><span class="muted">${v === 'snow' ? 0 : 2} selected</span><button class="btn sm">${ic('add')}Add a main tag</button><button class="btn sm">Remove a tag</button><button class="btn sm">Change kind</button><button class="btn sm">Family friendly</button></div>
<p class="muted" style="margin-bottom:var(--tw-s-2)">Each picture shows as on the wall, with the shared Art settings. Filled tags are main tags: Wandbild picks the picture for them. Outlined tags are other tags: you can see them in the picture.</p>
${v === 'preview' || v === 'shown' ? vaultShow(v) : ''}<div class="cards">${(v === 'snow' ? ['snow', 'mountain'] : ['snow', 'winter', 'mountain', 'wave', 'clouds', 'rain', 'twilight', 'flowers']).map((id, i) => { const p = P(id);
  return `<article class="card k-${p.kind.toLowerCase()}${(v === 'preview' || v === 'shown') && !i ? ' on' : ''}" aria-label="${p.kind}: ${p.title}"><label class="chk"><input type="checkbox"${i < 2 && v !== 'snow' ? ' checked' : ''}> Select</label><div class="tv vt" role="img" aria-label="${p.title}, as on the wall"><div class="scr mat" style="background:${p.colour}">${fr(id)}</div></div><h3>${p.title}</h3>
${cardTags(id, v === 'snow' ? 'Snow' : '')}<div class="row tight"><button class="btn sm">${ic('edit')}Edit</button><button class="btn sm" aria-expanded="${(v === 'preview' || v === 'shown') && !i}">${ic('open')}Preview</button></div></article>`; }).join('')}</div>
${v === 'snow' ? '' : '<div class="foot"><button class="btn">Show more</button></div>'}</section></div></main>`;

// Show it now (#353): the selects and the hold of Show now (frames 54 to 57). "Show on" needs two displays or more; the house of
// frame 81 has one. The line under the button is the answer to the click.
const HOLDS = ['Until this slot ends (17:30)', '30 minutes', '1 hour', '2 hours', 'Until tonight (22:00)'];
const sel = (id, name, xs) => `<div><label class="f" for="${id}">${name}</label><select id="${id}">${xs.map(x => `<option>${x}</option>`).join('')}</select></div>`;
const showCard = v => `<div class="two${v === 'shown' ? '' : ' yt'}">${v === 'shown' ? '' : sel('sd', 'Show on', v === 'showerror' ? ['Living room', 'Hallway', 'Kitchen', 'Kitchen tablet'] : ['Hallway', 'Living room', 'Kitchen', 'Kitchen tablet'])}${sel('pl', 'How long', v === 'showerror' ? HOLDS.slice(1, 4) : HOLDS)}</div>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn sm">Show it now</button></div>${v === 'shown' ? `<p class="done" role="status" style="margin-top:var(--tw-s-2)">${ic('done')}Showing on Hallway until 17:30.</p>` : v === 'showerror' ? '<p class="errt" role="alert" style="margin-top:var(--tw-s-2)">The display is switched off in this slot.</p>' : ''}`;
// ---------- AD03 Picture (edit), with the framing of #21: the same numbers as wandbild/framing.py (`window`, `cover`), so the
// preview is what the TV shows. The mat is a share of the screen's height.
const FRAMING = { mode: 'Fill', zoom: 1.2, x: .45, y: .6, mat: .04 };
const MATS = [['From the picture', '#E8E2D4'], ['White', '#FFFFFF'], ['Cream', '#F4EFE6'], ['Stone', '#CEC8BC'], ['Black', '#1C1B19', 1]];
const framed = (E, { zoom, x, y, mat }, W = 1920, H = 1080) => { const m = Math.round(mat * H), w = W - 2 * m, h = H - 2 * m, s = 1 / zoom, in01 = (v, hi = 1) => Math.min(Math.max(v, 0), hi);
  const l = in01(x - s / 2, 1 - s), t = in01(y - s / 2, 1 - s), k = Math.max(w / (E.w * s), h / (E.h * s)), fw = E.w * k, fh = E.h * k;
  const left = -(l * fw + (s * fw - w) * in01((x - l) / s)), top = -(t * fh + (s * fh - h) * in01((y - t) / s)), pc = (v, of) => (v / of * 100).toFixed(2) + '%';
  return `<div class="tv"><div class="frm-scr" style="--m:${E.colour}"><div style="left:${pc(m, W)};top:${pc(m, H)};width:${pc(w, W)};height:${pc(h, H)}"><img src="${R}${E.f}" alt="${E.title}, as the TV shows it" style="width:${pc(fw, w)};height:${pc(fh, h)};left:${pc(left, w)};top:${pc(top, h)}"></div></div></div>`; };
const slide = (id, name, min, max, v, unit = ' %') => `<div class="sld"><label class="f" for="${id}">${name}</label><output for="${id}">${v}${unit}</output><input type="range" id="${id}" min="${min}" max="${max}" value="${v}" style="--at:${(v - min) / (max - min)}"></div>`;
const framingPart = E => { const F = FRAMING;
  return `<section class="frm" aria-label="Framing"><h2 class="first">Framing</h2><div class="frm-view">${framed(E, F)}</div>
<p class="muted">Live preview in the shape of the display. The original file is never changed.</p>
<label class="f">Picture</label><div class="range" role="group" aria-label="Picture">${[['Fit', 'whole picture'], ['Fill', 'crop to the screen']].map(([n, d]) => `<button aria-pressed="${n === F.mode}">${n}: ${d}</button>`).join('')}</div>
${slide('fz', 'Zoom', 100, 150, Math.round(F.zoom * 100))}<div class="two">${slide('fx', 'Focal point, left to right', 0, 100, Math.round(F.x * 100))}${slide('fy', 'Focal point, top to bottom', 0, 100, Math.round(F.y * 100))}</div>${slide('fm', 'Mat width', 0, 10, Math.round(F.mat * 100))}
<label class="f" for="fc">Mat colour</label><div class="pal mats" role="group" aria-label="Mat colour">${MATS.map(([n, c, dark], i) => `<button class="c${dark ? ' dk' : ''}" style="--c:${c}" aria-pressed="${!i}">${n}${i ? '' : ic('done')}</button>`).join('')}</div>
<div class="row tight" style="margin-top:var(--tw-s-2)"><input type="color" value="${E.colour.toLowerCase()}" aria-label="Pick a mat colour"><input type="text" id="fc" value="${E.colour}"></div></section>`; };
// A picture from an art source (#301): its source, licence and credit are read only, in place of the Source field. The licence is a link when the source gives its address; public domain has none.
const CREDIT = E => `<dl class="meta ro credit"><dt>Source</dt><dd><a class="link" href="#">Wikimedia Commons</a></dd><dt>Licence</dt><dd>Public domain</dd><dt>Credit</dt><dd>${E.artist}, Public domain, via Wikimedia Commons</dd></dl>`;
// #451 (#277): when the picture is next up, and its pins. "Next up" is a candidate: a rule lets it show, Wandbild picks among the pictures that fit.
// Admin pins from here for a day, a range or one slot, on every display, as in Art selection (frame 97); Family reads the next-up line only.
const nextPart = v => { const line = { pin: 'Not in any rule on Hallway in the next 14 days.', pinned: 'Next up on Hallway: Thu 24 Dec, all day, pinned.' }[v] || 'Next up on Hallway: Fri 18 Dec, Evening, by the rule Christmas.';
  return `<p style="margin-top:var(--tw-s-2)"><b>${line}</b></p>${v === 'pin' || v === 'pinned' ? '' : '<p class="muted">The rule lets it show then; Wandbild picks among the pictures that fit.</p>'}
${v === 'pinned' ? `<div class="panel row" style="justify-content:space-between;margin-top:var(--tw-s-2)"><div><b>Pinned</b><br><span class="muted">24 Dec 2026 · All day</span></div><button class="btn sm" aria-label="Unpin 24 Dec 2026">Unpin</button></div>` : ''}
${v === 'pin' ? `<div class="panel" style="margin-top:var(--tw-s-2)"><h3 class="first">Pin to a day</h3><p class="muted">A pin wins over every rule, on every display.</p>
<div class="two" style="gap:0 var(--tw-s-3)"><div><label class="f" for="nf">From</label><input type="text" id="nf" value="24 Dec 2026"></div><div><label class="f" for="nu">To</label><input type="text" id="nu" value=""></div></div><p class="muted">Leave To open for one day.</p>
<label class="f" for="ns">Slot</label><select id="ns">${opts(['All day', 'Early', 'Day', 'Evening', 'Night'], 'All day')}</select>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn">Pin it</button><button class="btn">Cancel</button></div></div>` : `<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Pin to a day</button></div>`}`; };
const picture = v => { const E = P('snow'), [year, ...how] = E.year.split(', ');
  return `${menu('Vault')}<main class="ad-main"><div class="ad-h"><h1>${E.title}</h1><button class="btn sm">Back to the vault</button></div>
<div class="two" style="align-items:start"><div>${framingPart(E)}
<h2>On the wall</h2><p class="muted">Shown on 12 days · last Mon 7.</p>
${nextPart(v)}
${showCard(v)}
<h2>About the file</h2><dl class="meta"><dt>Size</dt><dd>Landscape, ${E.w} × ${E.h}</dd><dt>Card</dt><dd>Written by the AI, not checked yet</dd><dt>Added</dt><dd>8.12., Art import</dd></dl></div>
<section class="panel"><h2 class="first">Card</h2>
<p class="chk-note"><b>Flagged for review:</b> the museum dates the print 1833; the card said 1832.</p>
<label class="f">Kind</label><div class="range" role="group" aria-label="Kind">${KINDS.map(([x]) => `<button aria-pressed="${x === E.kind}">${x}</button>`).join('')}</div>
<label class="f" for="ti">Title</label><input type="text" id="ti" value="${E.title}">
<label class="f" for="ar">Artist</label><input type="text" id="ar" value="${E.artist}">
<div class="two yt"><div><label class="f" for="yr">Year</label><input type="text" id="yr" value="${year}"></div><div><label class="f" for="te">Technique</label><input type="text" id="te" value="${how.join(', ')}"></div></div>
${v === 'credit' ? CREDIT(E) : '<label class="f" for="so">Source</label><input type="text" id="so" value="Wikimedia Commons">'}
${tagsPart(v)}
<label class="f">Family friendly</label><div class="range" role="group" aria-label="Family friendly"><button aria-pressed="true">Yes</button><button aria-pressed="false">Check first</button><button aria-pressed="false">No</button></div>
<label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox"> Screenshot or order template (never shown)</label>
${v === 'remove' ? `<div class="note err" role="alertdialog" aria-label="Remove ${E.title}" style="margin-top:var(--tw-s-6)"><p><b>Remove ${E.title}?</b></p><p>It leaves the vault and is not shown on any display again. This cannot be undone. Its picture file is deleted too.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn del">Remove</button><button class="btn">Keep</button></div></div>` : '<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button><button class="btn del">Delete from the vault</button></div>'}</section></div></main>`; };

// ---------- AD04 Displays: in the milestone 1 block below
// ---------- AD05 Templates (WF03): where art and data sit; which data goes where is set per slot
// a template preview: the picture in its frame on the white wall, data areas as labelled boxes, a custom area dashed
const tpv = (id, areas, art = 2, cols = false) => `<div class="tv"><div class="scr tpv"><div style="flex:${art};display:flex;justify-content:center">${fr(id)}</div><div class="tpa${cols ? ' cols2' : ''}">${areas.map(([k, t]) => `<div class="${k}"><span>${t}</span>${k === 'cust' ? '' : '<i></i><i></i><i></i>'}</div>`).join('')}</div></div></div>`;
const USED = t => { const ss = []; for (const d of TYPES) for (const [sl, c] of Object.entries(C[d])) if (c[0] === t) ss.push(`${d} › ${sl}`); return ss; };
const usedBy = t => { const n = USED(t).length; return `Used by ${n} slot${n === 1 ? '' : 's'}`; };
const tpvArt = id => `<div class="tv"><div class="scr mat" style="background:${P(id).colour}">${fr(id)}</div></div>`;
const SPLITS = ['Art 100 %', 'Art 3/4 · Data 1/4', 'Art 2/3 · Data 1/3', 'Art 1/2 · Data 1/2', 'Art 1/3 · Data 2/3'];
const templates = (v) => `${menu('Templates')}<main class="ad-main"><div class="ad-h"><h1>Templates</h1><button class="btn sm">New template</button></div>
${v === 'remove' ? `<div class="note err" role="alertdialog" aria-label="Remove Weekend" style="margin-bottom:var(--tw-s-4)"><p><b>Remove Weekend?</b></p><p>It is used by 2 slots in Hallway plan: Free day › Day, Public holiday › Day. They change to Art only and lose their information blocks. You can add the template again, but the slots stay on Art only.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn del">Remove and change 2 slots</button><button class="btn">Keep it</button></div></div>` : ''}
<div class="plan"><section class="panel ed" aria-label="Edit a template"><h2 class="first">${v === 'remove' ? 'Weekend' : 'Art and the day'}</h2>
<label class="f" for="tn">Name</label><input type="text" id="tn" value="${v === 'remove' ? 'Weekend' : 'Art and the day'}">
<label class="f">Art and data</label><div class="range wrap" role="group" aria-label="Art and data">${SPLITS.map((x, i) => `<button aria-pressed="${i === (v === 'remove' ? 1 : 2)}">${x}</button>`).join('')}</div>
<div class="two"><div><label class="f">Art on the</label><div class="range" role="group" aria-label="Art on the"><button aria-pressed="true">Left</button><button aria-pressed="false">Right</button></div></div>
<div><label class="f">Data columns</label><div class="range" role="group" aria-label="Data columns"><button aria-pressed="true">1</button><button aria-pressed="false" disabled>2</button></div><p class="muted">2 columns from Art 1/2 on.</p></div></div>
<h2>Preview</h2>${tpv('winter', [['d', 'Data 1']])}
<p class="muted" style="margin-top:var(--tw-s-2)">A template only sets where art and data sit. What goes into Data 1 or Data 2 is set per slot, in Slot plan. Used by: ${v === 'remove' ? 'Free day › Day, Public holiday › Day' : USED('day').join(', ')}. ${v === 'remove' ? '' : 'Shipped with Wandbild, it cannot be removed. '}A saved template counts as approved and shows on the TV.</p>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button></div></section>
<aside aria-label="All templates"><h2 class="first">All templates</h2>
${[['Art only', tpvArt('mountain'), usedBy('art'), 0, 1], ['Art and the day', tpv('winter', [['d', 'Data 1']]), usedBy('day'), v !== 'remove', 1], ['Half and half', tpv('wave', [['d', 'Data 1'], ['d', 'Data 2']], 1, true), usedBy('half'), 0, 1], ['Weekend', tpv('winter', [['d', 'Data 1']]), 'Used by 2 slots', v === 'remove', 0]].concat(v === 'remove' ? [['Quiet evening', tpv('winter', [['d', 'Data 1']]), 'No slot uses it.', 0, 0]] : []).map(([n, vw, u, cur, ship]) => `<div class="tpl${cur ? ' cur' : ''}">${vw}<div class="row" style="justify-content:space-between"><div><b>${n}</b><div class="muted">${u}${ship ? (v === 'remove' ? '. Shipped with Wandbild, it cannot be removed.' : ' · Shipped with Wandbild') : ''}</div></div><div class="row tight"><button class="btn sm">Edit</button>${ship ? `<button class="btn sm" disabled>${ic('remove')}Remove</button>` : `<button class="btn sm del">${ic('remove')}Remove</button>`}</div></div></div>`).join('')}
</aside></div></main>`;

// ---------- AD06 Plug-ins (WF04): every data source, its state, and adding one by its settings
const PLUGS = [['Calendar', 'Standard · Home Assistant calendar · every 1 h', 'ok', '06:40'], ['Weather', 'Code · every 1 h · 2 own designs', 'ok', '06:42'], ['Timetables', 'Code · WebUntis · every 6 h · one login per person', 'ok', '06:00'],
  ['Pollen', 'Config · only when a screen needs it · plain text', 'Old: the 06:40 fetch failed (timeout)', '05:10'], ['Bin days', 'Config · every 24 h', 'ok', '05:00'], ['Birthdays', 'Standard · from People · every 24 h', 'ok', '05:00'],
  ['Energy dashboard', 'Standard · Home Assistant dashboard as a picture · every 1 h', 'ok', '06:40'], ['Family photos', 'Standard · Immich · albums you pick, kind Photo · every 6 h', 'ok', '06:10']];
const plugins = (noSecret) => `${menu('Plug-ins')}<main class="ad-main"><div class="ad-h"><h1>Plug-ins</h1><button class="btn sm">${ic('add')}Add a plug-in</button></div>
<div class="plan"><section aria-label="All plug-ins">${PLUGS.map(([n, d, st, t], i) => `<button class="dl pl"${i === 3 ? ' aria-current="true"' : ''}><b>${n}</b><span class="muted">${d}</span><span class="${st === 'ok' ? 'muted ok' : 'err'}">${st === 'ok' ? `${ic('done')}Last fetch ${t}` : `${st} · last good ${t}`}</span></button>`).join('')}
<p class="muted">Standard plug-ins come with Wandbild and need only their settings; the Home Assistant ones use the connection in Settings. Code and Config plug-ins are added ones.</p></section>
<section class="panel ed" aria-label="Edit a plug-in"><h2 class="first">Pollen</h2><p class="chk-note">The 06:40 fetch failed (timeout). The TV shows the values from 05:10, the last good fetch, until they are 12 h old.</p>
<label class="f" for="pn">Name</label><input type="text" id="pn" value="Pollen">
<label class="f" for="pu">Address</label><input type="text" id="pu" value="https://api.example.org/pollen?lat=…">
<label class="f" for="ps">Secret, from Settings › Secrets</label>${noSecret ? '<select id="ps" aria-describedby="psh"><option>None</option></select><p class="muted" id="psh" style="margin-top:var(--tw-s-1)">No plug-in secret yet. In Settings › Secrets, add one whose name starts with PLUGIN_.</p>' : '<select id="ps" aria-describedby="psh"><option>PLUGIN_POLLEN_KEY</option><option>None</option></select><p class="muted" id="psh" style="margin-top:var(--tw-s-1)">Only secrets whose name starts with PLUGIN_ are offered. Add one in Settings › Secrets, for example PLUGIN_POLLEN_KEY.</p>'}
<div class="two"><div><label class="f" for="pe">Fetch every</label><select id="pe"><option>1 h</option><option>6 h</option><option>12 h</option><option>24 h</option><option selected>Only when a screen needs it</option></select></div><div><label class="f" for="po">Old after</label><select id="po"><option>12 h</option></select></div></div>
<label class="f">Fields</label><table class="t"><tbody><tr><td class="muted">In the answer</td><td class="muted">Data key</td></tr><tr><td>data.birch</td><td>pollen_birch</td></tr><tr><td>data.grass</td><td>pollen_grass</td></tr></tbody></table>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">${ic('add')}Add a field</button><button class="btn sm">Test fetch</button></div>
<p class="muted" style="margin-top:var(--tw-s-1)">Last test: pollen_birch = 2, pollen_grass = 0.</p>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button><button class="btn del">Remove this plug-in</button></div></section></div></main>`;

// ---------- #27 (WF11 in colour): a plug-in's own designs. Each says the space it needs in the size words of the manifest
// (cell < wide < full, Ulf's D3); approve once; Used in names the templates that place it. Until approved, plain text.
const STRIP = `<div class="strip"><div>${[['9:00', '0°'], ['12:00', '2°'], ['15:00', '3°'], ['18:00', '1°']].map(([h, t]) => `<span><b>${h}</b>${t}</span>`).join('')}</div><p>Schnee ab 14 Uhr</p></div>`;
const DESIGNS = [['Weather card', 'The next three days, with a picture for each', `<img src="${R}sources/admin/thumbs/design-weather-card.jpg" alt="">`, 'Needs a wide area or the full area.', 'Approved on 8 Dec', 'Used in: Art and the day, in its custom area.'],
  ['Hourly strip', 'The next 12 hours as a strip', STRIP, 'Fits any area.', 0, 'Not placed in a template yet.']];
const designsPart = `<section class="panel ed" aria-label="Designs of Weather"><h2 class="first">Weather</h2><p class="muted">Code plug-in · every 1 h</p>
<h3>Its own designs</h3>${DESIGNS.map(([n, d, pic, need, ok, used]) => `<article class="dsg" aria-label="Design: ${n}"><div class="thumb" role="img" aria-label="Sample of ${n}">${pic}</div><div><b>${n}</b><p>${d}</p><p class="muted">${need}</p><p class="muted">${used}</p>
${ok ? `<p class="ok">${ic('done')}${ok}</p>` : '<p><b>Waiting for your approval</b></p><div class="row" style="margin-top:var(--tw-s-1)"><button class="btn pri sm">Approve</button></div>'}</div></article>`).join('')}
<p class="muted" style="margin-top:var(--tw-s-2)">A design comes with the plug-in and shows on the TV only after you approve it. Until then, and where an area is too small, the data shows as plain text. If the plug-in changes a design, it needs your approval again.</p>
<h3>Plain text</h3><div class="tvblk">−2° bis 3°, Schnee ab 14 Uhr</div><p class="muted" style="margin-top:var(--tw-s-1)">The standard block, always available.</p>
<p class="muted" style="margin-top:var(--tw-s-3)">A template places a design in its custom area: Look › Templates.</p></section>`;
const pluginDesigns = () => { const s = plugins().replace('class="dl pl" aria-current="true"', 'class="dl pl"').replace('<button class="dl pl"><b>Weather</b>', '<button class="dl pl" aria-current="true"><b>Weather</b>'), i = s.indexOf('<section class="panel ed" aria-label="Edit a plug-in">');
  return s.slice(0, i) + designsPart + '</div></main>'; };

// ---------- Milestone 1 (#4–#10, #52): sign-in, Start, Displays, People, Settings, API access, empty states. Family sees Setup without its buttons; Try now is its one button.
const TOKEN = 'wb_SAMPLE-not-a-real-token-4f7Kq2Zr';
const once = (what, value, help) => `<div class="note once" role="status"><h3>${what}, shown once</h3><div class="tok"><code>${value}</code><button class="btn sm">Copy</button></div><p class="muted">${help}</p></div>`;
const solo = body => `<main class="ad-solo"><img class="on-light" src="${R}logo/lockup.svg" alt="Wandbild"><img class="on-dark" src="${R}logo/lockup-on-dark.svg" alt="Wandbild">${body}</main>`;
const paste = `<label class="f" for="tk">Your token</label><input type="password" id="tk" placeholder="wb_…" autocomplete="off">
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">Sign in</button></div>
<p class="muted" style="margin-top:var(--tw-s-4)">On another device: an Admin gives you a token in Setup › People. This device keeps it, so you paste it once.</p>
<p class="muted" style="margin-top:var(--tw-s-2)">First time? Open the setup link the install step printed. It works once, for 15 minutes. If it was used or has expired, run <code>python -m wandbild.store caller link</code> on the server for a new one.</p>`;
const signIn = () => solo(`<h1>Sign in</h1><p>Paste your token to plan what the wall shows.</p>${paste}`);
const notSignedIn = () => solo(`<h1>Not signed in</h1><div class="note err"><p><b>This device's token was revoked or is wrong.</b></p><p class="muted">Get a new token from an Admin and paste it here. If you are the Admin, run <code>python -m wandbild.store caller link</code> on the server for a new setup link.</p></div>${paste}`);
const offline = () => solo(`<h1>Wandbild can't be reached</h1><p>The app works on the home network only. Connect to the home Wi-Fi, then try again.</p><div class="row" style="margin-top:var(--tw-s-4)"><button class="btn pri">Try again</button></div>`);

const STEPS = [['Secrets', 'Type the tokens and keys once', 1], ['Home Assistant', 'Connect it for the calendar', 1], ['AI for tagging', 'Pick a provider and a model', 1], ['A display', 'Pair the TV with its remote, or open a web screen', 0], ['People', 'Add the family; give a token to whoever signs in', 0], ['Pictures', 'Import the first pictures', 0], ['Day types and slot plan', 'Check what the TV shows when; the defaults work', 0]];
const start = fam => () => `${menu('Start', fam)}<main class="ad-main"><div class="ad-h"><h1>Getting started</h1><small>3 of 7 done</small></div>
<div class="two"><ol class="steps">${STEPS.map(([n, d, ok], i) => `<li><span><b>${n}</b><span class="src">${d}</span></span>${ok ? `<span class="row tight"><span class="muted done">${ic('done')}Done</span>${fam ? '' : '<button class="btn sm">Change</button>'}</span>` : fam ? '<span class="muted">Open</span>' : `<button class="btn sm${i === 3 ? ' pri' : ''}">Start</button>`}</li>`).join('')}</ol>
<div><h2 class="first">What you need</h2><p>A Samsung The Frame or any screen with a browser on the home network, Home Assistant for the calendar, a key for the AI, and a few pictures.</p>
<p class="muted" style="margin-top:var(--tw-s-3)">${fam ? 'An Admin does these steps; you can follow along here.' : 'This page stays under Setup › Start. Until every step is done, the slot plan shows a reminder.'}</p></div></div></main>`;

// Displays: the list says the state and the reason; the edit side is Admin only
const DL = [['Hallway', 'The Frame · Evening Snow at Kambara · answered 07:42'], ['Living room', 'The Frame · TV off until 18:00 (slot plan)'], ['Kitchen', null], ['Kitchen tablet', 'Web screen · showing ours · checked in 07:41']];
const dlist = (cur, extra = '') => `<aside>${DL.map(([n, d]) => `<button class="dl"${n === cur ? ' aria-current="true"' : ''}><b>${n}</b>${d ? `<span class="muted">${d}</span>` : '<span class="err">Not reachable since 07:15</span><span class="muted"> Is the TV on and on the network?</span>'}</button>`).join('')}${extra}<p class="muted">Apple TV and Hisense CanvasTV come later, as their own kinds.</p></aside>`;
const LOG = [['07:42', 'Picture changed: Evening Snow at Kambara'], ['06:00', 'Slot Early started'], ['22:00', 'Slot Night: TV off'], ['18:00', 'Slot Evening started']];
const now = (family) => `<div class="status"><section class="tvstate" aria-label="Now on this display"><div class="tv"><div class="scr mat" style="background:${P('snow').colour}">${fr('snow')}</div></div><p><b>Art Mode · Evening Snow at Kambara</b><small>Slot Early, School day · since 06:00 · answered 07:42</small></p></section></div>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Try now</button><span class="muted">Checks the TV and shows the right picture at once.</span></div>
<h2>What happened</h2><table class="t"><tbody>${LOG.map(r => `<tr><td style="width:72px">${r[0]}</td><td>${r[1]}</td></tr>`).join('')}</tbody></table>${family ? '' : '<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Show the whole log</button></div>'}`;
const pairSteps = st => `<ol class="steps">${['Turn the TV on, on the same network as Wandbild', 'Press Pair', 'On the TV, choose Allow with the remote'].map((t, i) => `<li><span>${t}</span>${i < st ? `<span class="muted done">${ic('done')}Done</span>` : i === st ? '<span class="muted">Waiting, 48 s left</span>' : '<span class="muted">Next</span>'}</li>`).join('')}</ol>`;
const kind = k => `<label class="f" for="k">Kind</label><select id="k"><option>${k}</option><option>${k === 'Web screen' ? 'Samsung The Frame' : 'Web screen'}</option><option disabled>Apple TV (later)</option></select>`;
const displays = () => `${menu('Displays')}<main class="ad-main"><div class="ad-h"><h1>Displays</h1><button class="btn sm">Add a display</button></div>
<div class="disp">${dlist('Hallway')}<section><h2 class="first">Hallway</h2>${now()}
<h2>Connection</h2><div class="two"><div><label class="f" for="n">Name</label><input type="text" id="n" value="Hallway">${kind('Samsung The Frame')}
<label class="f" for="ip">Network address</label><input type="text" id="ip" value="192.0.2.60"></div>
<div><h3 style="margin-top:var(--tw-s-4)">Pairing</h3>${pairSteps(3)}<p class="muted" style="margin-top:var(--tw-s-2)">Paired 3 Dec. The TV reports 3840 × 2160 and Art Mode. Its token is kept on the host.</p>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Pair again</button></div></div></div>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button><span class="muted" role="status">Saved</span><button class="btn del">Remove this display</button></div></section></div></main>`;
const pairing = () => `${menu('Displays')}<main class="ad-main"><div class="ad-h"><h1>Displays</h1></div>
<div class="disp">${dlist('', '<button class="dl" aria-current="true"><b>Bedroom</b><span class="muted">The Frame · pairing, step 3 of 3</span></button>')}<section><h2 class="first">Add a display: Bedroom</h2>
<div class="two"><div><label class="f" for="n">Name</label><input type="text" id="n" value="Bedroom">${kind('Samsung The Frame')}
<label class="f" for="ip">Network address</label><input type="text" id="ip" value="192.0.2.62"></div>
<div><h3 style="margin-top:var(--tw-s-4)">Pairing</h3>${pairSteps(2)}<p class="muted" style="margin-top:var(--tw-s-2)">The TV shows "Allow Wandbild?". If nothing happens in 60 s, check that the TV is on and press Pair again.</p>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Cancel pairing</button></div></div></div></section></div></main>`;
const webScreen = () => `${menu('Displays')}<main class="ad-main"><div class="ad-h"><h1>Displays</h1><button class="btn sm">Add a display</button></div>
<div class="disp">${dlist('Kitchen tablet').replace('Web screen · showing ours · checked in 07:41', 'Web screen · not checked in yet')}<section><h2 class="first">Kitchen tablet</h2>
${once('Screen address', `http://192.0.2.5:8080/api/v1/displays/4/screen?token=${TOKEN}`, 'Open it in the device\'s browser, full screen. It holds this display\'s own token, so no other picture is reachable from it. Wandbild can\'t show it again: Make a new address revokes this one.')}
<p style="margin-top:var(--tw-s-4)"><b>Unknown</b> <span class="muted">· not checked in yet. Once the page is open, it shows "showing ours".</span></p>
<h2>Connection</h2><div class="two"><div><label class="f" for="n">Name</label><input type="text" id="n" value="Kitchen tablet">${kind('Web screen')}</div>
<div><p class="muted" style="margin-top:var(--tw-s-4)">The page shows this display's picture full screen and changes by itself with the slot. In an off slot it goes black.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Make a new address</button></div></div></div>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button><span class="muted" role="status">Saved</span><button class="btn del">Remove this display</button></div></section></div></main>`;
const ro = rows => `<dl class="meta ro">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
const displaysFamily = () => `${menu('Displays', 1)}<main class="ad-main"><div class="ad-h"><h1>Displays</h1></div>
<div class="disp">${dlist('Kitchen')}<section><h2 class="first">Kitchen</h2>
<div class="note err"><p><b>Not reachable since 07:15</b></p><p class="muted">Is the TV on and on the network? Wandbild tries again every minute.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Try now</button></div></div>
<h2>What happened</h2><table class="t"><tbody>${[['07:15', 'No answer from the TV'], ['06:00', 'Slot Early started'], ['22:00', 'Slot Night: TV off']].map(r => `<tr><td style="width:72px">${r[0]}</td><td>${r[1]}</td></tr>`).join('')}</tbody></table>
<h2>Connection</h2>${ro([['Kind', 'Samsung The Frame'], ['Network address', '192.0.2.61'], ['Paired', '3 Dec']])}
<p class="muted" style="margin-top:var(--tw-s-3)">You can see the displays and press Try now. An Admin changes them.</p></section></div></main>`;
const empty = (cur, title, h, p, b) => `${menu(cur)}<main class="ad-main"><div class="ad-h"><h1>${title}</h1></div><div class="panel empty"><h2 class="first">${h}</h2><p>${p}</p><div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">${b}</button></div></div></main>`;
const displaysEmpty = () => empty('Displays', 'Displays', 'No display yet', 'Turn the TV on and keep it on the same network as Wandbild. Pairing takes three steps and the TV remote. A tablet or any screen with a browser can be a web screen instead.', 'Add a display');
const peopleEmpty = () => empty('People', 'People', 'No people yet', 'Timetables, birthdays and drawings need people. Children usually need no sign-in. You are signed in as the first Admin. That is not a person: add yourself too if your birthday should be on the TV.', 'Add a person');

// People: the role lives on the person's caller; choosing Family or Admin makes a token, shown once. After a Save the page goes
// back to the top: a new token stands above the list, otherwise one line says who is saved (#321).
const PCOL = ['Plum', 'Raspberry', 'Magenta', 'Violet', 'Blue', 'Turquoise', 'Teal', 'Leaf', 'Mustard', 'Brown', 'Stone'];
const pc = c => `style="--c:var(--wb-person-${c.toLowerCase()})"`;
const psw = c => `<span class="sw" style="background:var(--wb-person-${c.toLowerCase()})"></span>${c}`;
const PEOPLE = [['Alex', 'Adult · Admin', 'Blue'], ['Sam', 'Adult · Family'], ['Mia', 'Kid · no sign-in', 'Plum'], ['Jonas', 'Kid · no sign-in', 'Teal'], ['Oma Lisi', 'Guest · birthday only']];
const addPerson = `<button class="dl addp">${ic('add')}<b>Add a person</b></button>`;
const plist = (cur, list, after = '') => `<aside>${list.map(([n, d, c]) => `<button class="dl${c ? ' pc' : ''}"${n === cur ? ' aria-current="true"' : ''}><span><b>${n}</b><span class="muted">${d}</span></span>${c ? `<span class="col" ${pc(c)}>${c}</span>` : ''}</button>`).join('')}${after}</aside>`;
const rng = (label, xs, on) => `<div class="range" role="group" aria-label="${label}">${xs.map(x => `<button aria-pressed="${x === on}">${x}</button>`).join('')}</div>`;
const ROLES = `<h2>Roles</h2><p class="muted">This only explains the roles. Nothing here changes a person.</p><table class="t" style="margin-top:var(--tw-s-2)"><tbody>${[['Kid', 'Usually no sign-in. The timetable, birthday and drawings show on the TV.'], ['Family', 'Sees every screen except API access. Can use Try now on a display.'], ['Admin', 'Sees every screen. Can add, change or remove anything.']].map(([k, v]) => `<tr><td style="width:84px"><b>${k}</b></td><td>${v}</td></tr>`).join('')}</tbody></table><p class="muted" style="margin-top:var(--tw-s-2)">At least one Admin always stays.</p>`;
const person = ({ list, n, kind, colour, birthday, sign, top, hint = '' }) => `${menu('People')}<main class="ad-main"><div class="ad-h"><h1>People</h1><button class="btn sm">Add a person</button></div>
${top}<div class="disp">${plist(n, list, addPerson + hint)}<section><h2 class="first">${n}</h2>
<div class="two"><div><label class="f" for="n">Name on the TV</label><input type="text" id="n" value="${n}">
<label class="f">Kind</label>${rng('Kind', ['Kid', 'Adult', 'Guest'], kind)}
<label class="f">Colour on the TV</label><div class="pal" role="group" aria-label="Colour on the TV">${['None', ...PCOL].map(c => `<button aria-pressed="${c === colour}"${c === 'None' ? '' : ` class="c" ${pc(c)}`}>${c}${c === colour ? ic('done') : ''}</button>`).join('')}</div>
<label class="f" for="bd">Birthday</label><input type="text" id="bd" value="${birthday}">
<label class="f">Sign-in</label>${rng('Sign-in', ['No sign-in', 'Family', 'Admin'], sign)}</div><div>${ROLES}</div></div>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button><button class="btn del">Remove ${n}</button></div></section></div></main>`;
const people = () => person({ list: PEOPLE, n: 'Sam', kind: 'Adult', colour: 'None', birthday: '3 May', sign: 'Family',
  top: once('Sam\'s token', TOKEN, 'Paste it once on Sam\'s phone or laptop. Wandbild can\'t show it again. No sign-in revokes it.') });
// The first child is saved. The hint stays while the sign-in has no person and the list has no adult.
const peopleSaved = () => person({ list: [PEOPLE[2]], n: 'Mia', kind: 'Kid', colour: 'Plum', birthday: '14 March', sign: 'No sign-in',
  top: `<p class="done" role="status" style="margin-bottom:var(--tw-s-3)"><span class="done">${ic('done')}</span><b>Mia is saved.</b></p>`,
  hint: '<p class="muted">You are signed in as an Admin. That is not a person: add yourself too if your birthday should be on the TV.</p>' });
const peopleFamily = () => `${menu('People', 1)}<main class="ad-main"><div class="ad-h"><h1>People</h1></div>
<div class="disp">${plist('Mia', PEOPLE)}<section><h2 class="first">Mia</h2>${ro([['Kind', 'Kid'], ['Colour on the TV', psw('Plum')], ['Birthday', '14 March'], ['Sign-in', 'No sign-in']])}
<p class="muted" style="margin-top:var(--tw-s-3)">You can see the household. An Admin changes it.</p>${ROLES}</section></div></main>`;

// Settings: secrets are written once and never shown; each connection has its state and a test
const SECRETS = [['HA_LONG_LIVED_TOKEN', 'Set 3 Dec', 'Home Assistant'], ['ANTHROPIC_API_KEY', 'Set 3 Dec', 'AI for tagging'], ['WANDBILD_CAL_SCHOOL', 'Set 4 Dec', 'School calendar'], ['FRAME_HALLWAY_TOKEN', 'Set by pairing', 'Display Hallway'], ['TELEGRAM_BOT_TOKEN', 'Missing', 'Notices: stopped'], ['PLUGIN_POLLEN_KEY', 'Set 5 Dec', 'Plug-in Pollen']];
const conn = (bad, ok, err, help) => bad ? `<div class="note err"><p><b>${err}</b></p><p class="muted">${help}</p></div>` : `<p class="done"><span class="done">${ic('done')}</span><b>${ok}</b></p>`;
// #25: an Admin adds a secret for a plug-in; its name must start with PLUGIN_, its value is written once and never read back
const ADDSECRET = `<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">${ic('add')}Add a secret for a plug-in</button></div>`;
const ADDFORM = `<section class="panel" aria-label="Add a secret for a plug-in" style="margin-top:var(--tw-s-2)"><h3 class="first">Add a secret for a plug-in</h3>
<label class="f" for="sn">Name</label><input type="text" id="sn" value="PLUGIN_POLLEN_KEY" aria-describedby="snh" autocomplete="off" spellcheck="false"><p class="muted" id="snh" style="margin-top:var(--tw-s-1)">Starts with PLUGIN_. Only plug-ins can use it.</p>
<label class="f" for="sv">Value</label><input type="password" id="sv" value="sample-value" autocomplete="off">
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Save</button><button class="btn sm">Cancel</button></div></section>`;
const settingsAdd = () => settings(0, 0)().replace(ADDSECRET, ADDFORM);
const settingsAddBad = () => settings(0, 0)().replace(ADDSECRET, ADDFORM.replace('value="PLUGIN_POLLEN_KEY" aria-describedby="snh"', 'value="POLLEN_KEY" aria-invalid="true" aria-describedby="snerr"').replace('<p class="muted" id="snh" style="margin-top:var(--tw-s-1)">Starts with PLUGIN_. Only plug-ins can use it.</p>', '<p class="errt" id="snerr" role="alert" style="margin-top:var(--tw-s-1)"><b>The name must start with PLUGIN_.</b></p>'));
const settings = (bad, fam) => () => fam ? settingsFamily() : `${menu('Settings')}<main class="ad-main"><div class="ad-h"><h1>Settings</h1></div>
<div class="two"><section><h2 class="first">Secrets</h2><table class="t"><tbody>${SECRETS.map(([n, st, u]) => `<tr><td style="overflow-wrap:anywhere"><b>${n}</b><span class="src">${u}</span></td><td style="width:110px">${st === 'Missing' ? '<b class="errt">Missing</b>' : st}</td><td style="width:120px">${st === 'Set by pairing' ? '<span class="muted">On Displays</span>' : `<button class="btn sm">${st === 'Missing' ? 'Set value' : 'Replace'}</button>`}</td></tr>`).join('')}</tbody></table>
${ADDSECRET}<p class="muted" style="margin-top:var(--tw-s-2)">You type a value once. Wandbild keeps it encrypted on the server and never shows it again; other screens name the secret, never its value.</p></section>
<section><h2 class="first">Home Assistant</h2>${conn(bad, 'Connected · Home Assistant 2026.12.1 · tested 07:40', 'Offline: Home Assistant does not answer · since 07:15', 'The calendar waits, and day types fall back to Free day. Wandbild tries again every 5 minutes.')}
<label class="f" for="ha">Address</label><input type="text" id="ha" value="http://192.0.2.10:8123">
<p class="muted" style="margin-top:var(--tw-s-2)">Token: HA_LONG_LIVED_TOKEN from Secrets, made for a Home Assistant user just for Wandbild.</p>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Test the connection</button></div>
<h3 style="margin-top:var(--tw-s-4)">Uses it</h3><p class="muted">Calendar (day types)</p></section></div>
<div class="two" style="margin-top:var(--tw-s-5)"><section><h2 class="first">AI for tagging</h2>${conn(bad, 'Connected · tested 07:40', 'Not allowed: ANTHROPIC_API_KEY was refused at 06:40', 'Art import is paused. Replace the value in Secrets.')}
<label class="f">Provider</label>${rng('Provider', ['Anthropic', 'OpenRouter', 'On the device'], 'Anthropic')}
<label class="f" for="m">Model</label><select id="m"><option>Claude Sonnet 5.5</option><option>Claude Haiku 5.5</option><option>Claude Opus 5.5</option></select>
<p class="muted" style="margin-top:var(--tw-s-2)">Key: ANTHROPIC_API_KEY from Secrets.</p>
<label class="f" for="cap">Monthly cap (EUR)</label><input type="text" id="cap" value="5" inputmode="decimal" style="max-width:8rem"><p class="muted">Default 5 EUR. At the cap, tagging pauses until next month or until you raise it.</p>
<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Test the connection</button></div></section>
<section><h2 class="first">Where the pictures go</h2><p>With Anthropic or OpenRouter, one 1024 px copy of each picture, EXIF removed, goes to the provider named here. Private cards are included.</p><p class="muted" style="margin-top:var(--tw-s-2)">On the device: no picture leaves the house. It needs a Mac running the Wandbild helper.</p></section></div>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button></div></main>`;

const settingsFamily = () => `${menu('Settings', 1)}<main class="ad-main"><div class="ad-h"><h1>Settings</h1></div>
<div class="two"><section><h2 class="first">Secrets</h2><table class="t"><tbody>${SECRETS.map(([n, st, u]) => `<tr><td style="overflow-wrap:anywhere"><b>${n}</b><span class="src">${u}</span></td><td style="width:130px">${st === 'Missing' ? '<b class="errt">Missing</b>' : st}</td></tr>`).join('')}</tbody></table></section>
<section><h2 class="first">Connections</h2>${ro([['Home Assistant', 'Connected · 2026.12.1 · tested 07:40'], ['AI for tagging', 'Anthropic · Connected · tested 07:40']])}
<p class="muted" style="margin-top:var(--tw-s-3)">You can see what is set up. An Admin changes it.</p>
<h2>Change the picture</h2><p>How often a display gets a new picture.</p><p><b>Once a day</b></p></section></div></main>`;

// API access: Admin only; display tokens are on each display
const CALLERS = [['Alex', 'Admin', 'Person · 3 Dec', '07:42', 'last'], ['Sam', 'Family', 'Person · 10 Dec', '07:30'], ['Home Assistant', 'Family', '4 Dec', '07:40'], ['Shortcuts', 'Family', 'just now', 'never']];
const api = () => `${menu('API access')}<main class="ad-main"><div class="ad-h"><h1>API access</h1></div>
<div class="plan"><section>${once('Shortcuts\' token', TOKEN, 'Paste it into the caller. Wandbild can\'t show it again.')}
<table class="t" style="margin-top:var(--tw-s-4)"><thead><tr><td><b>Caller</b></td><td><b>Role</b></td><td class="only-d"><b>Created</b></td><td><b>Last used</b></td><td></td></tr></thead><tbody>${CALLERS.map(([n, r, c, u, last]) => `<tr><td><b>${n}</b><span class="src only-m">${c}</span></td><td>${r}</td><td class="only-d">${c}</td><td>${u}</td><td style="width:120px">${last ? '<button class="btn sm" disabled>Revoke</button><span class="src">The last Admin stays</span>' : '<button class="btn sm">Revoke</button>'}</td></tr>`).join('')}
<tr class="gone"><td><b>Old backup script</b></td><td>Admin</td><td class="only-d">1 Dec</td><td colspan="2">Revoked 5 Dec</td></tr></tbody></table>
<p class="muted" style="margin-top:var(--tw-s-2)">Revoking takes effect at the caller's next call. Display tokens are on each display, under Displays.</p></section>
<section class="panel"><h2 class="first">Create a caller</h2><p class="muted">For Home Assistant, a script or a shortcut. People get their token in People.</p>
<label class="f" for="cn">Name</label><input type="text" id="cn" value="" placeholder="Backup script">
<label class="f">Role</label>${rng('Role', ['Family', 'Admin'], 'Family')}
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">Create</button></div></section></div></main>`;

// ---------- AD32 Preview (#15, WF09/WF20): what each slot of a chosen day builds on one display, and why
const PREV = [['06:00', 'Early', 'Art and the day', 'day', 'winter', 'Plan: School day, Early uses Art and the day.', 'Winter, City'], ['08:00', 'Day', 'Art only', 'art', 'mountain', 'Plan: School day, Day uses Art only.', 'Winter, Mountains'], ['13:00', 'Afternoon', 'Art only', 'art', 'clouds', 'Plan: School day, Afternoon uses Art only.', 'Clouds, Autumn'], ['18:00', 'Evening', 'Half and half', 'half', 'wave', 'Plan: School day, Evening uses Half and half. Tomorrow is a Free day.', 'Sea, Waves'], ['22:00', 'Night', 'TV off', 'off', null, 'Plan: School day, Night is TV off until 06:00.', null]];
// what a hold shows: an upload, a screen of the plan, or a vault picture by its title (without one: "a picture from the vault")
const HELD = { hold: 'the picture you sent', holdscreen: 'the screen you chose', holdcard: `the picture ${P('snow').title}` };
const pvCard = ([t, n, tpl, kind, pid, why, tags], v) => { const none = v === 'none' && n === 'Afternoon', load = v === 'loading', held = HELD[v] && kind !== 'off' && !(v === 'holdcard' && n === 'Evening'), early = HELD[v] ? true : v === 'normal' && n === 'Early';
  const shot = load ? '<div class="tv"><div class="tv-off" style="aspect-ratio:16/9">Loading</div></div>' : none ? '<div class="tv"><div class="scr mat"><span class="fr" style="--m:#EFEBE1"><span style="font-size:12px;white-space:nowrap;color:#4A4438">No picture</span></span></div></div>' : mini(kind, pid);
  const gate = held ? `The display shows ${HELD[v]} until 17:30. This screen follows after it.` : v === 'normal' && n === 'Early' ? 'Hallway stays off until 07:00. This screen shows from then on.' : '';
  return `<li class="pv${kind === 'off' ? ' off' : ''}"><div class="pvs">${shot}</div><div class="pvt"><h3><span class="muted">${t}</span> ${n} · ${kind === 'off' ? 'TV off' : tpl}</h3>${load ? '<p class="muted">Loading…</p>' : `<p><b>Why:</b> ${why}</p>${kind === 'off' ? '' : none ? '<p class="errt"><b>No picture:</b> the rule Winter finds none that was not shown in the last 7 days.</p><p><button class="btn sm">Open Art selection</button></p>' : `<p><b>Picture:</b> ${P(pid).title} · ${tags}</p>`}${gate && !early ? '' : ''}${gate ? `<p class="note" style="margin:0"><b>${held ? 'Hold' : 'Quiet hours'}.</b> ${gate}</p>` : ''}`}</div></li>`; };
const preview = (v = 'normal') => `${menu('Preview')}<main class="ad-main">
<div class="ad-h"><h1>Preview</h1><div class="row"><label for="pd" class="muted">Display</label><select id="pd" style="width:auto"><option>Hallway · The Frame</option><option>Living room · The Frame</option></select></div></div>
<p class="muted">Each display has its own plan.</p>
<div class="row" style="margin:var(--tw-s-3) 0"><div class="range" role="group" aria-label="Day"><button aria-pressed="${v === 'holdcard'}">Today</button><button aria-pressed="${v !== 'none' && v !== 'holdcard'}">Tomorrow</button></div><label for="pdate" class="muted">Or a date</label><input type="text" id="pdate" value="${v === 'none' ? 'Fri 18 Dec' : 'Mon 14 Dec'}" style="width:9em"></div>
<p><b>${v === 'none' ? 'Friday, 18 December' : 'Monday, 14 December'}</b> · School day</p>
<div class="note" style="margin:var(--tw-s-3) 0"><p>Preview follows the plan and the rules. Sensors can still turn the display off; Displays › Now on this display shows why.</p></div>
<ol class="pvl">${PREV.map(r => pvCard(r, v)).join('')}</ol></main>`;
// ---------- Quiet hours (#83) and Show now with a hold (#84): the house window in Settings, a display's own window, the Show now panel, a hold, upload errors.
const timeIn = (id, v, bad) => `<input type="time" id="${id}" value="${v}" style="width:8em"${bad ? ' aria-invalid="true" aria-describedby="qerr"' : ''}>`;
const quietHouse = bad => `<section style="margin-top:var(--tw-s-5)"><h2 class="first">Quiet hours</h2><p>No automatic sends in this window. The TV stays as it is and nothing wakes it. Show now still works.</p>
<div class="row" style="margin-top:var(--tw-s-2)"><label for="qs" class="muted">From</label>${timeIn('qs', bad ? '22:00' : '22:00', bad)}<label for="qe" class="muted">To</label>${timeIn('qe', bad ? '22:00' : '06:00', bad)}</div>
${bad ? '<p class="errt" id="qerr" role="alert" style="margin-top:var(--tw-s-2)"><b>From and To must differ.</b></p>' : ''}
<p class="muted" style="margin-top:var(--tw-s-2)">Vienna time. A window can cross midnight: 22:00 to 06:00 runs overnight. Leave both empty for no quiet hours. A display can have its own window, which replaces this one for that display.</p></section>`;
// The house default of "Change the picture" (#60): a display's own rate replaces it (frames 73 and 74).
const rateHouse = `<section style="margin-top:var(--tw-s-5)"><h2 class="first">Change the picture</h2><p>How often a display gets a new picture.</p>
<div style="margin-top:var(--tw-s-2)"><div class="range wrap" role="group" aria-label="Change the picture">${['Every hour', 'Every 3 hours', 'Every 6 hours', 'Once a day'].map(x => `<button aria-pressed="${x === 'Once a day'}">${x}</button>`).join('')}</div></div>
<p class="muted" style="margin-top:var(--tw-s-2)">A display can have its own rate, which replaces this one for that display. A Frame TV gets a new upload with each change.</p></section>`;
const settingsQuiet = bad => () => settings(0, 0)().replace('<div class="foot">', quietHouse(bad) + rateHouse + '<div class="foot">');
const displayQuiet = () => displays().replace('<div class="foot">', `<h2>Quiet hours</h2><div class="two"><div>${rng('Quiet hours', ['House window', 'Own window'], 'Own window')}
<div class="row" style="margin-top:var(--tw-s-2)"><label for="dqs" class="muted">From</label>${timeIn('dqs', '21:30')}<label for="dqe" class="muted">To</label>${timeIn('dqe', '07:00')}</div></div>
<div><p class="muted">The house window is 22:00 to 06:00 (Settings). An own window replaces it for Hallway.</p></div></div><div class="foot">`);
const TRY = '<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Try now</button><span class="muted">Checks the TV and shows the right picture at once.</span></div>';
const showPanel = v => `<div class="panel" style="margin-top:var(--tw-s-4)"><h3 class="first">Show now</h3><p class="muted">Sends one picture by hand. Quiet hours do not stop it.</p>
<label class="f">What to show</label>${rng('What to show', ['A screen of the plan', 'Your picture'], v === 'picture' || v === 'error' ? 'Your picture' : 'A screen of the plan')}
${v === 'picture' || v === 'error' ? `<label class="f" for="pf">Picture</label><div class="row"><button class="btn sm" id="pf" type="button"${v === 'error' ? ' aria-invalid="true" aria-describedby="perr"' : ''}>Choose a picture</button><span class="muted">${v === 'error' ? 'garden-party.heic' : 'garden-party.jpg · 3.2 MB'}</span></div>
${v === 'error' ? '<p class="errt" id="perr" role="alert"><b>Only JPEG and PNG.</b> Convert it first, then choose it again.</p>' : ''}<p class="muted">JPEG or PNG, up to 20 MB. It is shown whole, with black bars if it does not fit, never cropped.</p>`
 : '<label class="f" for="ps">Screen</label><select id="ps"><option>Early · Art and the day</option><option>Day · Art only</option><option>Afternoon · Art only</option><option>Evening · Half and half</option></select>'}
<label class="f" for="pl">How long</label><select id="pl"><option>Until this slot ends (17:30)</option><option>30 minutes</option><option>1 hour</option><option>2 hours</option><option>Until tonight (22:00)</option></select>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn">Show now</button></div></div>`;
const heldNote = v => `<div class="note" style="margin-top:var(--tw-s-4)" role="status"><p><b>Held until 17:30</b></p><p class="muted">The display shows ${HELD[v]}. The plan follows after it. Quiet hours do not end a hold.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">End hold</button><button class="btn sm">Show something else</button></div></div>`;
const displayShow = v => () => displays().replace(TRY, TRY + (HELD[v] ? heldNote(v) : showPanel(v)));
// ---------- Milestone 3 (#17, #19, #22, #23): Art review, Art selection, Tags, Art settings.
const rvCard = (id, i, kind) => { const p = { ...P(id) }, ask = kind; if (kind === 'person') p.kind = 'Drawing';
  const body = ask === 'person' ? `<p><b>Which person drew it?</b></p><label class="f" for="dr${i}">Drawn by</label><select id="dr${i}"><option>Choose a person</option><option>Mia</option><option>Jonas</option></select>`
   : ask === 'artist' ? `<p><b>Artist unsure: Pissarro?</b></p><label class="f" for="ar${i}">Artist</label><input type="text" id="ar${i}" value="${p.artist}"><label class="f" for="ti${i}">Title and year</label><input type="text" id="ti${i}" value="Boulevard Montmartre, 1897">`
   : `<p><b>Family friendly: Check first</b></p>${rng('Family friendly', ['Yes', 'Check first', 'No'], 'Check first')}`;
  return `<article class="card k-${p.kind.toLowerCase()}" aria-label="${p.kind}: ${p.title}"><label class="chk"><input type="checkbox"${i === 0 ? ' checked' : ''}> Select</label><div class="mount"><img src="${R}${p.f}" alt="${p.title}"></div>
<p><span class="chip k-${p.kind.toLowerCase()}">${p.kind}</span> <span class="muted">added 9 Dec</span></p>${body}<div class="tgs">${bothTags(id)}</div>
<div class="row"><button class="btn sm">Keep</button><button class="btn sm">Refuse</button><button class="btn sm">Change tags</button></div></article>`; };
const reviewTabs = (on, n) => `<div class="range" role="tablist" aria-label="Review">${[['Needs you', n[0]], ['Done', n[1]], ['Refused', n[2]]].map(([t, c]) => `<button role="tab" aria-selected="${t === on}" aria-pressed="${t === on}">${t} · ${c}</button>`).join('')}</div>`;
const review = (v = 'needs') => `${menu('Review')}<main class="ad-main"><div class="ad-h"><h1>Art review</h1></div>${reviewTabs('Needs you', v === 'empty' ? [0, 12, 2] : [3, 7, 2])}
${v === 'empty' ? `<div class="panel empty" style="margin-top:var(--tw-s-4)"><h2 class="first">Nothing needs you</h2><p class="muted">Every new picture was tagged with enough confidence. Pictures you refused stay under Refused and can be brought back.</p><div class="row" style="margin-top:var(--tw-s-3)"><button class="btn">Open the vault</button></div></div>`
: `<div class="bulk" style="margin-top:var(--tw-s-4)"><label class="chk"><input type="checkbox"> Select all · 3</label><span class="muted">1 selected</span><button class="btn sm">Keep selected</button><button class="btn sm">Refuse selected</button></div>
<div class="cards">${rvCard('snow', 0, 'fam')}${rvCard('winter', 1, 'artist')}${rvCard('flowers', 2, 'person')}</div>
<p class="muted" style="margin-top:var(--tw-s-3)">Keep sets Family friendly to Yes unless you chose otherwise. Refused pictures stay under Refused and can be brought back.</p>`}</main>`;

// Art selection shows only what the server knows (#288, #289): dates, day type, slot, season, tags, never. Calendar entries, relevant
// items, birthdays and the weather come back into the frames with their server slices (#22).
// An open end reads "From 24 Dec 2026" or "Until 26 Dec 2026"; with Every year it is filled in, "1 Dec to 31 Dec" or "1 Jan to 26 Dec",
// because the server lets a yearly range without an end stop on 31 Dec.
// A display uses the shared rules or has its own list, which starts as a copy and replaces the shared one; pins hold for every display.
// A condition reads: day type or "slot on a day type", then the season, then the dates; nothing set reads "Every day".
// #290: weather and birthday come last: "when it snows", "when it rains", "in a storm", "when it hails", "in fog", "when it is windy",
// "when it is sunny", "when it is cloudy"; "on a birthday". Alone they start with a capital: "When it snows", "On a birthday" (frame 123).
// #457: a day with no Wandbild picture reads "No Wandbild picture"; the reason is said once above the table.
const SELRULES = [['Christmas', '1 Dec to 26 Dec', 'Pictures tagged Christmas or Winter', 1], ['First holidays', 'School holidays, 24 Dec to 28 Dec', 'Pictures tagged Snow or Skiing', 1], ['Winter', 'In winter', 'Pictures tagged Winter, never Storm', 0], ['Free evenings', 'Evening on a Free day', 'Pictures with the tag set in the Slot plan, never Text', 1]];
const NOPIC = 'No Wandbild picture';
const WEEK = [['Thu 24 Dec', 'Christmas (also matches: First holidays, its rule comes later)', '38'], ['Fri 25 Dec', 'Christmas', '38'], ['Sat 26 Dec', 'Christmas', '38'], ['Sun 27 Dec', 'First holidays', '31'], ['Mon 28 Dec', 'First holidays', '31'], ['Tue 29 Dec', NOPIC, '—'], ['Wed 30 Dec', 'Otherwise: Winter, from the Slot plan', '52']];
const WEEKPIN = WEEK.map((r, i) => i === 0 ? [r[0], 'Pinned: Evening Snow at Kambara', '1'] : i === 3 ? [r[0], 'First holidays: every picture tagged Snow or Skiing is under Never show', '0'] : r);
// Hallway shows artworks and drawings only (frame 73), so two days have no picture left.
const WEEKKIND = WEEK.map((r, i) => i === 3 || i === 4 ? [r[0], 'First holidays: every picture tagged Snow or Skiing is of a kind this display does not show', '0'] : r);
const WEEKNONE = WEEK.map(r => r[1] === NOPIC ? r : [r[0], 'Otherwise: Winter, from the Slot plan', '52']);
const rmTag = t => `<span class="tg tg-${OF[t] || 7}">${t}<button class="icbtn" aria-label="Remove ${t}">${ic('remove')}</button></span>`;
const addTag = `<button class="btn sm" aria-label="Add a tag">${ic('add')}</button>`;
const opts = (xs, on) => xs.map(x => `<option${x === on ? ' selected' : ''}>${x}</option>`).join('');
const whenForm = (id, { type = 'Any day type', season = 'Any season', from = '', to = '', yearly = 0 } = {}) => `<h3 style="margin-top:var(--tw-s-4)">When</h3><p class="muted">Everything you set must match. A field left open does not count.</p>
<div class="two" style="gap:0 var(--tw-s-3)"><div><label class="f" for="${id}t">Day type</label><select id="${id}t">${opts(['Any day type', 'School day', 'Free day', 'School holidays', 'Public holiday', 'Day off'], type)}</select></div>
<div><label class="f" for="${id}s">Slot</label><select id="${id}s"${type === 'Any day type' ? ' disabled' : ''}>${opts(type === 'Any day type' ? ['Choose a day type first'] : ['Any slot', 'Early', 'Day', 'Evening', 'Night'], type === 'Any day type' ? '' : 'Evening')}</select></div>
<div><label class="f" for="${id}f">From</label><input type="text" id="${id}f" value="${from}"></div><div><label class="f" for="${id}u">To</label><input type="text" id="${id}u" value="${to}"></div></div>
<label class="chk" style="margin-top:var(--tw-s-1)"><input type="checkbox"${yearly ? ' checked' : ''}> Every year</label><p class="muted">Without From there is no start, without To no end. With Every year, they count as 1 Jan and 31 Dec.</p>
<label class="f" for="${id}n">Season</label><select id="${id}n">${opts(['Any season', 'Spring (March to May)', 'Summer (June to August)', 'Autumn (September to November)', 'Winter (December to February)'], season)}</select>`;
// Every form opens where its thing stands in the list, so on a phone it is in view after the press.
const ruleForm = v => { const add = v === 'add', none = v === 'notag'; return `<div class="panel"><h2 class="first">${add ? 'Add a rule' : 'Edit rule'}</h2><label class="f" for="rn">Name</label><input type="text" id="rn" value="${add ? '' : none ? 'Free evenings' : 'Christmas'}"><p class="muted">The next 7 days show this name.</p>
${whenForm('r', add ? {} : none ? { type: 'Free day' } : { from: '1 Dec 2026', to: '26 Dec 2026', yearly: 1 })}
<h3 style="margin-top:var(--tw-s-4)">Show pictures tagged</h3><div class="tgs">${add || none ? '' : rmTag('Christmas') + rmTag('Winter')}${addTag}</div><p class="muted" style="margin-top:var(--tw-s-1)">${none ? 'No tag: the tag set in the Slot plan counts.' : 'One of these tags is enough. Only main tags count.'}</p>
<h3 style="margin-top:var(--tw-s-4)">Never show pictures tagged</h3><div class="tgs">${none ? rmTag('Text') : ''}${addTag}</div><p class="muted" style="margin-top:var(--tw-s-1)">Main tags and other tags count.</p>
<p class="muted" style="margin-top:var(--tw-s-3)">${add ? 'Give the rule a name and at least one tag, to show or never to show.' : none ? '49 pictures match.' : '38 pictures match.'}</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn pri">Save</button><button class="btn">Cancel</button></div></div>`; };
const picRow = (id, control) => `<div class="pickp"><img src="${R}${P(id).f}" alt=""><div><b>${P(id).title}</b><br><span class="muted">${P(id).artist}</span></div>${control}</div>`;
const exForm = `<div class="panel" style="margin-top:var(--tw-s-3)"><h2 class="first">Add an exception</h2><h3>Never show pictures tagged</h3><div class="tgs">${rmTag('Halloween')}${addTag}</div><p class="muted" style="margin-top:var(--tw-s-1)">Main tags and other tags count.</p>
<h3 style="margin-top:var(--tw-s-4)">Never show these pictures</h3>${picRow('clouds', `<button class="icbtn" aria-label="Remove Storm Clouds">${ic('remove')}</button>`)}<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Add a picture</button></div>
${whenForm('x', { from: '1 Nov 2026', to: '30 Sep 2027', yearly: 1 })}
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">Save</button><button class="btn">Cancel</button></div></div>`;
const pinForm = `<div class="panel" style="margin-top:var(--tw-s-3)"><h3 class="first">Choose a picture</h3><label class="f" for="pq">Search by title, artist or tag</label><input type="text" id="pq" value="Winter">
<p class="muted" style="margin-top:var(--tw-s-1)">3 pictures found.</p><div role="radiogroup" aria-label="Choose a picture">${['snow', 'winter', 'mountain'].map((id, i) => picRow(id, `<label class="chk"><input type="radio" name="pp" aria-label="${P(id).title}"${i ? '' : ' checked'}></label>`)).join('')}</div>
<div class="two" style="gap:0 var(--tw-s-3)"><div><label class="f" for="pf">From</label><input type="text" id="pf" value="24 Dec 2026"></div><div><label class="f" for="pu">To</label><input type="text" id="pu" value=""></div></div><p class="muted">Leave To open for one day.</p>
<label class="f" for="ps">Slot</label><select id="ps">${opts(['All day', 'Early', 'Day', 'Evening', 'Night'], 'All day')}</select>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">Pin it</button><button class="btn">Cancel</button></div></div>`;
const PINS = [['Evening Snow at Kambara', '24 Dec 2026 · All day'], ['The Jungfrau', '2 Jan to 6 Jan 2027 · Evening']];
const OWNRULES = [['Advent', 'Until 26 Dec 2026', 'Pictures tagged Christmas', 1], ['Quiet winter', 'From 24 Dec 2026, in winter', 'Pictures tagged Snow or Forest', 1]];
const WEEKOWN = WEEK.map((r, i) => i < 3 ? [r[0], 'Advent (also matches: Quiet winter, its rule comes later)', '17'] : r[1] === NOPIC ? r : [r[0], 'Quiet winter', '44']);
const OWNNOTE = {
  shared: '<div class="note row" style="justify-content:space-between;margin-top:var(--tw-s-3)"><p><b>Hallway uses the shared rules</b>Its own rules would start as a copy and change only this display.</p><button class="btn">Make own rules for Hallway</button></div>',
  own: '<div class="note row" style="justify-content:space-between;margin-top:var(--tw-s-3)"><p><b>Hallway has its own rules</b>The shared rules do not count here. Pinned pictures still show.</p><button class="btn">Use the shared rules</button></div>',
  back: '<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>Use the shared rules for Hallway?</b></p><p class="muted">This deletes its 2 own rules and 1 own exception.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Use the shared rules</button><button class="btn sm">Keep its own rules</button></div></div>',
};
// #427: starter rules from the house's tags, listed first to confirm. Dated tags first, then the seasons: the first rule that matches wins.
const STARTER = `<div class="panel" style="margin-bottom:var(--tw-s-2)"><h3 class="first">Start with these rules</h3><p>Made from your tags. Untick a rule you do not want; you can change or delete each one later.</p>
<ul style="list-style:none;padding:0;margin-top:var(--tw-s-3)">${[['Christmas', '1 Dec to 26 Dec', 'Christmas', 14], ['Halloween', '24 Oct to 31 Oct', 'Halloween', 6], ['Spring', 'In spring', 'Spring', 31], ['Summer', 'In summer', 'Summer', 44], ['Autumn', 'In autumn', 'Autumn', 28], ['Winter', 'In winter', 'Winter', 52]].map(([n, w, t, c]) => `<li style="border-top:1px solid var(--tw-divider);padding:var(--tw-s-2) 0"><label class="chk"><input type="checkbox" checked> <b>${n}</b></label><p><b>When:</b> ${w}</p><p><b>Show:</b> Pictures tagged ${t} <span class="muted">· ${c} pictures</span></p></li>`).join('')}</ul>
<p class="muted">Left out: tags with fewer than 5 main pictures, and tags with no date or season.</p>
<div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">Add 6 rules</button><button class="btn">Cancel</button></div></div>`;
const selection = (v = 'list') => { const own = v === 'own' || v === 'back', read = v === 'shared', RULES = own ? OWNRULES : v === 'weather' ? [...SELRULES, ['Snow days', 'When it snows', 'Pictures tagged Snow', 1], ['Birthdays', 'On a birthday', 'Pictures tagged Birthday', 1]] : SELRULES; const starter = v === 'starter', empty = v === 'empty' || v === 'add' || starter, week = own ? WEEKOWN : read ? WEEKKIND : v === 'pins' ? WEEKPIN : empty ? WEEKNONE : WEEK, at = v === 'edit' ? 0 : v === 'notag' ? 3 : -1;
return `${menu('Selection')}<main class="ad-main"><div class="ad-h"><h1>Art selection</h1>${empty || read ? '' : '<button class="btn sm">Add a rule</button>'}</div>
<div class="row"><label for="sd" class="muted">Display</label><select id="sd" style="width:auto"><option>All displays (shared)</option><option${OWNNOTE[v] ? ' selected' : ''}>Hallway</option></select>${OWNNOTE[v] ? '' : '<span class="muted">For every display without its own rules. Choose a display to make own rules for it.</span>'}</div>${OWNNOTE[v] || ''}
<div class="two" style="margin-top:var(--tw-s-4)"><section><h2 class="first">Rules</h2>${starter ? STARTER : v === 'add' ? ruleForm(v).replace('class="panel"', 'class="panel" style="margin-bottom:var(--tw-s-2)"') : empty ? `<div class="panel empty" style="margin-bottom:var(--tw-s-2)"><h3 class="first">No rule yet</h3><p>Each slot shows pictures with the tag set in the Slot plan. Add a rule for certain dates, a day type, a slot or a season.</p><div class="row" style="margin-top:var(--tw-s-3)"><button class="btn pri">Add a rule</button><button class="btn">Suggest rules from your tags</button></div></div>` : ''}
<ol class="rules" style="list-style:none;padding:0">${(empty ? [] : RULES).map(([n, w, sh, on], i, all) => i === at ? `<li style="margin-bottom:var(--tw-s-2)">${ruleForm(v)}</li>` : `<li class="panel" style="margin-bottom:var(--tw-s-2)"><h3 class="first">${n}</h3><p><b>When:</b> ${w}</p><p><b>Show:</b> ${sh}</p>${read ? (on ? '' : '<p class="muted">This rule is off.</p>') : `<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm" aria-label="Move ${n} up"${i ? '' : ' disabled'}>Up</button><button class="btn sm" aria-label="Move ${n} down"${i < all.length - 1 ? '' : ' disabled'}>Down</button><button class="btn sm">${ic('edit')}Edit</button><button class="btn sm">Delete</button><label class="chk"><input type="checkbox"${on ? ' checked' : ''}> On</label></div>`}</li>`).join('')}
<li class="panel" style="margin-bottom:var(--tw-s-2)"><p><b>When:</b> Otherwise</p><p><b>Show:</b> Pictures with the tag set in the Slot plan</p></li></ol>
${empty ? '' : read ? '<p class="muted">The first rule that matches picks the pictures.</p>' : '<p class="muted">The first rule that matches picks the pictures. Up and Down change the order. A rule matches on dates, a day type, a slot or the season.</p>'}
<h2>Never show</h2><div class="tgs">${['Family friendly: No', 'Family friendly: Check first'].map(t => `<span class="tg tg-8">${t}</span>`).join('')}</div><p class="muted" style="margin-top:var(--tw-s-1)">These two always hold.</p>
${empty ? '' : [['Halloween', '1 Nov to 30 Sep'], ['Storm Clouds (picture)', 'Every day']].slice(v === 'exception' || own ? 1 : 0).map(([n, w]) => `<div class="panel" style="margin-top:var(--tw-s-2)"><p><b>Never:</b> ${n}</p><p><b>When:</b> ${w}</p>${read ? '' : `<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">${ic('edit')}Edit</button><button class="btn sm">Delete</button></div>`}</div>`).join('')}
${read ? '' : v === 'exception' ? exForm : '<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Add an exception</button></div>'}</section>
<section>
<h2 class="first">Next 7 days</h2>${week.some(r => r[1] === NOPIC) ? '<p class="muted">No Wandbild picture: the plan has none that day, for example because the TV shows its own Art Mode.</p>' : ''}<table class="t"><thead><tr><td><b>Day</b></td><td><b>Rule</b></td><td><b>Pictures</b></td></tr></thead><tbody>${week.map(r => `<tr><td style="white-space:nowrap">${r[0]}</td><td>${r[1]}</td><td>${r[2]}</td></tr>`).join('')}</tbody></table>
<h2>Pin a picture</h2><p class="muted">For a day, a date range or one slot, a picture you choose wins over every rule, on every display.</p>${v === 'pins' ? PINS.map(([t, d]) => `<div class="panel row" style="justify-content:space-between;margin-top:var(--tw-s-2)"><div><b>${t}</b><br><span class="muted">${d}</span></div><button class="btn sm" aria-label="Unpin ${t}">Unpin</button></div>`).join('') : ''}${v === 'pin' ? pinForm : `<div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Pin a picture</button>${v === 'pins' ? '' : '<span class="muted">No pins</span>'}</div>`}</section></div></main>`; };

const TOPICS = [['Seasons', ['Spring', 'Summer', 'Autumn', 'Winter']], ['Weather', ['Sun', 'Rain', 'Snow', 'Fog', 'Storm', 'Clouds']], ['Nature', ['Sea', 'Mountains', 'Waves', 'Forest', 'Flowers']], ['Doing', ['Skiing', 'Surfing', 'Hiking', 'Cycling']], ['Family', ['Birthday', 'Christmas', 'Easter', 'Halloween']], ['Places', ['City', 'Village', 'Bridge']], ['Style', ['Woodblock', 'Woodcut', 'Illustration', 'Photo', 'Abstract', 'Text', 'Map']]];
// Frame 99 with one rule: "used in 1 art selection rule", "1 rule or exception in Art selection uses it. Take the tag out of it first, or
// merge it into another tag: it then uses that tag."
const tags = (v = 'list') => `${menu('Tags')}<main class="ad-main"><div class="ad-h"><h1>Tags</h1><button class="btn sm">Add a topic</button></div>
<div class="two"><section><h2 class="first">Topics and their tags</h2>${TOPICS.map(([t, xs]) => `<div class="panel" style="margin-bottom:var(--tw-s-2)"><div class="row" style="justify-content:space-between"><h3 style="margin:0"><button class="btn sm" aria-label="Move ${t}">${ic('drag')}</button> ${t}</h3><div class="row"><span class="tg tg-${TOPIC[t]}" aria-label="Colour">Colour</span><button class="btn sm">${ic('edit')}Edit</button><button class="btn sm">Delete</button></div></div>
<div class="tgs" style="margin-top:var(--tw-s-2)">${xs.map(x => `<span class="tg tg-${TOPIC[t]}">${x}</span>`).join('')}<button class="btn sm" aria-label="Add a tag to ${t}">${ic('add')}</button></div></div>`).join('')}
<p class="muted">Each topic has its own colour, and its tags show in that colour everywhere: art review, art selection, the vault. A renamed tag stays on every picture that has it.</p></section>
<section><h2 class="first">Where tags are used</h2><p>Art import tags every new picture from this list and asks in the art review when it is unsure.</p><p>Art selection picks pictures by their main tags.</p>
${v === 'remove' ? `<div class="panel"><h3 class="first">Fog</h3><p class="muted">10 pictures</p><div class="note err" role="alert"><p><b>Remove Fog?</b></p><p class="muted">It comes off 10 pictures.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Remove the tag</button><button class="btn sm">Keep it</button></div></div></div>`
 : v === 'inuse' ? `<div class="panel"><h3 class="first">Winter</h3><p class="muted">214 pictures · used in 2 art selection rules</p><div class="note err" role="alert"><p><b>Winter cannot be removed yet</b></p><p class="muted">2 rules or exceptions in Art selection use it. Take it out of them first, or merge it into another tag: they then use that tag.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Merge into</button><button class="btn sm">Open Art selection</button><button class="btn sm">Keep it</button></div></div></div>`
 : `<div class="panel"><h3 class="first">Winter</h3><p class="muted">214 pictures · used in 2 art selection rules</p><div class="row"><button class="btn sm">Rename</button><button class="btn sm">Merge into</button><button class="btn sm">Remove</button></div></div>`}</section></div></main>`;

// #298: whose settings the page changes. The house's own are the first entry of the list; saving on a sharing display gives it its own.
const ARTNOTE = {
  house: '<p class="muted" style="margin-top:var(--tw-s-2)">Every display without its own settings uses these.</p>',
  shared: '<div class="note" style="margin-top:var(--tw-s-3)"><p><b>Living room uses the shared settings</b>Saving here gives it its own.</p></div>',
  own: '<div class="note row" style="justify-content:space-between;margin-top:var(--tw-s-3)"><p><b>Hallway has its own settings</b>Changes to the shared settings do not reach it.</p><button class="btn">Use the shared settings</button></div>',
  back: '<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>Use the shared settings for Hallway?</b></p><p class="muted">This deletes its own settings.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Use the shared settings</button><button class="btn sm">Keep its own settings</button></div></div>',
};
const artSettings = (v = 'own') => v === 'lost' ? `${menu('Art settings')}<main class="ad-main"><div class="ad-h"><h1>Art settings</h1></div><p class="error" role="alert">Cannot reach the server. Try again when connected.</p><button class="btn" style="margin-top:var(--tw-s-3)">Try again</button></main>` : `${menu('Art settings')}<main class="ad-main"><div class="ad-h"><h1>Art settings</h1></div>
<div class="row"><label for="ad" class="muted">Display</label><select id="ad" style="width:auto">${[['house', 'All displays (shared)'], ['own', 'Hallway · own'], ['shared', 'Living room · shared']].map(([k, t]) => `<option${k === (v === 'back' ? 'own' : v) ? ' selected' : ''}>${t}</option>`).join('')}</select><span class="muted">Each display can have its own wall and frame, or share one.</span></div>${ARTNOTE[v]}
<div class="two" style="margin-top:var(--tw-s-4)"><section><h2 class="first">Wall</h2>${rng('Wall', ['Colour', 'Wall texture'], 'Colour')}<div style="margin-top:var(--tw-s-2)">${rng('Wall colour', ['White', 'Warm grey', 'Slot colour'], 'White')}</div><p class="muted" style="margin-top:var(--tw-s-1)">Wall textures come with the texture pack.</p>
<h2>Frame</h2>${rng('Frame', ['Solid', 'Wood', 'Carved'], 'Solid')}<p class="muted" style="margin-top:var(--tw-s-1)">Wood and Carved come with the frame pack. A picture always hangs in a frame.</p>
<label class="f">Frame colour</label>${rng('Frame colour', ['From the picture (mat colour)', 'Pick a colour'], 'From the picture (mat colour)')}<label class="chk" style="margin-top:var(--tw-s-2)"><input type="checkbox" checked> Shadow box (the picture set back)</label>
<h2>Art 100 percent</h2><p class="muted">The screens that show only a picture.</p><div style="margin-top:var(--tw-s-2)">${rng('Art 100 percent', ['Keep the approved look', 'Hang framed on the white wall'], 'Keep the approved look')}</div>
<p class="muted" style="margin-top:var(--tw-s-1)">The approved look has a coloured mat and a dark Evening. The white wall is the one the school morning uses.</p>
<h2>Museum label</h2><p class="muted">Show a label under:</p>${['Artworks', 'Drawings', 'Photos', 'Posters'].map((k, i) => `<label class="chk"><input type="checkbox"${i < 2 ? ' checked' : ''}> ${k}</label>`).join('')}<p class="muted">Without a label, the picture hangs alone.</p></section>
<section><h2 class="first">Preview</h2><div class="panel"><div class="tv"><div class="scr mat" style="background:${P('snow').colour}">${fr('snow')}</div></div></div>${rng('Preview kind', ['Artwork', 'Drawing', 'Poster'], 'Artwork')}</section></div>
<div class="foot"><button class="btn pri">Save</button><button class="btn">Cancel</button>${v === 'house' ? `<span class="done" role="status">${ic('done')}Saved</span>` : ''}</div></main>`;
// ---------- Milestone 3 (#18, #61, #85, #127): Art import with its sources, the AI cost, Wikimedia Commons, museum search.
const impSrc = on => `<div class="range" role="tablist" aria-label="Source">${['Your files', 'Wikimedia Commons', 'Museums'].map(t => `<button role="tab" aria-selected="${t === on}" aria-pressed="${t === on}">${t}</button>`).join('')}</div>`;
const IMPSTEPS = [['Uploaded', '24'], ['Already in the vault, skipped', '3'], ['Mat colour (on the server)', '21 of 21'], ['Tags, title, artist, Family friendly (AI)', '14 of 21'], ['Need you in Art review', '5']];
const aiLine = '<p class="muted">Uses the AI for tagging in Settings: Anthropic, Claude Sonnet 5.5. About 0.007 EUR a picture. One 1024 px copy of each picture, EXIF removed, goes to that provider. Private cards are included. Monthly cap: 5 EUR.</p>';
// A paused import goes on only when the person presses Resume: each tagged picture can cost money. While the cause holds, the same note comes back as "Still paused".
const keyNote = h => `<div class="note err" role="alert" style="margin-top:var(--tw-s-2)"><p><b>${h}</b></p><p class="muted">Tagging is paused and 7 pictures wait. Replace the value in Settings, then resume here.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Replace the value</button><button class="btn sm">Resume</button></div></div>`;
const importFiles = (v = 'run') => `${menu('Import')}<main class="ad-main"><div class="ad-h"><h1>Art import</h1></div>${impSrc('Your files')}
<div class="two" style="margin-top:var(--tw-s-4)"><section><h2 class="first">Add pictures</h2><div class="panel"><p><b>Drop pictures or a zip here</b></p><p class="muted">JPEG, PNG or HEIC, or a zip of them. From the phone: the photo library or the camera.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Choose files</button><button class="btn sm">Take a photo</button></div></div>
<label class="f">Kind</label>${rng('Kind', ['The AI decides per picture', 'All posters', 'All artworks', 'All drawings', 'All photos'], 'The AI decides per picture')}
<p class="muted" style="margin-top:var(--tw-s-1)">A mixed batch is fine: the AI sets the kind of each picture, and you change it in Art review. For drawings, Art review asks who drew it.</p>
${v === 'ready' ? `<div class="note" style="margin-top:var(--tw-s-3)"><p><b>24 pictures chosen. Expected cost: about 0.17 EUR.</b></p><p class="muted">One 1024 px copy of each, EXIF removed, goes to Anthropic, private cards included. 1.84 of 5 EUR are used this month.</p><p class="muted">3 are already in the vault and are skipped, so 21 are tagged.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Start the import</button><button class="btn sm">Cancel</button></div></div>` : `<h2>Running now</h2><table class="t"><thead><tr><td><b>Step</b></td><td><b>Pictures</b></td></tr></thead><tbody>${(['price', 'notset'].includes(v) ? IMPSTEPS.map(([a, b], i) => [a, i === 3 ? '0 of 21' : i === 4 ? '0' : b]) : IMPSTEPS).map(r => `<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`).join('')}</tbody></table>${['price', 'cap', 'errors', 'still', 'noanswer', 'notset'].includes(v) ? '' : '<p class="muted" style="margin-top:var(--tw-s-1)">You can close the app. The import goes on and Art review shows what needs you.</p>'}`}
${v === 'cap' ? `<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>The monthly cap of 5 EUR is reached</b></p><p class="muted">Tagging is paused and 7 pictures wait. It goes on on 1 January, or raise the cap in Settings and resume here.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Raise the cap</button><button class="btn sm">Resume</button></div></div>` : ''}
${v === 'noanswer' ? `<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>Anthropic did not answer at 06:40</b></p><p class="muted">Tagging is paused and 7 pictures wait. Resume in a few minutes.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Resume</button></div></div>` : ''}${v === 'notset' ? `<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>AI for tagging is not set up</b></p><p class="muted">Tagging is paused and 21 pictures wait. Choose a provider in Settings, under AI for tagging, then resume here.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Set it up</button><button class="btn sm">Resume</button></div></div>` : ''}${v === 'resumed' ? `<p class="done" role="status" style="margin-top:var(--tw-s-3)"><span class="done">${ic('done')}</span><b>Resumed · 7 pictures to go</b></p>` : ''}${v === 'still' ? keyNote('Still paused: ANTHROPIC_API_KEY was refused at 07:42') : ''}${v === 'price' ? `<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>The prices of the AI model are missing</b></p><p class="muted">Tagging is paused and 21 pictures wait. Set the prices in Settings, under AI for tagging, then resume here.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Set the prices</button><button class="btn sm">Resume</button></div></div>` : ''}${v === 'errors' ? `<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>2 pictures could not be read</b></p><p class="muted">garden-party.heic and 1 more. The rest went on.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Show the files</button></div></div>
${keyNote('Not allowed: ANTHROPIC_API_KEY was refused at 06:40')}` : ''}</section>
<section><h2 class="first">How it works</h2><ol><li>Wandbild skips pictures the vault already has.</li><li>The server finds the mat colour for the frame. A picture always hangs whole.</li><li>The AI writes the tags from your tag list, the title, artist and year, a Family friendly tag, and a proposal for the framing.</li><li>Marked pictures and pictures it is unsure about go to Art review. The rest are ready to show.</li></ol>
<h2>AI model</h2>${v === 'notset' ? '<p class="muted">Not set up.</p>' : v === 'price' ? aiLine.replace(' About 0.007 EUR a picture.', '') : aiLine}<h2>Last imports</h2>${[['8 Dec · 51 posters', '41 ready · 10 reviewed'], ['2 Dec · 6 drawings', '6 ready']].map(([a, b]) => `<div class="panel row" style="justify-content:space-between;margin-bottom:var(--tw-s-2)"><div><b>${a}</b><br><span class="muted">${b}</span></div><button class="btn sm">Open</button></div>`).join('')}</section></div></main>`;

const COMMONS = [['winter', 'Public domain', 'Camille Pissarro', 'Boulevard Montmartre, 1897'], ['clouds', 'Public domain', 'John Henry Twachtman', 'Storm Clouds, 1880'], ['flowers', 'CC0', 'Ambrosius Bosschaert', 'Flowers in a Glass, 1606'], ['rain', 'Public domain', 'Utagawa Hiroshige', 'Sudden Shower, 1857']];
const hit = (id, lic, who, ttl, extra, vaulted) => `<article class="card"><div class="mount"><img src="${R}${P(id).f}" alt="${ttl}"></div><h3>${ttl}</h3><p class="muted">${who}</p><p>${extra}</p><div class="row">${vaulted ? '<span class="muted">Already in the vault</span>' : '<label class="chk"><input type="checkbox" checked> Import</label>'}</div></article>`;
// v: 'down' Commons does not answer, 'none' nothing found, 'run' after the import button: its first step names the source, nothing was uploaded.
const importCommons = v => `${menu('Import')}<main class="ad-main"><div class="ad-h"><h1>Art import</h1></div>${impSrc('Wikimedia Commons')}
<div class="two" style="margin-top:var(--tw-s-4)"><section><h2 class="first">Find pictures</h2><label class="f" for="cq">A file title or a category</label><input type="text" id="cq" value="${v === 'none' ? 'Category:Paintings of wintr' : 'Category:Paintings of winter'}"><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Search</button></div>
<p class="muted" style="margin-top:var(--tw-s-1)">Only public-domain pictures and licences that allow showing them are offered. Each card keeps its licence, author and source link.</p></section>
<section><h2 class="first">Credit</h2><p>The picture page shows the credit. A template with room shows it on the screen.</p></section></div>
${v === 'down' ? '<div class="note err" role="status" style="margin-top:var(--tw-s-3)"><p><b>Wikimedia Commons does not answer.</b></p><p class="muted">Try again later.</p></div>' : v === 'none' ? '<h2>No pictures found</h2><p class="muted">Check the spelling, or search for a category, for example Category:Paintings of winter.</p>' : commonsHits(v)}</main>`;
const commonsHits = v => `<h2>4 pictures found</h2><div class="cards">${COMMONS.map(([id, lic, who, ttl], i) => hit(id, lic, who, ttl, `<b>${lic}</b> · ${who} · Wikimedia Commons`, i === 1)).join('').replace(/ checked/g, v === 'run' ? '' : ' checked')}</div>
${v === 'run' ? `<h2>Running now</h2><table class="t"><thead><tr><td><b>Step</b></td><td><b>Pictures</b></td></tr></thead><tbody>${[['From Wikimedia Commons', '3'], [IMPSTEPS[1][0], '0'], [IMPSTEPS[2][0], '2 of 2'], [IMPSTEPS[3][0], '1 of 2'], [IMPSTEPS[4][0], '1']].map(r => `<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`).join('')}</tbody></table><p class="muted" style="margin-top:var(--tw-s-1)">You can close the app. The import goes on and Art review shows what needs you.</p>
<div class="note err" role="alert" style="margin-top:var(--tw-s-3)"><p><b>1 picture could not be imported</b></p><p class="muted">Sudden Shower, 1857. The rest went on.</p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Show the pictures</button></div></div>` : `<div class="note" style="margin-top:var(--tw-s-3)"><p><b>3 selected. Expected cost: about 0.02 EUR.</b></p><div class="row" style="margin-top:var(--tw-s-2)"><button class="btn sm">Import the 3 pictures</button></div></div>`}`;
const MUSEUMS = [['The Met', 'winter'], ['Art Institute of Chicago', 'clouds'], ['Cleveland Museum of Art', 'twilight'], ['The Met', 'flowers']];
const museum = v => `${menu('Import')}<main class="ad-main"><div class="ad-h"><h1>Art import</h1></div>${impSrc('Museums')}
<div class="row" style="margin-top:var(--tw-s-4)"><label for="mq" class="muted">Search</label><input type="text" id="mq" value="winter landscape" style="width:18em"><label for="ms" class="muted">Museum</label><select id="ms" style="width:auto"><option>All three</option><option>The Met</option><option>Art Institute of Chicago</option><option>Cleveland Museum of Art</option></select><button class="btn sm">Search</button></div>
<p class="muted" style="margin-top:var(--tw-s-1)">By word, artist or period. Only public-domain items (CC0) are offered. Nothing is downloaded until you add a picture.</p>
${v === 'down' ? '<div class="note err" role="status" style="margin-top:var(--tw-s-3)"><p><b>Cleveland Museum of Art does not answer.</b></p><p class="muted">The other two did. Try Cleveland again later.</p></div>' : ''}
<h2>${v === 'down' ? '8 pictures from 2 museums' : '12 pictures from 3 museums'}</h2><div class="cards">${MUSEUMS.map(([m, id], i) => hit(id, 'CC0', P(id).artist, P(id).title, `${P(id).year.split(',')[0]} · ${m}`, i === 2).replace('<label class="chk"><input type="checkbox" checked> Import</label>', '<button class="btn sm">Add to the vault</button>')).join('')}</div></main>`;
// Anthropic reports no cost, so Wandbild counts it from two prices (EUR per million tokens). Without both, tagging does not start.
const KEYLINE = '<p class="muted" style="margin-top:var(--tw-s-2)">Key: ANTHROPIC_API_KEY from Secrets.</p>';
const prices = on => `<div class="two" style="row-gap:0"><div><label class="f" for="pi">Input price</label><input type="text" id="pi" value="${on ? '2' : ''}" inputmode="decimal" aria-describedby="pn"></div><div><label class="f" for="po">Output price</label><input type="text" id="po" value="${on ? '10' : ''}" inputmode="decimal" aria-describedby="pn"></div></div>
<p class="muted" id="pn">EUR per million tokens. Anthropic lists them in US dollars, so convert them first.</p>`;
const settingsCost = on => () => settings(0, 0)().replace(KEYLINE, KEYLINE + (on ? '' : '<div class="note err" role="status" style="margin-top:var(--tw-s-3)"><p><b>The prices of this model are missing</b></p><p class="muted">Art import does not tag pictures until both are set. Without them, Wandbild cannot keep the monthly cap.</p></div>') + prices(on)
  + (on ? '<p style="margin-top:var(--tw-s-2)"><b>About 0.007 EUR a picture</b> with this model.</p><p><b>Spent in December: 1.84 EUR of 5 EUR</b> <span class="muted">on 263 pictures</span></p>' : ''));
// ---------- Milestone 3 (#60 s3): per display, how often the picture changes and which art it may show
const CHK = (t, on) => `<label class="chk"><input type="checkbox"${on ? ' checked' : ''}> ${t}</label>`;
// The kinds belong to the display and hold over its rules, shared or own; the rules themselves live on Art selection (frames 100 to 102).
const dispPictures = (own) => `<h2>Pictures</h2><div class="two"><div><label class="f">Change the picture</label><div class="range wrap" role="group" aria-label="Refresh">${['House default', 'Every hour', 'Every 3 hours', 'Every 6 hours', 'Once a day'].map(x => `<button aria-pressed="${x === (own ? 'Every hour' : 'House default')}">${x}</button>`).join('')}</div>
<p class="muted" style="margin-top:var(--tw-s-1)">${own ? 'Hallway changes the picture every hour, inside a slot. The house default is once a day.' : 'This display follows the house default, set in Settings.'}${own ? ' A Frame TV gets a new upload with each change.' : ' A web screen just shows the new picture.'}</p></div>
<div><label class="f" id="lk">Art this display may show</label>
<div role="group" aria-labelledby="lk">${(own ? [['Artworks', 1], ['Drawings', 1], ['Photos', 0], ['Posters', 0]] : [['Artworks', 0], ['Drawings', 0], ['Photos', 1], ['Posters', 0]]).map(([k, on]) => CHK(k, on)).join('')}</div>
<p class="muted">A kind without a tick never shows here, whatever the rules say. Pinned pictures still show.</p>
<p style="margin-top:var(--tw-s-3)"><b>${own ? 'Hallway uses the shared rules' : 'Kitchen tablet has its own rules'}</b></p>${own ? '<div class="note" style="margin:var(--tw-s-2) 0"><p>No picture fits on 2 of the next 7 days. Art selection shows why.</p></div>' : ''}
<div class="row" style="margin-top:var(--tw-s-1)"><button class="btn sm">Open Art selection</button><button class="btn sm">Art settings for this display</button></div></div></div><div class="foot">`;
const displayPictures = () => displays().replace('<div class="foot">', dispPictures(1));
const webPictures = () => webScreen().replace('<div class="foot">', dispPictures(0));
// ---------- The header on the phone (#323): the account panel in the installed app, and a server that answers with an error (no line while all is well)
const swapMenu = (page, cur, opts) => page.replace(menu(cur), menu(cur, 0, opts));
const phoneAccount = () => swapMenu(slotPlan(), 'Slot plan', { open: 1, safe: 47 });
const serverError = () => slotPlan().replace('<main class="ad-main">', '<main class="ad-main"><div class="note err" role="status" style="margin-bottom:var(--tw-s-4)"><p><b>Wandbild answers with an error.</b></p><p class="muted">What you see here may be old.</p><button class="btn sm" style="margin-top:var(--tw-s-2)">Try again</button></div>');
const SCREENS = [['111-admin-import-commons-down', 'Import', () => importCommons('down')], ['112-admin-import-commons-none', 'Import', () => importCommons('none')], ['113-admin-import-commons-running', 'Import', () => importCommons('run')], ['110-admin-picture-credit', 'Picture', () => picture('credit')], ['106-admin-art-settings-shared', 'Art settings', () => artSettings('house')], ['107-admin-art-settings-display-shared', 'Art settings', () => artSettings('shared')], ['108-admin-art-settings-back', 'Art settings', () => artSettings('back')], ['109-admin-art-settings-lost', 'Art settings', () => artSettings('lost')], ['105-admin-vault-tag-filter', 'Vault', () => vault('snow')], ['103-admin-slot-plan-draft', 'Slot plan', () => slotPlan('draft')], ['104-admin-slot-plan-loading', 'Slot plan', () => slotPlan('states')], ['123-admin-selection-weather', 'Selection', () => selection('weather')], ['100-admin-selection-shared', 'Selection', () => selection('shared')], ['101-admin-selection-own', 'Selection', () => selection('own')], ['102-admin-selection-back', 'Selection', () => selection('back')], ['114-admin-selection-starter', 'Selection', () => selection('starter')], ['93-admin-selection-empty', 'Selection', () => selection('empty')], ['94-admin-selection-add', 'Selection', () => selection('add')], ['95-admin-selection-no-tag', 'Selection', () => selection('notag')], ['96-admin-selection-exception', 'Selection', () => selection('exception')], ['97-admin-selection-pin', 'Selection', () => selection('pin')], ['98-admin-selection-pinned', 'Selection', () => selection('pins')], ['99-admin-tags-in-use', 'Tags', () => tags('inuse')], ['85-admin-picture-tag-move', 'Picture', () => picture('tagmove')], ['86-admin-picture-tag-add', 'Picture', () => picture('tagadd')], ['83-admin-display-hold-card', 'Displays', displayShow('holdcard')], ['84-admin-preview-hold-card', 'Preview', () => preview('holdcard')], ['81-admin-picture-shown', 'Picture', () => picture('shown')], ['82-admin-picture-show-error', 'Picture', () => picture('showerror')], ['80-admin-picture-remove', 'Picture', () => picture('remove')], ['77-admin-people-saved', 'People', peopleSaved], ['78-admin-phone-account', 'Slot plan', phoneAccount, 'phone'], ['79-admin-server-error', 'Slot plan', serverError], ['76-admin-slot-plan-no-plan-alone', 'Slot plan', () => noPlan(0, 1)], ['75-admin-preview-hold-screen', 'Preview', () => preview('holdscreen')], ['73-admin-displays-pictures', 'Displays', displayPictures], ['74-admin-displays-web-pictures', 'Displays', webPictures], ['65-admin-import', 'Import', () => importFiles('run')], ['66-admin-import-ready', 'Import', () => importFiles('ready')], ['67-admin-import-errors', 'Import', () => importFiles('errors')], ['68-admin-import-commons', 'Import', importCommons], ['69-admin-import-museums', 'Import', () => museum('ok')], ['72-admin-import-cap', 'Import', () => importFiles('cap')], ['70-admin-import-museum-down', 'Import', () => museum('down')], ['71-admin-settings-ai-cost', 'Settings', settingsCost(1)], ['87-admin-settings-ai-no-price', 'Settings', settingsCost(0)], ['88-admin-import-no-price', 'Import', () => importFiles('price')], ['89-admin-import-resumed', 'Import', () => importFiles('resumed')], ['90-admin-import-still-paused', 'Import', () => importFiles('still')], ['91-admin-import-no-answer', 'Import', () => importFiles('noanswer')], ['92-admin-import-ai-not-set', 'Import', () => importFiles('notset')], ['58-admin-art-review', 'Review', () => review('needs')], ['59-admin-art-review-empty', 'Review', () => review('empty')], ['60-admin-art-selection', 'Selection', () => selection('list')], ['61-admin-art-selection-edit', 'Selection', () => selection('edit')], ['62-admin-tags', 'Tags', () => tags('list')], ['63-admin-tags-remove', 'Tags', () => tags('remove')], ['64-admin-art-settings', 'Art settings', () => artSettings('own')], ['51-admin-settings-quiet-hours', 'Settings', settingsQuiet(0)], ['52-admin-settings-quiet-hours-error', 'Settings', settingsQuiet(1)], ['53-admin-display-quiet-hours', 'Displays', displayQuiet], ['54-admin-display-show-now', 'Displays', displayShow('plan')], ['55-admin-display-show-now-picture', 'Displays', displayShow('picture')], ['56-admin-display-show-now-error', 'Displays', displayShow('error')], ['57-admin-display-hold', 'Displays', displayShow('hold')], ['49-admin-slot-plan-no-plan', 'Slot plan', () => noPlan(0)], ['50-admin-slot-plan-no-plan-family', 'Slot plan', () => noPlan(1)], ['45-admin-preview', 'Preview', preview], ['46-admin-preview-hold', 'Preview', () => preview('hold')], ['47-admin-preview-no-picture', 'Preview', () => preview('none')], ['48-admin-preview-loading', 'Preview', () => preview('loading')], ['13-admin-slot-plan', 'Slot plan', slotPlan], ['35-admin-slot-plan-shared', 'Slot plan', () => slotPlan('shared')], ['36-admin-slot-plan-day-off', 'Slot plan', () => slotPlan('dayoff')], ['37-admin-slot-plan-no-picture', 'Slot plan', () => slotPlan('nomatch')], ['38-admin-day-types', 'Day types', dayTypes], ['39-admin-day-types-rule', 'Day types', () => dayTypes('rule')], ['40-admin-day-types-error', 'Day types', () => dayTypes('error')], ['41-admin-day-types-empty', 'Day types', () => dayTypes('empty')], ['44-admin-day-types-test', 'Day types', () => dayTypes('test')], ['115-admin-vault-preview', 'Vault', () => vault('preview')], ['116-admin-vault-shown', 'Vault', () => vault('shown')], ['14-admin-vault', 'Vault', () => vault()], ['121-admin-picture-pin', 'Picture', () => picture('pin')], ['122-admin-picture-pinned', 'Picture', () => picture('pinned')], ['15-admin-picture', 'Picture', () => picture()], ['16-admin-displays', 'Displays', displays], ['17-admin-templates', 'Templates', templates], ['42-admin-templates-remove', 'Templates', () => templates('remove')], ['117-admin-plugin-designs', 'Plug-ins', pluginDesigns], ['118-admin-plugins-no-secret', 'Plug-ins', () => plugins(1)], ['120-admin-settings-add-secret-error', 'Settings', settingsAddBad], ['119-admin-settings-add-secret', 'Settings', settingsAdd], ['18-admin-plugins', 'Plug-ins', () => plugins()],
  ['19-admin-sign-in', 'Sign in', signIn], ['20-admin-not-signed-in', 'Not signed in', notSignedIn], ['21-admin-offline', 'Wandbild can\'t be reached', offline], ['22-admin-start', 'Getting started', start(0)], ['33-admin-start-family', 'Getting started', start(1)],
  ['23-admin-displays-pairing', 'Displays', pairing], ['24-admin-displays-web', 'Displays', webScreen], ['25-admin-displays-family', 'Displays', displaysFamily], ['26-admin-displays-empty', 'Displays', displaysEmpty],
  ['27-admin-people', 'People', people], ['28-admin-people-family', 'People', peopleFamily], ['29-admin-people-empty', 'People', peopleEmpty],
  ['30-admin-settings', 'Settings', settings(0)], ['31-admin-settings-error', 'Settings', settings(1)], ['34-admin-settings-family', 'Settings', settings(0, 1)], ['32-admin-api-access', 'API access', api]];
// For components/build.cjs: the menu, a tag pill row and the icon sheet, with the same markup as the screens.
module.exports = { ICON, ic, menu, pill, oth, TOPIC };

if (require.main === module) (async () => {
  if (!process.argv[2]) { console.error('usage: node design/sources/admin/build.cjs <path to the playwright module>'); process.exit(2); }
  const { chromium } = require(path.resolve(process.argv[2]));
  const b = await chromium.launch(); const log = [];
  try {
  for (const [dir, title, page, only] of SCREENS) for (const theme of ['light', 'dark']) for (const [w, h, keep] of [[390, 844, 1], [1440, 900, 1], [375, 667, 0], [320, 568, 0]]) {
    if (only === 'phone' && w > 390) continue;
    const name = `${dir}/${theme}${w === 390 ? '' : '-' + w}`, f = keep ? path.join(OUT, name + '.html') : path.join(os.tmpdir(), `wandbild-${dir}-${theme}-${w}.html`);
    fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, doc(title, w, page()).replace(/\.\.\/\.\.\//g, keep ? '../../' : path.resolve(__dirname, '../..') + '/'));
    const p = await b.newPage({ viewport: { width: w, height: h }, colorScheme: theme, deviceScaleFactor: 2 });
    p.on('requestfailed', r => { log.push('missing ' + r.url()); process.exitCode = 1; });
    await p.goto(require('url').pathToFileURL(f).href); await p.evaluate(() => Promise.all([400, 600, 800].map(x => document.fonts.load(`${x} 16px 'Hanken Grotesk'`))));
    const bad = await p.evaluate(() => { const o = []; if (document.documentElement.scrollWidth > innerWidth) o.push('sideways');
      for (const e of document.querySelectorAll('button,select,input[type=text],input[type=range],input[type=color]')) { const q = e.getBoundingClientRect(); if (q.width && q.height < 43.5) o.push('target ' + (e.textContent || e.value || e.tagName).trim().slice(0, 20)); }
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
