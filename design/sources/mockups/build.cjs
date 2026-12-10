// The admin app's wireframes (#108, design builder step 2): black and white on the neutral base (tokens/tokens.css only), no look.
// Writes design/mockups/wfNN-<function>.html and a 390 and a 1280 shot of each, and checks width and 44 px targets. Content is invented.
// Usage: node design/sources/mockups/build.cjs <path to the playwright module>
if (!process.argv[2]) { console.error('Usage: node design/sources/mockups/build.cjs <path to the playwright module>'); process.exit(2); }
const fs = require('fs'), path = require('path'), { pathToFileURL } = require('url'), { chromium } = require(path.resolve(process.argv[2]));
const OUT = path.resolve(__dirname, '../../mockups');
const css = `
body{margin:0;background:var(--tw-bg);color:var(--tw-text);font-family:var(--tw-font);font-size:16px;line-height:1.4}
.wf{box-sizing:border-box;padding:16px;min-height:100vh}
.wf *{box-sizing:border-box}
.wf-top{display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:2px solid #000;padding-bottom:8px;margin-bottom:16px}
.wf-top h1{margin:0;font-size:22px}
.wf-nav{display:flex;flex-direction:column;gap:8px;margin:0 0 16px}
.wf-nav .wf-sub{border-bottom:1px solid #000;padding-bottom:8px}
.wf-nav .wf-sub button{min-height:44px;border-width:1px}
.wf-nav button[aria-current]{background:#000;color:#fff}
.wf button{min-height:44px;min-width:44px;padding:0 14px;border:2px solid #000;background:#fff;color:#000;font:inherit;border-radius:0}
.wf button.pri{background:#000;color:#fff}
.wf h2{font-size:18px;margin:20px 0 8px}
.wf h3{font-size:16px;margin:0 0 6px}
.wf p{margin:0 0 8px}
.wf .hint{color:#555;font-size:14px}
.wf .box{border:2px solid #000;padding:12px}
.wf .thin{border:1px solid #000;padding:10px}
.wf .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.wf .sp{justify-content:space-between}
.wf .tag{display:inline-block;border:1px solid #000;padding:2px 8px;margin:2px 4px 2px 0;font-size:14px}
.wf .tag.on{background:#000;color:#fff}
.wf .pic{background:repeating-linear-gradient(45deg,#fff 0 8px,#ddd 8px 9px);border:1px solid #000;display:flex;align-items:center;justify-content:center;font-size:14px;color:#555}
.wf label{display:block;font-weight:700;margin:12px 0 4px}
.wf input,.wf select{width:100%;min-height:44px;border:2px solid #000;padding:0 10px;font:inherit;background:#fff;border-radius:0}
.wf table{border-collapse:collapse;width:100%}
.wf th,.wf td{border:1px solid #000;padding:8px;vertical-align:top;text-align:left}
.wf th{background:#eee}
.wf .stack>*+*{margin-top:12px}
.wf .grid{display:grid;gap:16px}
.wf .check{display:flex;align-items:center;gap:10px;min-height:44px;font-weight:400;margin:0}
.wf .check input{width:24px;min-height:24px}
.wf input[type=checkbox]{accent-color:#000}
.wf button[aria-pressed=true]{background:#000;color:#fff}
@media(min-width:900px){.wf .tagrow{padding-left:52px}.wf .grid.two.vault{grid-template-columns:minmax(0,1fr) minmax(0,2fr)}.wf{padding:24px 32px}.wf .two{grid-template-columns:3fr 2fr}.wf .three{grid-template-columns:repeat(3,1fr)}.wf .m-only{display:none}}
@media(max-width:899px){.wf .d-only{display:none}}
`;
const NAV = ['Slot plan', 'Day types', 'Relevance', 'Templates', 'Art settings', 'Art selection', 'Tags', 'Plug-ins', 'Art review', 'Preview'];
const GROUPS = [['Plan', [['Slot plan', 'Slot plan'], ['Day types', 'Day types'], ['Preview', 'Preview']]], ['Art', [['Art import', 'Import'], ['Art review', 'Review'], ['Vault', 'Vault'], ['Art selection', 'Selection'], ['Tags', 'Tags']]], ['Look', [['Templates', 'Templates'], ['Art settings', 'Art settings']]], ['Data', [['Plug-ins', 'Plug-ins'], ['Relevance', 'Relevance']]], ['Setup', [['Getting started', 'Start'], ['Displays', 'Displays'], ['People', 'People'], ['Settings', 'Settings']]]];
const nav = cur => { if (cur === 'Empty and error states') cur = 'Getting started'; const g = GROUPS.find(([, xs]) => xs.some(([t]) => t === cur)) || GROUPS[0];
  return `<nav class="wf-nav" aria-label="Admin"><div class="row sp" style="gap:4px"><div class="row" style="gap:4px">${GROUPS.map(([n, xs]) => `<button data-go="${xs[0][0]}"${n === g[0] ? ' aria-current="true"' : ''}>${n}</button>`).join('')}</div><button data-go="Sign in" aria-label="Signed in as [Alex], Admin. Sign out">[Alex] · Sign out</button></div>
<div class="row wf-sub" style="gap:4px">${g[1].map(([t, l]) => `<button data-go="${t}"${t === cur ? ' aria-current="page"' : ''}>${l}</button>`).join('')}</div></nav>`; };
const KC = { Poster: '#dbe8f5', Artwork: '#f5e6cc', Drawing: '#e3f2d9', Photo: '#ece3f5' };
const kc = k => KC[k.split(' ')[0]] || '#fff';
const top = (t, btn) => `<div class="wf-top"><h1>${t}</h1>${btn || ''}</div>`;
const SLOTS = [['Early', '06:00'], ['Day', '08:00'], ['Afternoon', '13:00'], ['Evening', '18:00'], ['Night', '22:00']];
const TYPES = ['School day', 'Free day', 'School holidays', 'Public holiday'];
const A = ['Art only', [], 1], OFF = ['TV off', [], 0];
const CELL = {
  'School day': { Early: ['Info', ['[Today]', '[Weather]', '[Timetables]'], 2], Day: ['Art only', [], 0], Afternoon: A, Evening: ['Info', ['[Tomorrow]', '[Timetables tomorrow]', '[Bin]'], 2], Night: OFF },
  'Free day': { Early: A, Day: A, Afternoon: ['Info', ['[Weather]', '[Appointments]'], 2], Evening: ['Info', ['[Tomorrow]', '[Bin]'], 2], Night: OFF },
  'School holidays': { Early: A, Day: A, Afternoon: ['Info', ['[Weather]', '[Countdown]'], 1], Evening: ['Info', ['[Tomorrow]'], 2], Night: OFF },
  'Public holiday': { Early: A, Day: A, Afternoon: A, Evening: ['Info', ['[Tomorrow]'], 1], Night: OFF } };
const TPL = { Early: '[Art and the day]', Evening: '[Half and half]' };
const thumb = (c, s) => { const box = 'display:block;width:96px;aspect-ratio:16/9;border:1px solid #000;'; if (c[0] === 'TV off') return `<span style="${box}background:#000;color:#fff;font-size:11px;text-align:center;line-height:52px" role="img" aria-label="TV off">Off</span>`;
  const art = '<span class="pic" style="display:block;height:100%;font-size:0"></span>'; if (c[0] !== 'Info') return `<span style="${box}" role="img" aria-label="Art only">${art}</span>`;
  const half = TPL[s] === '[Half and half]'; return `<span style="${box}display:flex;gap:2px;padding:2px" role="img" aria-label="${TPL[s] || '[Art and the day]'}"><span class="pic" style="display:block;flex:${half ? 1 : 2};font-size:0"></span>${half ? '<span style="flex:1;display:flex;gap:2px"><span style="flex:1;border:1px solid #000"></span><span style="flex:1;border:1px solid #000"></span></span>' : '<span style="flex:1;display:flex;flex-direction:column;gap:2px"><span style="flex:1;border:1px dashed #000"></span><span style="flex:2;border:1px solid #000"></span></span>'}</span>`; };
