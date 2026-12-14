// Writes one preview per approved component into design/components/: preview.html, light.png and dark.png.
// Usage: node design/sources/components/build.cjs <path to the playwright module>. Content is invented; the two paintings are public domain.
const fs = require('fs'), path = require('path'); const { chromium } = require(path.resolve(process.argv[2]));
const OUT = path.resolve(__dirname, '../../components');
const { STATES, bar } = require('./status.cjs');
const AD = require('../admin/build.cjs'); // CO28 menu, CO29 tag pill and the icons come from the admin screens' source
const pic = p => `<img src="../../sources/components/pics/${p}" alt="">`;
const range = on => `<div class="range" role="group" aria-label="Time range">${['3 h', '12 h', '24 h'].map(x => `<button aria-pressed="${x === on}">${x}</button>`).join('')}</div>`;
const room = (w, t, s, slot, inner, cls = '') => `<button class="room wall-${w} ${cls}"><span><b>${t}</b><strong>${s}</strong><small>${slot}</small></span><span class="mount">${inner}</span></button>`;
const child = (cls, n, end, subj, bring) => `<div class="child ${cls}"><h3>${n}</h3><p>aus um <b>${end}</b></p><ul>${subj.map(x => `<li>${x}</li>`).join('')}</ul><p class="bring">${bring}</p></div>`;
const tag = '<span class="tag">Showing now, until 08:00</span>', ph = t => `<span class="ph">${t}</span>`, row = 'display:flex;flex-wrap:wrap;gap:16px;padding:20px';
const C = [ // folder, width, body
  ['CO01-PageHeader', 480, `<div class="head"><h1>Wed, 9 Dec</h1>${range('12 h')}</div>`],
  ['CO02-RangeSwitch', 480, `<div style="${row}">${['3 h', '12 h', '24 h'].map(range).join('')}${range('3 h').replace('<button aria-pressed="false"', '<button class="is-focus" aria-pressed="false"')}</div>`],
  ['CO03-OpenRoom', 480, `<div class="open wall-early">${tag}<h2>School morning</h2><div class="tv">${pic('winter.jpg')}</div><dl class="facts"><div><dt>Slot</dt><dd>Early</dd></div><div><dt>Sources</dt><dd>School morning, Art Archive</dd></div></dl></div><div class="open wall-day"><span class="tag">Showing now, until 13:00</span><h2>Art Mode</h2><div class="tv"><span class="art-mode">The TV shows its own art</span></div><dl class="facts"><div><dt>Slot</dt><dd>Day</dd></div><div><dt>Source</dt><dd>The TV's Art Mode</dd></div></dl></div><div class="open wall-night"><p>Until 06:00</p><h2>TV off</h2><div class="tv"><span class="tv-off">Off</span></div><dl class="facts"><div><dt>Slot</dt><dd>Night</dd></div></dl></div>`],
  ['CO04-ClosedRoom', 480, `${room('day', '08:00', 'Winter art', 'Day', pic('wave.jpg'))}${room('afternoon', '13:00', 'Drawings and photos', 'Afternoon', pic('drawing.svg'), 'is-focus')}${room('evening', '18:00', 'Evening art', 'Evening', ph('Loading'))}${room('day', '08:00', 'Winter art', 'Day', ph('No picture'))}<div class="room wall-night" style="display:block;padding:16px 20px"><b>22:00</b><strong>TV off</strong><small>Night</small></div>${room('day', '08:00', 'Art Mode', 'Day', '<span class="art-mode">Art Mode</span>')}`],
  ['CO05-TvFrame', 480, `<div class="wall-early" style="display:grid;gap:16px;padding:20px">${[pic('winter.jpg'), ph('Loading'), ph('No picture')].map(x => `<div class="tv">${x}</div>`).join('')}</div>`],
  ['CO06-Mount', 480, `<div class="wall-day" style="display:grid;grid-template-columns:repeat(3,128px);gap:16px;padding:20px">${[pic('wave.jpg'), ph('Loading'), ph('No picture')].map(x => `<span class="mount">${x}</span>`).join('')}</div>`],
  ['CO07-Tag', 480, `<div class="wall-early" style="padding:20px">${tag}</div>`],
  ['CO08-Buttons', 480, `<div style="${row}"><button class="btn pri">Show now</button><button class="btn">Cancel</button><button class="btn del">Delete</button><button class="btn" disabled>Show now</button><button class="btn is-focus">Cancel</button></div>`],
  ['CO09-Notice', 480, `<div class="note err"><b>The TV does not answer</b>The preview still works.<br><button class="btn">Try again</button></div><div class="note"><b>No drawings yet</b>The afternoon shows family photos until then.</div>`],
  ['CO10-TimeToLeave', 760, '<div class="wall-early" style="padding:60px 56px"><p class="leave">Los bis<b>7:28</b></p></div>'],
  ['CO11-ChildCard', 1160, `<div style="display:flex">${child('', 'Mia', '13:10', ['Mathematik', 'Deutsch', 'Englisch', 'Bewegung & Sport', 'Biologie'], 'Turnsachen')}${child('two', 'Jonas', '11:45', ['Gesamtunterricht', 'Musik', 'Schwimmen'], 'Schwimmsachen')}</div>`],
  ['CO12-PictureWithLabel', 1160, `<div class="art">${pic('winter.jpg')}<p><b>Camille Pissarro</b><br>Wintermorgen in Paris, 1897</p></div>`],
  ['CO25-TvStatus', 480, `<div style="display:grid;gap:16px;padding:16px 0">${Object.keys(STATES).map(k => bar(k, pic('winter.jpg'), false)).join('')}${bar('tv')}</div>`],
  ['CO28-Menu', 1440, `<div style="padding-bottom:16px">${AD.menu('Vault')}</div>`, 'admin'],
  ['CO29-TagPill', 480, `<div style="display:grid;gap:16px;padding:20px"><div class="tgs">${['Winter', 'Snow', 'Mountains', 'Skiing', 'Christmas', 'City', 'Woodblock'].map(t => AD.pill(t)).join('')}${AD.oth('Village')}</div><div class="chips"><button class="chip tg tg-1" aria-pressed="false">Winter · 52</button><button class="chip tg tg-2 few" aria-pressed="false"><span>Fog · 10 · <em>Few: 2 main</em></span></button><button class="chip tg tg-1" aria-pressed="true">Autumn · 28</button></div><div class="chips">${AD.pill('Winter', `<button class="icbtn" aria-label="Remove Winter">${AD.ic('remove')}</button>`)}<button class="chip add">${AD.ic('add')} Add a tag</button></div></div>`, 'admin'],
  ['CO30-Icons', 480, `<div style="display:flex;flex-wrap:wrap;gap:16px;padding:20px">${Object.keys(AD.ICON).map(n => `<button class="icbtn" aria-label="${n}" title="${n}">${AD.ic(n)}</button>`).join('')}<button class="btn sm">${AD.ic('add')}Add a slot</button><span class="muted done">${AD.ic('done')}Done</span></div>`, 'admin'],
];
(async () => {
  const b = await chromium.launch();
  for (const [name, w, body, extra] of C) {
    const dir = path.join(OUT, name), file = path.join(dir, 'preview.html'); fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(file, `<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${name}</title>\n<link rel="stylesheet" href="../../tokens/tokens.css"><link rel="stylesheet" href="../../tokens/wandbild-tokens.css"><link rel="stylesheet" href="../components.css">${extra ? `<link rel="stylesheet" href="../${extra}.css">` : ''}</head>\n<body class="wb">${body}</body></html>\n`);
    for (const theme of ['light', 'dark']) {
      const p = await b.newPage({ viewport: { width: w, height: 60 }, colorScheme: theme, deviceScaleFactor: w > 480 ? 1 : 2 });
      p.on('requestfailed', r => { console.log('missing', r.url()); process.exitCode = 1; });
      await p.goto('file://' + file); await p.evaluate(() => Promise.all([400, 600, 800].map(x => document.fonts.load(`${x} 16px 'Hanken Grotesk'`))));
      await p.screenshot({ path: path.join(dir, theme + '.png'), fullPage: true, animations: 'disabled' }); await p.close();
    }
  }
  await b.close(); console.log(C.length, 'components');
})();