const cell = (c, s) => `${thumb(c, s)}<strong style="display:block;margin-top:4px;font-size:13px">${c[0] === 'Info' ? (TPL[s] || '[Art and the day]') : c[0]}</strong>${c[1].length ? '<br>' + c[1].map(x => `<span class="tag">${x}</span>`).join('') : ''}<br><span class="hint">${c[0] === 'TV off' ? 'Nothing relevant enters' : c[2] ? `Relevant: up to ${c[2]}` : 'Relevant: none'}</span>`;
const DAYS = [['Mon 7.', 'School day'], ['Tue 8.', 'Public holiday'], ['Wed 9.', 'School day'], ['Thu 10.', 'School day'], ['Fri 11.', 'School day'], ['Sat 12.', 'Free day'], ['Sun 13.', 'Free day']];
const week = `<div class="row">${DAYS.map(([d, t]) => `<div class="thin" style="flex:1 1 72px;text-align:center"><strong>${d}</strong><br><span class="hint">${t}</span></div>`).join('')}</div><p class="hint">The day types come from the calendar plug-in (Day types).</p><label>Day types in this plan</label><div class="row" data-multi>${['School day', 'Free day', 'School holidays', 'Public holiday', 'Day off'].map((x, k) => `<button aria-pressed="${k < 4}">${x}</button>`).join('')}</div><p class="hint">You can choose only the day types the calendar gives (Day types). Each chosen type gets its own column; a type without one uses [Free day].</p>`;
const timeline = `<div class="row" style="flex-wrap:nowrap;gap:0;height:44px;border:2px solid #000;margin-top:12px">${[['Night', 6], ['Early', 2], ['Day', 5], ['Afternoon', 5], ['Evening', 4], ['Night', 2]].map(([n, h]) => `<div style="flex:${h};height:100%;border-right:1px solid #000;font-size:13px;padding:2px 4px;overflow:hidden">${n}</div>`).join('')}</div>
<div class="row sp hint"><span>0:00</span><span>6:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>`;
const editor = `<div class="box stack"><h3>Edit: School day, Early</h3>
<div class="row" style="aspect-ratio:16/9;width:100%;flex-wrap:nowrap;gap:4px;border:1px solid #000;padding:4px"><div class="pic" style="flex:2;height:100%">[Picture: Christmas, Winter]</div><div style="flex:1;height:100%;display:flex;flex-direction:column;gap:4px;font-size:12px"><div class="thin" style="flex:1;border-style:dashed;border-width:2px;padding:4px">[Weather card]</div><div class="thin" style="flex:2;padding:4px">[Today]<br>[Timetables]</div></div></div>
<div class="row" style="flex-wrap:nowrap;align-items:flex-end"><div style="flex:1;min-width:0"><label for="tplsel">Template</label><select id="tplsel"><option>[Art and the day] · Art 2/3, Data 1/3, custom area</option><option>[Half and half] · Art 1/2, Data 1/2, 2 columns</option><option>Art only</option></select></div><button data-go="Templates" style="flex:none">Edit templates</button></div>
<div class="row sp"><span class="hint">Preview: [Hallway], tomorrow 06:00. Changes show here before you save.</span><button>Open in Preview</button></div>
<div class="row"><button class="pri">Info</button><button>Art only</button><button>TV off</button></div>
<label>Information in this slot, and where it goes</label>
${[['[Weather]', 'Custom: [Weather card]', 1], ['[Today]', 'Data 1', 1], ['[Timetables]', 'Data 1', 1], ['[Appointments]', 'Data 1', 0], ['[Bin]', 'Data 1', 0], ['[Birthdays]', 'Data 1', 0], ['[Football club]', 'Data 1', 0]].map(([x, a, on]) => `<div class="row" style="flex-wrap:nowrap"><label class="check" style="flex:1;margin:0"><input type="checkbox"${on ? ' checked' : ''}> ${x}</label><select style="width:auto;flex:none" aria-label="Area for ${x}"><option>${a}</option><option>Data 1</option><option disabled>Data 2 (template has 1 column)</option></select></div>`).join('')}
<p class="hint">The template sets where art and data sit; this slot fills its areas. Items in the same area show top to bottom in this order.</p>
<label>Relevant items: how many may enter</label><div class="row"><button>None</button><button>1</button><button class="pri">2</button><button>3</button></div>
<label>Which may enter</label><div class="row">${['[Football club]', 'Bin', 'School', 'Calendar'].map((x, i) => `<button aria-pressed="${i !== 1}">${x}</button>`).join('')}</div>
<p class="hint">Only here. Data › Relevance sets when an item counts as relevant and which wins.</p>
<div class="row"><button class="pri">Save</button><button>Cancel</button></div></div>`;
const pick = (opts, hint, id) => `<div class="row" style="margin-bottom:12px"><label for="${id}" style="margin:0">Display</label><select id="${id}" style="width:auto;min-width:220px">${opts.map(o => `<option>${o}</option>`).join('')}</select><span class="hint">${hint}</span></div>`;
const drag = `<button aria-label="Drag to reorder" style="flex:none;align-self:center;padding:0 10px">⋮⋮</button>`;
const canvas = (art, cols, side, custom) => { const a = `<div class="pic" style="flex:${art};height:100%">Art ${art === 1 ? '' : ''}</div>`, i = art === 1 ? '' : `<div class="row" style="flex:${1 - art};height:100%;flex-wrap:nowrap;gap:4px">${custom ? `<div style="flex:1;height:100%;display:flex;flex-direction:column;gap:4px"><div class="thin" style="flex:1;font-size:13px;border-style:dashed;border-width:2px">[Custom: ${custom}]</div><div class="thin" style="flex:2;font-size:13px">[Data 1]</div></div>` : Array.from({ length: cols }, (_, k) => `<div class="thin" style="flex:1;height:100%;font-size:13px">[Data ${k + 1}]</div>`).join('')}</div>`;
  return `<div class="row" style="aspect-ratio:16/9;width:100%;flex-wrap:nowrap;gap:6px;border:2px solid #000;padding:6px">${side === 'right' ? i + a : a + i}</div>`; };
const F = {
  'wf01-slot-plan': ['Slot plan', `${top('Slot plan')}<div class="box row sp" style="margin-bottom:12px"><span><strong>Set-up: 3 of 7 steps done.</strong> <span class="hint">Next: pair a display.</span></span><button class="pri" data-go="Getting started">Continue set-up</button></div><div class="row" style="margin-bottom:12px"><label for="disp" style="margin:0">Display</label><select id="disp" style="width:auto;min-width:220px"><option>[Hallway] · The Frame</option><option>[Living room] · The Frame</option></select><span class="hint">Each display has its own plan</span></div><div class="stack">${week}
${timeline}
<div class="d-only grid two"><div class="stack"><table><tr><th>Slot and start</th>${TYPES.map((t, i) => `<th>${t}${i ? `<br><label class="check" style="margin:4px 0 0;font-weight:400;font-size:13px"><input type="checkbox"${t === 'School holidays' ? ' checked' : ''}> Own times</label>` : '<br><span class="hint" style="font-weight:400">times on the left</span>'}</th>`).join('')}</tr>${SLOTS.map(([s, t]) => `<tr><th style="min-width:128px"><input value="${s}" aria-label="Slot name" style="margin-bottom:4px"><div class="row" style="flex-wrap:nowrap;gap:4px"><input value="${t}" aria-label="Start of ${s}" style="width:78px"><button aria-label="Remove ${s}" style="padding:0;flex:none">✕</button></div></th>${TYPES.map(d => `<td>${cell(CELL[d][s], s)}${d === 'School holidays' && s === 'Early' ? '<p class="hint">from [07:30]</p>' : ''}<br><button>Edit</button></td>`).join('')}</tr>`).join('')}</table>
<div class="row"><button>Add a slot</button><span class="hint">Each slot runs until the next one starts. A day type with Own times sets only the starts that differ; the rest follow the left column.</span></div></div>${editor}</div>
<div class="m-only stack"><div class="row">${TYPES.map((t, i) => `<button aria-pressed="${i === 0}">${t}</button>`).join('')}</div>${SLOTS.map(([s, t]) => `<div class="thin"><div class="row" style="flex-wrap:nowrap"><input value="${s}" aria-label="Slot name" style="flex:1;min-width:0"><input value="${t}" aria-label="Start of ${s}" style="width:78px;flex:none"><button style="flex:none">Edit</button></div>${cell(CELL['School day'][s], s)}</div>`).join('')}<button>Add a slot</button></div>
<p class="hint">Evening follows tomorrow's day type. A day off counts as a free day here; it only changes that person's timetable.</p></div>`],
  'wf07-day-types': ['Day types', `${top('Day types')}<div class="grid two"><div class="stack"><h2>Where the calendar comes from</h2>
<div class="row"><button aria-pressed="true">Home Assistant</button><button aria-pressed="false">iCal link</button><button aria-pressed="false">CalDAV</button></div>
<label>Public holidays calendar</label><input value="[calendar.feiertage]">
<label>Family calendar</label><input value="[calendar.familie]">
<div class="row"><button>Test fetch</button><span class="hint">[38 entries, 8.12.–14.2.]</span></div>
<h2>Day types</h2>
${[['Public holiday', 'Any entry in the public holidays calendar'], ['School holidays', 'An all-day family entry containing [Ferien]'], ['Day off', 'An all-day family entry containing [schulfrei], per person'], ['Free day', 'Saturday and Sunday'], ['School day', 'Every other day']].map(([t, r], i) => `<div class="thin row" style="flex-wrap:nowrap">${drag}<div style="flex:1"><h3>${t}</h3><p class="hint">${r}</p></div><div class="row" style="flex:none"><button>Edit</button><button>Delete</button></div></div>`).join('')}
<button>Add a day type</button><p class="hint">The first rule that matches wins; drag to change the order.</p></div>
<div class="stack"><h2>Next 14 days</h2><table><tr><th>Day</th><th>[Mia]</th><th>[Jonas]</th></tr>${[['Mon 7.', 'School day', 'School day'], ['Tue 8.', 'Public holiday', 'Public holiday'], ['Wed 9.', 'School day', 'Day off'], ['Thu 10.', 'School day', 'School day'], ['Fri 11.', 'School day', 'School day'], ['Sat 12.', 'Free day', 'Free day'], ['…', '', '']].map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('')}</table><p class="hint">When people differ, the TV uses the school day if one of them has school.</p></div></div>`],
  'wf02-relevance': ['Relevance', `${top('Relevance')}<div class="grid two"><div class="stack"><h2>When data counts as relevant</h2>
${[['[Football club]', 'A match is running; the result until [22:00]', ['Day', 'Afternoon', 'Evening']], ['Bin', 'The day before a pickup', ['Evening']], ['School', 'A test within a day', ['Early', 'Evening']], ['Calendar', 'An appointment within [2] hours', ['Early', 'Day', 'Afternoon']]].map(([n, r, s]) => `<div class="thin row" style="flex-wrap:nowrap;align-items:flex-start">${drag}<div style="flex:1"><div class="row sp"><h3>${n}</h3><label class="check"><input type="checkbox" checked> On</label></div><p>${r}</p><p class="hint">Enters: ${s.join(', ')} (set in the slot plan)</p></div></div>`).join('')}
<p class="hint">Drag to change the order: the first wins when more are relevant than a slot takes.</p><div class="row sp"><span class="hint">How many, and which, each slot takes is set per slot.</span><button data-go="Slot plan">Open the slot plan</button></div></div>
<div class="stack"><h2>Relevant now</h2><div class="box"><h3>[Club A – Club B 1:0, 67']</h3><p>Reason: a match is running</p><p class="hint">Until [18:45] · shows in [Afternoon]</p></div><div class="box"><h3>[Altpapier tomorrow]</h3><p>Reason: the day before a pickup</p><p class="hint">Until [22:00] · shows in [Evening]</p></div><p class="hint">Nothing else is relevant.</p></div></div>`],
  'wf03-templates': ['Templates', `${top('Templates', '<button class="pri">New template</button>')}<div class="grid two"><div class="box stack"><h2 style="margin-top:0">Edit template</h2>
<label>Name</label><input value="[Art and the day]">
<label>Art and data</label><div class="row">${['Art 100 %', 'Art 3/4 · Data 1/4', 'Art 2/3 · Data 1/3', 'Art 1/2 · Data 1/2', 'Art 1/3 · Data 2/3'].map((x, i) => `<button aria-pressed="${i === 2}">${x}</button>`).join('')}</div>
<label>Art on the</label><div class="row"><button aria-pressed="true">Left</button><button aria-pressed="false">Right</button></div>
<label>Data columns</label><div class="row"><button aria-pressed="true">1</button><button aria-pressed="false" disabled>2</button><span class="hint">2 columns from Data 1/2 on</span></div>
<label>Custom design areas</label><div class="thin row sp"><div><strong>[Top of the data column, 1/3 high]</strong><br><span class="hint">Shows: [Weather card] from [Weather]</span></div><div class="row" style="flex:none"><button>Edit</button><button>Delete</button></div></div><button>Add a custom design area</button><p class="hint">A custom design area shows one plug-in's own approved design. Without one, or with nothing to show, the area falls back to the standard blocks.</p>
<label>Preview</label>${canvas(2 / 3, 1, 'left', 'Weather card')}
<p class="hint">A template only sets where art and data sit. Which information goes into [Data 1], [Data 2] or a custom area is set per slot (Slot plan › Edit). Used by: [School day › Early], [Free day › Afternoon].</p>
<div class="row"><button class="pri">Save</button><button>Cancel</button></div></div>
<div class="stack"><h2>Templates</h2>${[['Art only', 1, 0], ['[Art and the day]', 2 / 3, 1, 'Weather card'], ['[Half and half]', 1 / 2, 2]].map(([n, a, c, x]) => `<div class="thin stack">${canvas(a, c, 'left', x)}<div class="row sp"><h3>${n}</h3><div class="row"><button>Edit</button><button>Delete</button></div></div></div>`).join('')}</div></div>`],
  'wf08-art-settings': ['Art settings', `${top('Art settings')}${pick(['[Hallway] · own', '[Living room] · own'], 'Each display has its own wall and frame', 'd8')}<div class="grid two"><div class="stack">
<h2>Wall</h2><div class="row"><button aria-pressed="true">Colour</button><button aria-pressed="false">Wall texture</button></div>
<div class="row">${['[White]', '[Warm grey]', '[Slot colour]'].map((x, i) => `<button aria-pressed="${i === 0}">${x}</button>`).join('')}</div>
<div class="row">${['[Plaster]', '[Brick]', '[Wood panel]'].map(x => `<button class="pic" style="width:96px;height:64px" disabled>${x}</button>`).join('')}</div><p class="hint">Wall textures come with the texture pack.</p>
<h2>Frame</h2><div class="row">${['Solid', 'Wood', 'Carved'].map((x, i) => `<button aria-pressed="${i === 0}"${i ? ' disabled' : ''}>${x}</button>`).join('')}</div><p class="hint">Wood and Carved come with the frame pack. A picture always hangs in a frame.</p>
<label>Frame colour</label><div class="row"><button aria-pressed="true">From the picture (mat colour)</button><button aria-pressed="false">[Pick a colour]</button></div>
<label class="check"><input type="checkbox" checked> Shadow box (the picture set back)</label>
<h2>Museum label</h2><p class="hint">Show a label under:</p>${['Artworks', 'Drawings', 'Photos', 'Posters'].map((x, i) => `<label class="check"><input type="checkbox"${i < 2 ? ' checked' : ''}> ${x}</label>`).join('')}
<p class="hint">Without a label, the picture hangs alone.</p><div class="row"><button class="pri">Save</button><button>Cancel</button></div></div>
<div class="stack"><h2>Preview</h2><div style="aspect-ratio:16/9;border:2px solid #000;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px"><div style="border:12px solid #555;width:30%;aspect-ratio:3/4" class="pic">[Picture]</div><div class="thin hint" style="padding:2px 8px">[Artist, title, year]</div></div><div class="row"><button aria-pressed="true">Artwork</button><button aria-pressed="false">Drawing</button><button aria-pressed="false">Poster</button></div></div></div>`],
  'wf04-data-services': ['Plug-ins', `${top('Plug-ins', '<button class="pri">Add a plug-in</button>')}<div class="grid two"><div class="stack"><h2>Plug-ins</h2>
${[['Calendar', 'Standard: calendar · every 1 h', '[06:40] ok'], ['[Weather]', 'Code · every 1 h · 2 own designs', '[06:42] ok'], ['Vault', 'Code · every 1 h', '[06:35] ok'], ['[Pollen]', 'Config · only when a screen needs it · plain text', '[05:10] old: fetch failed (timeout)'], ['[Timetables]', 'Code · WebUntis · every 6 h · one login per person (People)', '[06:00] ok'], ['[Bin]', 'Config · every 24 h', '[05:00] ok'], ['[Birthdays]', 'Standard: from People · every 24 h', '[05:00] ok'], ['[Energy dashboard]', 'Standard: Home Assistant dashboard · a picture every 1 h', '[06:40] ok'], ['[Family photos]', 'Standard: Immich · albums you pick, kind Photo · every 6 h', '[06:10] ok']].map(([n, k, s]) => `<div class="thin row sp"><div><h3>${n}</h3><p class="hint">${k} · last ${s}</p></div><button>Open</button></div>`).join('')}<p class="hint">Standard plug-ins come with Wandbild and need only their settings; the Home Assistant ones use the connection in Settings: the calendar (Home Assistant, iCal or CalDAV) and a Home Assistant dashboard as a picture. Code and Config are added ones.</p></div>
<div class="box stack"><h2 style="margin-top:0">Add a plug-in</h2>
<label>Name</label><input value="[Pollen]">
<label>URL</label><input value="[https://api.example.org/pollen?lat=…]">
<label>Secret (from Settings › Secrets)</label><input value="[POLLEN_API_KEY]">
<div class="row" style="flex-wrap:nowrap"><div style="flex:1"><label>Fetch every</label><select><option>1 h</option><option>6 h</option><option>12 h</option><option>24 h</option><option>Only when a screen needs it</option></select></div><div style="flex:1"><label>Old after</label><select><option>12 h</option></select></div></div>
<label>Fields</label><table><tr><th>In the answer</th><th>Data key</th></tr><tr><td>[data.birch]</td><td>[pollen_birch]</td></tr><tr><td>[data.grass]</td><td>[pollen_grass]</td></tr></table><button>Add a field</button>
<div class="row"><button>Test fetch</button><span class="hint">[pollen_birch = 2, pollen_grass = 0]</span></div>
<div class="row"><button class="pri">Save</button><button>Cancel</button></div></div></div>`],
  'wf11-service-designs': ['Plug-ins', `${top('[Weather]', '<button>Back to plug-ins</button>')}<div class="grid two"><div class="stack"><h2>Its own designs</h2>
${[['[Weather card]', 'Icon, temperatures, rain', '1/4 or more', 'Approved [8.12.]', 'pic'], ['[Hourly strip]', 'The next 12 hours as a strip', '1/2 or more', 'Waiting for your approval', 'pic']].map(([n, d, w, st]) => `<div class="thin row" style="flex-wrap:nowrap;align-items:flex-start"><div class="pic" style="width:140px;height:96px;flex:none">[Design]</div><div style="flex:1"><h3>${n}</h3><p>${d}</p><p class="hint">Needs a data area of ${w} · ${st}</p><div class="row">${st.startsWith('Approved') ? '<label class="check"><input type="checkbox" checked> Use it</label>' : '<button class="pri">Approve</button>'}<button>Preview</button></div></div></div>`).join('')}
<p class="hint">A design comes with the plug-in. It shows on the TV only once you have approved it; until then, and where a data area is too small, the data shows as plain text in the standard block.</p></div>
<div class="stack"><h2>Plain text</h2><div class="thin"><p><strong>[−2° bis 3°, Schnee ab 14 Uhr]</strong></p><p class="hint">The standard block, always available</p></div>
<h2>Used in</h2><p>[Art and the day]: its custom design area shows [Weather card]</p><p class="hint">A template places a design through a custom design area (Templates).</p></div></div>`],
  'wf10-art-selection': ['Art selection', `${top('Art selection', '<button class="pri">Add a rule</button>')}${pick(['All displays (shared)'], 'Shared by all displays; set Own in Displays to change one', 'd10')}<div class="grid two"><div class="stack"><h2>Rules</h2>
${[['A calendar entry contains [Weihnachten], or [1.12.–26.12.]', 'Pictures tagged [Occasions › Christmas], [Seasons › Winter]'], ['[Mia]’s birthday', 'Her drawings, then pictures tagged [Occasions › Birthday]'], ['Relevant: a [football club] match today', 'Pictures tagged [Sports › Soccer]'], ['School holidays', 'Pictures tagged [Occasions › Holidays], and [Seasons › Summer] in summer'], ['The slot is [Evening] on a [Free day]', 'The [Energy dashboard] as a picture'], ['Otherwise', 'Season, weather and mood']].map(([w, t], i, a) => `<div class="thin row" style="flex-wrap:nowrap;align-items:flex-start">${i < a.length - 1 ? drag : '<span style="width:44px;flex:none"></span>'}<div style="flex:1"><p><strong>When:</strong> ${w}</p><p><strong>Show:</strong> ${t}</p>${i < a.length - 1 ? '<div class="row"><button>Edit</button><button>Delete</button><label class="check"><input type="checkbox" checked> On</label></div>' : ''}</div></div>`).join('')}
<p class="hint">The first rule that matches picks the pictures; drag to change the order. A rule matches on a calendar entry, a date range, a day type, a relevant item, the season or the weather.</p>
<h2>Never show</h2><div>${['Family friendly › No', 'Family friendly › Check first', '[Occasions › Halloween] outside October'].map(x => `<span class="tag">${x}</span>`).join('')}</div><button>Add an exception</button></div>
<div class="stack"><div class="box stack"><h2 style="margin-top:0">Edit rule</h2>
<label>When</label><select><option>A calendar entry contains</option><option>A date range</option><option>A day type</option><option>A relevant item</option><option>A person's birthday</option><option>A slot on a day type</option><option>The season</option><option>The weather</option></select><input value="[Weihnachten]">
<label class="check"><input type="checkbox" checked> Or between</label><div class="row" style="flex-wrap:nowrap"><input value="[1.12.]"><input value="[26.12.]"></div>
<label>Show pictures tagged</label><div class="row" style="gap:6px;align-items:center"><span class="tag" style="margin:0">[Occasions › Christmas]</span><span class="tag" style="margin:0">[Seasons › Winter]</span><button aria-label="Add a tag" title="Add a tag" style="width:44px;padding:0;font-size:20px">+</button></div>
<div class="row"><button aria-pressed="false">All tags</button><button aria-pressed="true">Any tag</button></div>
<label>Kind</label><select><option>Any kind</option><option>Only drawings</option><option>Only posters</option></select>
<p class="hint">[38] pictures match.</p>
<div class="row"><button class="pri">Save</button><button>Cancel</button></div></div>
<h2>Next 7 days</h2><table><tr><th>Day</th><th>Rule</th><th>Pictures</th></tr>${[['Thu 10.', 'Weihnachten', '[Christmas, Winter] · 38'], ['Fri 11.', 'Weihnachten', '[Christmas, Winter] · 38'], ['Sat 12.', 'Weihnachten (a match too, but its rule comes later)', '[Christmas, Winter] · 38'], ['Sun 13.', 'Weihnachten', '[Christmas, Winter] · 38'], ['…', '', '']].map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('')}</table>
<h2>Pin a picture</h2><p class="hint">For a day, a date range or one slot, a picture you choose wins over every rule.</p><div class="row"><button>Pin a picture</button><span class="hint">[No pins]</span></div></div></div>`],
  'wf12-tags': ['Tags', `${top('Tags', '<button class="pri">Add a topic</button>')}<div class="grid two"><div class="stack"><h2>Topics and their tags</h2>
${[["Sports", ["MTB", "Soccer", "Surf", "Ski", "Running", "Climbing"]], ["Seasons", ["Spring", "Summer", "Autumn", "Winter"]], ["Weather", ["Sun", "Rain", "Snow", "Fog", "Storm", "Clouds"]], ["Occasions", ["Birthday", "Christmas", "Easter", "Halloween", "New Year", "Holidays", "First day of school"]], ["Time of day", ["Morning", "Day", "Evening", "Night"]], ["Places", ["Sea", "Mountains", "Lake", "Forest", "City", "Countryside"]], ["Subjects", ["Animals", "People", "Landscape", "Flowers", "Still life", "House", "Vehicles"]], ["Moods", ["Calm", "Cheerful", "Cosy", "Dramatic"]], ["Style", ["Illustration", "Photo", "Abstract", "Text", "Collage", "Map"]], ["Family friendly", ["Yes", "Check first", "No"]]].map(([t, xs], i) => `<div class="thin stack"><div class="row" style="align-items:center">${drag}<h3 style="flex:1 1 100px;min-width:0;margin:0">${t}</h3><div class="row" style="flex:none;flex-wrap:nowrap"><button aria-label="Topic colour" style="padding:0 8px"><span class="pic" style="display:inline-flex;width:40px;height:24px;font-size:12px">[C${i + 1}]</span></button><button>Edit</button><button>Delete</button></div></div><div class="row tagrow" style="gap:6px;align-items:center"><span class="tagset" style="display:contents">${xs.map(x => `<span class="tag" style="margin:0">${x}</span>`).join('')}</span><button aria-label="Add a tag to ${t}" title="Add a tag" style="flex:none;width:44px;padding:0;font-size:20px">+</button></div></div>`).join('')}
<p class="hint">Each topic has its own colour, and its tags show in that colour everywhere (art review, art selection); the colours come with the look, not in the wireframes. The default topics and tags, proposed. Add, rename or remove them; a renamed tag stays on every picture that has it.</p></div>
<div class="stack"><h2>Where tags are used</h2><p>The art import skill tags every new picture from this list, and asks in the art review when it is unsure.</p><p>Art selection picks pictures by tag.</p>
<div class="box"><h3>[Seasons › Winter]</h3><p class="hint">[214] pictures · used in [2] art selection rules</p><div class="row"><button>Rename</button><button>Merge into …</button><button>Remove</button></div><p class="hint">Removing a tag takes it off [214] pictures; a rule that uses it stops matching.</p></div></div></div>`],
  'wf13-displays': ['Displays', `${top('Displays', '<button class="pri">Add a display</button>')}<div class="grid two"><div class="stack"><h2>Edit display</h2>
<label>Name</label><input value="[Hallway]">
<label>Kind</label><select><option>Samsung The Frame (built in)</option><option disabled>Apple TV (later)</option><option disabled>Hisense CanvasTV (later)</option></select>
<p class="hint">A display kind is a plug-in, like any other: it brings its own settings fields and says what the display can do.</p>
<h2>Settings of this kind</h2>
<label>Address on the home network</label><input value="[192.0.2.50]">
<label>Pairing</label><div class="thin stack"><p><strong>[Paired 3 Dec]</strong> · secret [FRAME_HALLWAY_TOKEN]</p>
<p class="hint">First time, or after a TV reset:</p><p>1. Turn the TV on, on the same network as Wandbild.</p><p>2. Press Pair. The TV asks "Allow [Wandbild]?"</p><p>3. Choose Allow with the TV remote. Wandbild stores the TV's token as a secret.</p>
<div class="row"><button>Pair</button><span class="hint">Waiting 60 s for the TV</span></div></div>
<p class="hint">Read from the display: [3840 × 2160, Art Mode, matte off]</p>
<h2>Now on this display</h2><div class="thin stack"><div class="row" style="flex-wrap:nowrap;align-items:flex-start"><div class="pic" style="width:160px;aspect-ratio:16/9;flex:none">[What the TV shows]</div><div><p><strong>[Art Mode · since 06:42]</strong></p><p class="hint">Slot [Early] on a [School day] · template [Art and the day] · picture [Hunters in the Snow]</p></div></div>
<label>What happened</label><table><tr><th>Time</th><th>Event</th></tr>${[['06:42', 'Picture changed: slot [Early] started'], ['06:40', 'Presence: someone there, display woken'], ['05:10', '[Pollen] fetch failed (timeout); its data shows as old'], ['22:10', 'Nobody there for 10 min: display off'], ['22:00', 'Slot [Night]: TV off']].map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('')}</table><button>Show the whole log</button></div>
<h2>What it shows</h2>
<label>Own or shared</label><table><tr><th>Setting</th><th>For [Hallway]</th></tr>${[['Slot plan', 'Own'], ['Slot names and times (in the slot plan)', 'Shared'], ['Art selection rules', 'Shared'], ['Art settings (wall, frame)', 'Own'], ['Templates, tags, plug-ins, people', 'Always shared']].map(([k, v]) => `<tr><td>${k}</td><td>${v === 'Always shared' ? '<span class="hint">Always shared</span>' : `<select aria-label="${k}"><option>${v}</option><option>${v === 'Own' ? 'Shared' : 'Own'}</option></select>`}</td></tr>`).join('')}</table>
<p class="hint">Own starts as a copy of the shared one. A screen with an own setting gets a Display picker at the top.</p>
<label>Refresh the screen every</label><select><option>5 min</option><option>1 min</option><option>15 min</option><option>1 h</option><option>Only when the slot or its data changes</option></select>
<p class="hint">A new picture or new data shows at the next refresh. The Frame takes a few seconds to change its picture.</p>
<h2>Sensors</h2>
${[['Presence', '[binary_sensor.hallway_presence]', 'Wake the display when someone is there; off after [10 min] with nobody'], ['Motion', '[binary_sensor.hallway_motion]', 'Refresh the screen at once when someone passes'], ['Light', '[sensor.hallway_lux]', 'Brightness follows the room light; off below [5 lx]']].map(([k, e, a]) => `<div class="thin row sp" style="flex-wrap:nowrap;align-items:flex-start"><div style="min-width:0"><h3>${k}</h3><p style="overflow-wrap:anywhere">${e}</p><p class="hint">${a}</p></div><div class="row" style="flex:none"><label class="check"><input type="checkbox" checked> On</label><button>Edit</button><button>Delete</button></div></div>`).join('')}
<div class="box stack"><h3>Edit sensor: Presence</h3>
<label>Kind</label><select><option>Presence</option><option>Motion</option><option>Light</option></select>
<label>Entity</label><select><option>[binary_sensor.hallway_presence] (Home Assistant)</option><option>[wandbild/hallway/presence] (MQTT)</option></select>
<p class="hint">State now: [on] · [06:40]</p>
<label>When someone is there</label><select><option>Wake the display</option><option>Do nothing</option></select>
<label>Off after nobody for</label><select><option>10 min</option><option>2 min</option><option>30 min</option><option>Never</option></select>
<label class="check"><input type="checkbox" checked> Only while the slot is not TV off</label>
<div class="row"><button class="pri">Save</button><button>Cancel</button></div></div>
<button>Add a sensor</button>
<p class="hint">Sensors come through the Home Assistant or MQTT connection (Settings). Without a sensor, the display follows only the slot plan.</p>
<label class="check"><input type="checkbox" checked> Show its state in the app's status bar</label>
<div class="row"><button>Show a test picture</button><button class="pri">Save</button><button>Cancel</button></div></div>
<div class="stack"><h2>Displays</h2>
${[['[Hallway]', 'Samsung The Frame', '[Art Mode · 06:42 ok]'], ['[Living room]', 'Samsung The Frame', '[Off since 22:00] · why: slot [Night] is TV off'], ['[Kitchen]', 'Samsung The Frame', '<strong>[Not reachable since 07:15]</strong> · why: no answer at [192.0.2.52]; is the TV on the network?']].map(([n, k, st]) => `<div class="thin row sp"><div><h3>${n}</h3><p>${k}</p><p class="hint">${st}</p></div><button>Open</button></div>`).join('')}
<div class="thin"><h3>Later kinds</h3><p class="hint">Apple TV and Hisense CanvasTV come as display plug-ins in a later phase. A kind that cannot show something (for example no Art Mode) says so, and the slot plan hides what it cannot do.</p></div></div></div>`],
  'wf14-settings': ['Settings', `${top('Settings')}<div class="grid two" style="margin-bottom:24px"><div class="stack"><h2>Secrets</h2>
<table style="overflow-wrap:anywhere"><tr><th>Name</th><th>State</th><th></th></tr>${[['[HA_TOKEN]', 'Set [3 Dec]'], ['[ANTHROPIC_API_KEY]', 'Set [3 Dec]'], ['[FRAME_HALLWAY_TOKEN]', 'Set by pairing'], ['[POLLEN_API_KEY]', 'Missing'], ['[MQTT_PASSWORD]', 'Missing']].map(([n, st]) => `<tr><td>${n}</td><td>${st === 'Missing' ? '<strong>Missing</strong>' : st}</td><td><button>${st === 'Missing' ? 'Set value' : 'Replace'}</button></td></tr>`).join('')}</table>
<button>Add a secret</button></div>
<div class="stack"><h2>How secrets work</h2><p class="hint">A secret is a token, key or password. You type its value once here; Wandbild keeps it encrypted on the server and never shows it again. Every other field names a secret from this list, so the value never sits on any other screen.</p><p class="hint">A secret marked Missing stops what uses it, with a note in that row.</p></div></div>
<div class="grid two" style="margin-bottom:24px"><div class="stack"><h2>Home Assistant</h2>
<div class="box stack"><div class="row sp"><h3>[Connected] · [2026.12.1]</h3><button>Test the connection</button></div>
<label>Address</label><input value="[http://homeassistant.local:8123]">
<label>Secret (from Settings › Secrets)</label><input value="[HA_TOKEN]">
<p class="hint">A long-lived access token from a Home Assistant user made for Wandbild.</p></div></div><div class="stack"><h2>Uses the Home Assistant connection</h2>
<table><tr><th>What</th><th>Where</th></tr>${[['Calendar (day types)', 'Plug-ins'], ['[Energy dashboard]', 'Plug-ins'], ['Presence, motion and light sensors', 'Displays'], ['[Football club] result', 'Plug-ins']].map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('')}</table>
<p class="hint">Set it up once here. Every plug-in that needs Home Assistant uses this connection, and stops with a clear note in its row when the connection is down.</p></div></div>
<div class="grid two" style="margin-bottom:24px"><div class="stack"><h2>AI for tagging</h2>
<div class="box stack"><div class="row sp"><h3>[Connected]</h3><button>Test the connection</button></div>
<label>Provider</label><div class="row"><button aria-pressed="true">Anthropic</button><button aria-pressed="false">OpenRouter</button><button aria-pressed="false">Mac, on the device</button></div><button>Set up the Mac helper</button>
<label>Secret (from Settings › Secrets)</label><input value="[ANTHROPIC_API_KEY]">
<label>Model</label><select><option>[Claude Sonnet 5.5] · about [0.007 USD] a picture</option><option>[Claude Haiku 5.5] · cheaper, weaker on artists</option><option>[Claude Opus 5.5] · best, about [5×] the cost</option></select>
<p class="hint">With OpenRouter: the secret is [OPENROUTER_API_KEY], and the model list shows the vision models OpenRouter offers. Mac, on the device: free, and no picture leaves the house. It needs a Mac running the Wandbild helper ([Mac mini · reachable]): Set up the Mac helper shows the download and a pairing code you type on the Mac. In a test on 50 posters it found fewer tags than Claude, so with it every picture gets Family friendly › Check first and goes to Art review. Used by Art import to tag new pictures. Spent this month: [1.20 USD].</p></div></div><div class="stack"><h2>Uses the AI for tagging</h2>
<table><tr><th>What</th><th>Where</th></tr>${[['Tags, title, artist and year of new pictures', 'Art import'], ['Family friendly proposal (Yes, Check first, No)', 'Art import'], ['Marks screenshots and order templates', 'Art import']].map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('')}</table>
<p class="hint">Only Art import sends pictures to the AI, one at a time. Nothing else in Wandbild uses it. When it is down, imports wait and continue later.</p></div></div>
<div class="grid two" style="margin-bottom:24px"><div class="stack"><h2>MQTT (optional)</h2>
<div class="box stack"><div class="row sp"><h3>[Not set up]</h3><button>Test the connection</button></div>
<label>Broker</label><input value="[mqtt://192.0.2.21:1883]">
<label>Secret (from Settings › Secrets)</label><input value="[MQTT_PASSWORD]"></div></div><div class="stack"><h2>Uses MQTT</h2>
<table><tr><th>What</th><th>Where</th></tr><tr><td>Sensors that are not in Home Assistant</td><td>Displays</td></tr></table>
<p class="hint">Optional. Without it, sensors come only from Home Assistant.</p></div></div>
<div class="row"><button class="pri">Save</button><button>Cancel</button></div>`],
  'wf15-art-import': ['Art import', `${top('Art import')}<div class="grid two"><div class="stack"><h2>Add pictures</h2>
<div class="box" style="text-align:center;padding:32px 12px"><p><strong>Drop pictures or a zip here</strong></p><p class="hint">JPEG, PNG or HEIC, or a zip of them · from the phone: the photo library or the camera</p><div class="row" style="justify-content:center"><button class="pri">Choose files</button><button>Take a photo</button></div></div>
<label>Kind</label><div class="row">${['The AI decides per picture', 'All posters', 'All artworks', 'All drawings', 'All photos'].map((x, i) => `<button aria-pressed="${i === 0}">${x}</button>`).join('')}</div>
<p class="hint">A mixed batch is fine: the AI sets the kind of each picture, and you change it in Art review. For drawings, Art review asks who drew it (People).</p>
<h2>Running now</h2>
<table><tr><th>Step</th><th>Pictures</th></tr>${[['Uploaded', '[24]'], ['Already in the vault, skipped', '[3]'], ['Mat colour (on the server)', '[21] of [21]'], ['Tags, title, artist, Family friendly (AI)', '[14] of [21]'], ['Need you in Art review', '[5]']].map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('')}</table>
<p class="hint">You can close the app; the import goes on and Art review shows what needs you.</p></div>
<div class="stack"><h2>How it works</h2>
<p>1. Wandbild skips pictures the vault already has.</p><p>2. The server finds the mat colour for the frame. A picture always hangs whole, so there is no cut-out to find.</p><p>3. The AI model writes the tags from your tag list (Tags), the title, artist and year, and a Family friendly tag. It also marks screenshots and order templates.</p><p>4. Marked pictures and pictures it is unsure about go to Art review; the rest are ready to show.</p>
<h2>AI model</h2><p class="hint">Uses the AI for tagging in Settings ([Anthropic · Claude Sonnet 5.5]) · about [0.007 USD] a picture · each picture is sent to that provider for tagging.</p>
<h2>Last imports</h2>${[['[8 Dec]', '[51] posters', '[41] ready · [10] reviewed'], ['[2 Dec]', '[6] drawings', '[6] ready']].map(([d, n, r]) => `<div class="thin row sp"><div><h3>${d} · ${n}</h3><p class="hint">${r}</p></div><button>Open</button></div>`).join('')}</div></div>`],
  'wf16-people': ['People', `${top('People', '<button class="pri">Add a person</button>')}<div class="grid two"><div class="stack"><h2>Edit person</h2>
<label>Name on the TV</label><input value="[Mia]">
<label>Kind</label><div class="row">${['Child', 'Adult', 'Guest'].map((x, i) => `<button aria-pressed="${i === 0}">${x}</button>`).join('')}</div>
<label>Colour</label><div class="row"><button aria-label="Person colour" style="padding:0 10px"><span class="pic" style="display:inline-flex;width:56px;height:24px;font-size:12px">[P1]</span></button><span class="hint">Marks this person on the TV, each person has their own colour</span></div>
<label>Birthday</label><input value="[14.3.2016]">
<h2>Sign-in</h2>
<label>Role in the app</label><div class="row">${['No sign-in', 'Family', 'Admin'].map((x, i) => `<button aria-pressed="${i === 0}">${x}</button>`).join('')}</div>
<label>Signs in with</label><input value="" placeholder="[e-mail for the sign-in link]" aria-label="E-mail for the sign-in link">
<p class="hint">Children usually have no sign-in. See the roles table on the right.</p>
<h2>Timetable and school</h2>
<label>Timetable</label><select><option>[WebUntis: Mia, 4b]</option><option>None</option></select>
<label>Own calendar for day types</label><input value="[calendar.mia]">
<label class="check"><input type="checkbox" checked> Counts for the day type (school day, day off)</label>
<h2>Drawings</h2><p class="hint">[23] drawings in the vault name [Mia] as the artist.</p>
<div class="row"><button class="pri">Save</button><button>Cancel</button></div></div>
<div class="stack"><h2>People</h2>
${[['[Mia]', 'Child · timetable · [23] drawings'], ['[Jonas]', 'Child · timetable · [11] drawings'], ['[Anna]', 'Adult · birthday only'], ['[Grandma]', 'Guest · birthday only']].map(([n, d]) => `<div class="thin row sp"><div><h3>${n}</h3><p class="hint">${d}</p></div><div class="row" style="flex:none"><button>Edit</button><button>Delete</button></div></div>`).join('')}
<p class="hint">People are used by timetables, day types, birthdays and the artist of a drawing. Deleting a person asks what happens to their drawings first: keep them without a name, or give them to someone else.</p>
<h2>Roles</h2><table><tr><th>Can</th><th>Family</th><th>Admin</th></tr>${[['See Preview and the vault', '✓', '✓'], ['Review art, pin, show it now', '✓', '✓'], ['Import pictures', '✓', '✓'], ['Change plan, templates, rules, tags', '–', '✓'], ['Displays, plug-ins, people, settings, secrets', '–', '✓']].map(r => `<tr>${r.map(x => `<td>${x}</td>`).join('')}</tr>`).join('')}</table>
<p class="hint">At least one person stays Admin. A Family user sees the Setup menu without its buttons.</p></div></div>`],
  'wf05-art-review': ['Art review', `${top('Art review')}<div class="row"><button class="pri">Needs you [5]</button><button>Done [7]</button><button>Refused [2]</button></div>
<div class="row sp" style="margin-top:12px"><label class="check" style="margin:0"><input type="checkbox"> Select all [5]</label><div class="row"><button>Keep selected</button><button>Refuse selected</button></div></div>
<div class="grid three" style="margin-top:12px">${[['Poster', 'Family friendly › Check first', ['[Seasons › Winter]', '[Weather › Snow]', '[Places › City]'], '<label>Family friendly</label><div class="row"><button aria-pressed="false">Yes</button><button aria-pressed="true">Check first</button><button aria-pressed="false">No</button></div>'], ['Artwork', 'Artist unsure: [Pissarro?]', ['[Time of day › Morning]', '[Places › City]'], '<label>Artist</label><input value="[Camille Pissarro]"><label>Title and year</label><input value="[Boulevard Montmartre, 1897]">'], ['Drawing', 'Which person drew it?', ['[Weather › Sun]', '[Subjects › House]'], '<label>Drawn by</label><select><option>Choose a person</option><option>[Mia]</option><option>[Jonas]</option><option>Someone else</option></select>']].map(([k, q, w, f]) => `<div class="thin stack"><label class="check" style="margin:0"><input type="checkbox" checked> Select</label><div class="pic" style="height:160px">[Picture]</div><p><span class="tag" style="background:${kc(k)}">${k}</span> <span class="hint">[added 9.12.]</span></p><h3>${q}</h3>${f}<div>${w.map(x => `<span class="tag">${x}</span>`).join('')}</div><div class="row"><button class="pri">Keep</button><button>Refuse</button><button>Change tags</button></div></div>`).join('')}</div>
<p class="hint">Keep sets Family friendly › Yes unless you chose otherwise. Refused pictures stay under Refused and can be brought back.</p>`],
  'wf17-vault': ['Vault', `${top('Vault', '<span class="hint">[214] pictures</span>')}<div class="grid two vault"><div class="stack"><h2>Filter by tag</h2>
<p class="hint">The number is how many pictures have the tag. <strong>Few</strong> marks a tag with fewer than 5 pictures: rules that use it soon repeat the same picture. Family friendly is never marked.</p>
${[['Seasons', [['Spring', 18], ['Summer', 41], ['Autumn', 22], ['Winter', 37]]], ['Occasions', [['Birthday', 6], ['Christmas', 12], ['Easter', 3], ['Halloween', 2], ['New Year', 0]]], ['Sports', [['MTB', 4], ['Soccer', 9], ['Surf', 7], ['Ski', 11]]], ['Family friendly', [['Yes', 196], ['Check first', 14], ['No', 4]]]].map(([t, xs]) => `<div class="thin stack"><h3>${t}</h3><div class="row" style="gap:6px">${xs.map(([n, c], i) => `<button aria-pressed="${t === 'Seasons' && n === 'Winter'}" style="${c < 5 && t !== 'Family friendly' ? 'border-style:dashed;' : ''}">${n} · ${c}${c < 5 && t !== 'Family friendly' ? ' · <strong>Few</strong>' : ''}</button>`).join('')}</div></div>`).join('')}
<p class="hint">Topics with no Few tag are folded: Weather, Time of day, Places, Subjects, Moods.</p>
<div class="row"><label class="check"><input type="checkbox"> Only Few tags</label></div>
<label>Kind</label><div class="row">${['All', 'Poster', 'Artwork', 'Drawing', 'Photo'].map((x, i) => `<button aria-pressed="${i === 0}"${i ? ` style="background:${kc(x)}"` : ''}>${x}</button>`).join('')}</div><p class="hint">Each kind has its own card colour. These tints only mark the kind; the final colours come with the design.</p></div>
<div class="stack"><div class="row sp"><h2>[37] pictures · Seasons › Winter</h2><button>Clear filters</button></div>
<div class="row"><span class="hint">[0] selected</span><button>Add a tag</button><button>Remove a tag</button><button>Change kind…</button><button>Family friendly…</button></div>
<div class="grid three">${[['[Hunters in the Snow]', 'Artwork', '[Weather › Snow]'], ['[Winter poster]', 'Poster', '[Places › Mountains]'], ['[Snowman]', 'Drawing · [Mia]', '[Moods › Cheerful]'], ['[Frozen pond]', 'Photo', '[Places › Lake]'], ['[Ski race]', 'Poster', '[Sports › Ski]'], ['[Winter village]', 'Artwork', '[Places › Countryside]']].map(([n, k, t]) => `<div class="thin stack" style="background:${kc(k)}"><label class="check" style="margin:0"><input type="checkbox"> Select</label><div class="pic" style="height:120px;background-color:#fff">[Picture]</div><h3>${n}</h3><p><strong>${k}</strong></p><div><span class="tag">${t}</span></div><button>Edit</button></div>`).join('')}</div>
<button>Show more</button></div></div>`],
  'wf19-start': ['Getting started', `${top('Getting started', '<span class="hint">[3] of [7] done</span>')}<div class="grid two"><div class="stack"><h2>Set up Wandbild, step by step</h2>
${[['Secrets', 'Type the tokens and keys once', 'Settings', 1], ['Home Assistant', 'Connect it for the calendar, dashboards and sensors', 'Settings', 1], ['AI for tagging', 'Pick a provider and model', 'Settings', 1], ['A display', 'Pair the TV with the remote', 'Displays', 0], ['People', 'Add the family, with timetables', 'People', 0], ['Pictures', 'Import the first pictures and review them', 'Art import', 0], ['Day types and slot plan', 'Check what the TV shows when; the defaults work', 'Slot plan', 0]].map(([n, d, g, ok], i) => `<div class="thin row" style="flex-wrap:nowrap;align-items:center"><span style="flex:none;width:44px;text-align:center;font-weight:800">${ok ? '✓' : i + 1}</span><div style="flex:1;min-width:0"><h3>${n}</h3><p class="hint">${d}</p></div><button data-go="${g}" style="flex:none"${!ok && i === 3 ? ' class="pri"' : ''}>${ok ? 'Change' : 'Start'}</button></div>`).join('')}</div>
<div class="stack"><h2>What you need</h2><p>A Samsung The Frame on the home network, Home Assistant (optional: for the calendar and sensors), an API key for the AI, and a few pictures.</p><p class="hint">This page shows until every step is done; the Slot plan shows a reminder above it. Later it stays under Setup › Start.</p><div><button data-go="Empty and error states">See the empty and error states</button></div></div></div>`],
  'wf18-picture': ['Vault', `${top('[Hunters in the Snow]', '<button>Back to the vault</button>')}<div class="grid two"><div class="stack"><div class="pic" style="aspect-ratio:4/3">[Picture]</div>
<h2>On the wall</h2><p class="hint">Shown [12] times · last [Mon 7., Early, Hallway] · next [Thu 10., Early] by rule [Weihnachten]</p>
<div class="row"><button>Pin it</button><button>Show it now</button></div></div>
<div class="stack"><h2>Card</h2>
<label>Kind</label><div class="row">${['Poster', 'Artwork', 'Drawing', 'Photo'].map((x, i) => `<button aria-pressed="${i === 1}">${x}</button>`).join('')}</div>
<label>Title</label><input value="[Hunters in the Snow]"><label>Artist</label><input value="[Pieter Bruegel the Elder]"><label>Year and technique</label><input value="[1565, oil on wood]">
<label class="check"><input type="checkbox" checked> Show the museum label</label>
<label>Tags</label><div class="row" style="gap:6px;align-items:center">${['[Seasons › Winter]', '[Weather › Snow]', '[Places › Countryside]', '[Moods › Calm]'].map(x => `<span class="tag" style="margin:0">${x}</span>`).join('')}<button aria-label="Add a tag" title="Add a tag" style="width:44px;padding:0;font-size:20px">+</button></div>
<label>Family friendly</label><div class="row"><button aria-pressed="true">Yes</button><button aria-pressed="false">Check first</button><button aria-pressed="false">No</button></div>
<label class="check"><input type="checkbox"> Screenshot or order template (never shown)</label>
<p class="hint">Mat colour [#d8cbb0] · added [8.12.] by [Art import] · source [poster-zip-3]</p>
<div class="row"><button class="pri">Save</button><button>Delete from the vault</button></div></div></div>`],
  'wf20-states': ['Empty and error states', `${top('Empty and error states', '<button data-go="Getting started">Back to set-up</button>')}<p class="hint">How screens look before there is anything in them, and when something fails. Each box is the top of that screen.</p>
<h2>Empty</h2><div class="grid two">${[['Vault', 'No pictures yet', 'Import posters, artworks, drawings or photos. Wandbild tags them for you.', 'Import pictures', 'Art import'], ['Art review', 'Nothing needs you', 'New pictures show here when the AI is unsure or a picture is Check first.', 'Open the vault', 'Vault'], ['Plug-ins', 'Only the standard plug-ins', 'The calendar and the Home Assistant dashboard are ready once Home Assistant is connected. Add weather, timetables or your own.', 'Add a plug-in', 'Plug-ins'], ['Displays', 'No display yet', 'Turn the TV on and keep it on the same network. Pairing takes three steps and the remote.', 'Add a display', 'Displays'], ['People', 'No people yet', 'Timetables, birthdays and drawings need people. Children usually need no sign-in.', 'Add a person', 'People'], ['Art selection', 'No rules yet', 'Without rules, Wandbild shows Family friendly › Yes pictures in turn.', 'Add a rule', 'Art selection']].map(([sc, h, p, b, g]) => `<div class="thin stack"><p class="hint">${sc}</p><h3>${h}</h3><p>${p}</p><div><button class="pri" data-go="${g}">${b}</button></div></div>`).join('')}</div>
<h2>Errors, in place</h2><div class="grid two">${[['Displays', '[Kitchen] is not reachable since [07:15]', 'Is the TV on and on the network? Wandbild tries again every minute.', 'Try now'], ['Plug-ins', '[Pollen]: fetch failed (timeout) at [06:40]', 'The TV shows the last data until [12:00], then leaves it out.', 'Fetch now'], ['Settings', 'Home Assistant does not answer', 'The calendar, the dashboard and the sensors wait. Day types fall back to Free day rules.', 'Test the connection'], ['Art import', '[3] pictures could not be read', '[IMG_2231.heic] and 2 more: the file is damaged or not a picture.', 'Show the files'], ['Preview', 'No picture matches [Early] on [Sat 12.]', 'The rule [Weihnachten] needs Family friendly › Yes pictures; [0] are left after the last 7 days.', 'Open Art selection'], ['Secrets', 'The key [ANTHROPIC_KEY] was refused', 'Art import is paused. Replace the value in Settings › Secrets.', 'Replace the value']].map(([sc, h, p, b]) => `<div class="thin stack" style="border-left:6px solid #000"><p class="hint">${sc}</p><h3>${h}</h3><p>${p}</p><div><button>${b}</button></div></div>`).join('')}</div>`],
  'wf21-sign-in': ['Sign in', `<div style="max-width:420px;margin:48px auto" class="stack"><h1>Wandbild</h1><p>Sign in to plan what the wall shows.</p>
<button class="pri" data-go="Slot plan">Sign in with a passkey</button>
<label for="mail">Or get a sign-in link</label><input id="mail" placeholder="[e-mail]"><button>Send the link</button>
<p class="hint">Only people with a role in Setup › People can sign in. The TV itself never needs a sign-in.</p>
<div class="box stack"><h3>First start</h3><p class="hint">The first person to open a fresh install sets a passkey and becomes Admin. Then Getting started opens.</p></div></div>`],
  'wf09-preview': ['Preview', `${top('Preview')}<div class="row" style="margin-bottom:12px"><label for="disp" style="margin:0">Display</label><select id="disp" style="width:auto;min-width:220px"><option>[Hallway] · The Frame</option><option>[Living room] · The Frame</option></select><span class="hint">Each display has its own plan</span></div><div class="stack"><div class="row"><button>Today</button><button class="pri">Tomorrow</button><label for="pdate" style="margin:0">Or a date</label><input id="pdate" style="width:auto" value="[24.12.2026]"><span class="hint">[Friday, 11 December] · School day</span></div><p class="hint">Preview follows the plan and the rules. Sensors can still turn the display off; Displays › Now on this display shows why.</p>
<div class="grid three">${[['06:00 Early', '[Art and the day]', '[Timetables, 1 relevant: test]', '[Christmas, Winter]'], ['08:00 Day', 'Art only', '[Slot plan: art only]', '[Christmas, Winter]'], ['13:00 Afternoon', 'Art only', '[Nothing relevant]', '[Christmas, Winter]'], ['18:00 Evening', '[Half and half]', '[Bin due tomorrow]', '[Christmas, Winter]'], ['22:00 Night', 'TV off', '', '']].map(([t, n, w, p]) => `<div class="thin stack">${n === 'TV off' ? '<div class="thin" style="aspect-ratio:16/9">Off</div>' : '<div class="pic" style="aspect-ratio:16/9">[Rendered screen]</div>'}<h3>${t} · ${n}</h3>${w ? `<p class="hint">Why: ${w}</p>` : ''}${p ? `<p class="hint">Picture: ${p}</p>` : ''}</div>`).join('')}</div></div>`],
};
const doc = (t, b) => `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${t}</title><link rel="stylesheet" href="../tokens/tokens.css"><style>${css}</style></head><body><div class="wf">${t === 'Sign in' ? '' : nav(t)}${b}</div></body></html>\n`;
(async () => {
  const b = await chromium.launch();
  for (const [k, [t, body]] of Object.entries(F)) {
    const f = path.join(OUT, k + '.html'); fs.writeFileSync(f, doc(t, body));
    for (const w of [390, 1280]) {
      const p = await b.newPage({ viewport: { width: w, height: 800 } }); await p.goto(pathToFileURL(f).href);
      const bad = await p.evaluate(w => { const r = []; if (document.documentElement.scrollWidth > w) r.push('wider than ' + w);
        for (const e of document.querySelectorAll('button')) { const q = e.getBoundingClientRect(); if (q.width && (q.height < 44 || q.width < 44)) r.push('small target ' + e.textContent); } return r; }, w);
      console.log(k, w, bad.join('; ') || 'ok'); if (bad.length) process.exitCode = 1;
      await p.screenshot({ path: path.join(OUT, `${k}-${w}.png`), fullPage: true }); await p.close();
    }
  }
  await b.close();
})();
