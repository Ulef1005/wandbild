// The click-through of Wandbild's design for the public site: the clickable wireframes and the admin app in colour,
// on one index page. Writes design/site/ and, in files.txt, every file the
// click-through loads; scripts/build_site.py copies exactly those to _site/design/ and writes start.html as the
// site's start page. Content is invented and every picture public domain, like all of design/.
// Usage: node design/sources/site/build.cjs <path to the playwright module>
const fs = require('fs'), path = require('path'), { spawnSync } = require('child_process');
if (!process.argv[2]) { console.error('Usage: node design/sources/site/build.cjs <path to the playwright module>'); process.exit(2); }
const { chromium } = require(path.resolve(process.argv[2]));
const D = path.resolve(__dirname, '../..'), OUT = path.join(D, 'site'), rel = f => path.relative(path.dirname(D), f).split(path.sep).join('/');

const ADMIN = [['Slot plan', '13-admin-slot-plan'], ['Vault', '14-admin-vault'], ['Picture', '15-admin-picture'], ['Displays', '16-admin-displays'], ['Templates', '17-admin-templates'], ['Plug-ins', '18-admin-plugins'], ['Sign in', '19-admin-sign-in'], ['Getting started', '22-admin-start'], ['People', '27-admin-people'], ['Settings', '30-admin-settings'], ['API access', '32-admin-api-access']];

// The admin menu: a colour screen where there is one, else the wireframe of that screen.
const GO = { Plan: '13-admin-slot-plan', Art: '14-admin-vault', Setup: '22-admin-start', Start: '22-admin-start', People: '27-admin-people', Settings: '30-admin-settings', 'API access': '32-admin-api-access', Look: '17-admin-templates', Data: '18-admin-plugins', Templates: '17-admin-templates', 'Plug-ins': '18-admin-plugins', 'Slot plan': '13-admin-slot-plan', Vault: '14-admin-vault',
  Displays: '16-admin-displays', Edit: '15-admin-picture', 'Back to the vault': '14-admin-vault' };
const WF = { 'Day types': 'wf07-day-types', Preview: 'wf09-preview', Import: 'wf15-art-import',
  Review: 'wf05-art-review', Selection: 'wf10-art-selection', Tags: 'wf12-tags', 'Art settings': 'wf08-art-settings',
  Relevance: 'wf02-relevance' };
const NAV = `// Links the menu of the admin frames AD01 to AD22 on the public site; scripts/build_site.py adds it to every admin frame.
(() => {
  const GO = ${JSON.stringify(GO)};
  const WF = ${JSON.stringify(WF)};
  const page = location.pathname.split('/').pop(), theme = page.startsWith('dark') ? 'dark' : 'light', wide = page.includes('-1440');
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  document.addEventListener('click', e => {
    const b = e.target.closest('button,a'); if (!b) return;
    const t = (b.textContent || '').trim();
    if (t === 'Edit' && !location.pathname.includes('14-admin-vault')) return;
    if (t === 'Start' && !b.closest('.ad-sub')) return; // a step's Start button on Getting started, not the Setup tab
    if (own(GO, t)) { e.preventDefault(); location.href = '../' + GO[t] + '/' + theme + (wide ? '-1440' : '') + '.html'; }
    else if (own(WF, t)) { e.preventDefault(); location.href = '../../site/wireframes.html#' + WF[t]; }
  });
  const a = document.createElement('a');
  a.href = '../../site/index.html'; a.textContent = 'All screens';
  a.style.cssText = 'position:fixed;right:12px;bottom:12px;z-index:9;background:#1E2233;color:#fff;padding:12px 14px;font:600 14px/1 sans-serif;text-decoration:none';
  document.body.append(a);
})();
`;

// The site's top bar, the same on every design page: the logo (the on-dark lockup in dark mode, except on the
// wireframes, which stay light) and the three parts.
const BAR = (up, cur, dark = true) => `<nav class="sitebar" aria-label="Site"><a class="home" href="${up}index.html"><picture>${dark ? `<source srcset="${up}design/logo/lockup-on-dark.svg" media="(prefers-color-scheme: dark)">` : ''}<img src="${up}design/logo/lockup.svg" alt="Wandbild, start page"></picture></a>
${[['Docs', 'docs/'], ['Design', 'design/site/index.html'], ['Wireframes', 'design/site/wireframes.html']].map(([t, h]) => `<a href="${up}${h}"${t === cur ? ' aria-current="page"' : ''}>${t}</a>`).join('')}</nav>`;
const BARCSS = `.sitebar{display:flex;align-items:center;gap:4px;flex-wrap:wrap;padding:8px 16px;border-bottom:1px solid var(--tw-border,#d8d0c0)}
.sitebar a{display:inline-flex;align-items:center;min-height:44px;padding:0 12px;color:inherit;text-decoration:none;font-weight:600}
.sitebar a[aria-current]{box-shadow:inset 0 -4px 0 currentColor}.sitebar .home{margin-right:auto;padding-left:0}.sitebar img{height:32px;display:block}
.sitebar a:focus-visible{outline:3px solid var(--tw-accent,#000)}`;

// The TV blocks for the block gallery: folder, name, what the preview shows, and the plug-in issues it is the target for.
const BLOCKS = [['CO13-WeekCalendar', 'Week calendar', 'default, with a free day', ''],
  ['CO14-Joke', 'Joke of the day', 'short, long', 'a short text block, the shape for <a href="https://github.com/Ulef1005/wandbild/issues/34">#34 word of the day</a>'],
  ['CO15-Weather', 'Weather, 3 days', 'default, picture missing', 'the shape for <a href="https://github.com/Ulef1005/wandbild/issues/33">#33 outdoor window</a>'],
  ['CO16-MountainWeather', 'Mountain weather', 'default', 'with Snow, the target for <a href="https://github.com/Ulef1005/wandbild/issues/35">#35 snow and ski weekend</a>'],
  ['CO17-Snow', 'Snow', 'default', 'with Mountain weather, the target for <a href="https://github.com/Ulef1005/wandbild/issues/35">#35 snow and ski weekend</a>'],
  ['CO18-Timetable', 'Timetable', 'a changed and a cancelled lesson, a second child, numbers instead of times', ''],
  ['CO19-Monstera', 'Monstera', 'fine, thirsty', 'one state with a picture'],
  ['CO20-Mini', 'Mini', 'not charging, charging', 'one line of state, the shape for <a href="https://github.com/Ulef1005/wandbild/issues/37">#37 house status line</a>'],
  ['CO21-BlockStates', 'Block states', 'too much (cut with "…"), old data, no data', 'what every block does when its data is long, old or missing'],
  ['CO22-Tomorrow', 'Tomorrow', 'five entries, two entries, too much, nothing on', ''],
  ['CO23-Birthday', 'Birthday', 'one, two, picture missing', ''],
  ['CO24-Bin', 'Bin', 'one, two, picture missing', ''],
  ['CO26-Today', 'Today', 'two entries, too much, nothing on, old weather', ''],
  ['CO27-Picture', 'Picture', 'landscape, portrait with its border trimmed, picture missing', '']];

const HEAD = (title, up, bar) => `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title}</title>
<link rel="stylesheet" href="${up}tokens/tokens.css"><link rel="stylesheet" href="${up}tokens/wandbild-tokens.css"><link rel="stylesheet" href="${up}components/components.css">
<style>body{margin:0;font-family:'Hanken Grotesk',system-ui,sans-serif;background:var(--tw-bg);color:var(--tw-text)}
main{max-width:1200px;margin:0 auto;padding:32px 20px 64px}header img{height:40px;display:block}
h1{font-size:34px;line-height:1.2;margin:16px 0 8px}h2{font-size:22px;margin:40px 0 8px}p{max-width:70ch;line-height:1.5}a{color:inherit}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:20px;margin-top:16px}
.card{display:flex;flex-direction:column;gap:6px;background:var(--tw-surface,#fff);padding:10px;border:1px solid var(--tw-border,#d8d0c0)}
.card>a{display:flex;flex-direction:column;gap:6px;text-decoration:none;min-height:44px}.card>a:focus-visible{outline:3px solid var(--tw-accent)}
.card img{width:100%;aspect-ratio:16/10;object-fit:cover;object-position:top;background:#eee}.card span{font-size:14px}
.card span a{display:inline-block;padding:12px 4px 4px}.bgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:20px;margin-top:16px;align-items:start}.bgrid img{aspect-ratio:auto;object-fit:contain}.bgrid .card span a{display:inline;padding:0}.big{font-size:20px;font-weight:600}.big a{display:inline-block;padding:10px 0}${BARCSS}</style></head><body>${bar}<main>`;

(async () => {
  fs.rmSync(OUT, { recursive: true, force: true }); fs.mkdirSync(path.join(OUT, 'thumbs'), { recursive: true });
  const loaded = new Set(['design/site/index.html', 'design/site/blocks.html', 'design/site/wireframes.html', 'design/site/nav.js', 'design/site/start.html']);

  // the clickable wireframes, from the same script as the review dummy
  const r = spawnSync('node', [path.join(D, 'sources/mockups/dummy/proto.cjs'), D, path.join(OUT, 'wireframes.html')], { encoding: 'utf8', timeout: 120000 });
  if (r.status !== 0) throw new Error('proto.cjs failed: ' + (r.stderr || r.stdout || String(r.error)));
  const wf = fs.readFileSync(path.join(OUT, 'wireframes.html'), 'utf8')
    .replace(/<html([^>]*)>/, (m, a) => /class=/.test(a) ? m.replace('class="', 'class="tw-light ') : `<html${a} class="tw-light">`)
    .replace(/<title>[^<]*<\/title>/, '<title>Wandbild admin app: clickable wireframes</title>')
    .replace(/<div class="banner">[^<]*<\/div>/, () => `<style>${BARCSS}</style>${BAR('../../', 'Wireframes', false)}<div class="banner">The admin app as clickable wireframes in black and white. Nothing is saved.</div>`);
  fs.writeFileSync(path.join(OUT, 'wireframes.html'), wf);
  fs.writeFileSync(path.join(OUT, 'nav.js'), NAV);

  // every frame the index links, with what it loads; one jpg thumbnail each, drawn from its png
  const frames = [...ADMIN.flatMap(([, d]) => ['light-1440', 'dark-1440', 'light', 'dark'].map(v => `screens/${d}/${v}.html`))];
  const thumbOf = f => 'thumbs/' + f.replace('screens/', '').replace(/\//g, '_').replace('.html', '.jpg');
  const b = await chromium.launch();
  try {
  const p = await b.newPage({ viewport: { width: 720, height: 450 } });
  for (const f of frames) {
    const abs = path.join(D, f); if (!fs.existsSync(abs)) throw new Error('missing frame ' + f);
    loaded.add('design/' + f);
    const html = fs.readFileSync(abs, 'utf8');
    for (const m of html.matchAll(/(?:href|src)="([^"#?]+)"|url\(['"]?([^'")]+)['"]?\)/g)) {
      const u = m[1] || m[2]; if (/^(https?:|data:)/.test(u)) continue;
      const t = path.resolve(path.dirname(abs), u); if (!fs.existsSync(t)) throw new Error(`${f} loads ${u}, which is missing`);
      loaded.add(rel(t));
    }
    if (!/\/(light|dark)\.html$/.test(f) && !/\/dark-1440\.html$/.test(f)) {
      await p.setContent(`<body style="margin:0"><img src="data:image/png;base64,${fs.readFileSync(abs.replace('.html', '.png')).toString('base64')}" style="width:720px;display:block"></body>`);
      const h = Math.min(450, Math.round(await p.$eval('img', i => i.getBoundingClientRect().height)));
      await p.screenshot({ path: path.join(OUT, thumbOf(f)), type: 'jpeg', quality: 78, clip: { x: 0, y: 0, width: 720, height: h } });
      loaded.add('design/site/' + thumbOf(f));
    }
  }
  // the blocks: their previews and what those load, one whole-picture thumb each
  for (const [d] of BLOCKS) {
    const f = `components/${d}/preview.html`, abs = path.join(D, f); if (!fs.existsSync(abs)) throw new Error('missing block ' + d);
    loaded.add('design/' + f);
    for (const m of fs.readFileSync(abs, 'utf8').matchAll(/(?:href|src)="([^"#?]+)"|url\(['"]?([^'")]+)['"]?\)/g)) {
      const u = m[1] || m[2]; if (/^(https?:|data:)/.test(u)) continue;
      const t = path.resolve(path.dirname(abs), u); if (!fs.existsSync(t)) throw new Error(`${f} loads ${u}, which is missing`);
      loaded.add(rel(t));
    }
    await p.setContent(`<body style="margin:0"><img src="data:image/png;base64,${fs.readFileSync(path.join(D, 'components', d, 'light.png')).toString('base64')}" style="width:720px;display:block"></body>`);
    const h = Math.round(await p.$eval('img', i => i.getBoundingClientRect().height));
    await p.setViewportSize({ width: 720, height: h });
    await p.screenshot({ path: path.join(OUT, `thumbs/block-${d}.jpg`), type: 'jpeg', quality: 78, clip: { x: 0, y: 0, width: 720, height: h } });
    loaded.add(`design/site/thumbs/block-${d}.jpg`);
  }
  } finally { await b.close(); }
  // the stylesheets the frames and pages load, with the fonts and pictures they load in turn
  for (const css of [...loaded].filter(f => f.endsWith('.css'))) {
    const abs = path.join(D, '..', css);
    for (const m of fs.readFileSync(abs, 'utf8').matchAll(/url\(['"]?([^'")]+)['"]?\)/g)) {
      if (/^(https?:|data:|#)/.test(m[1])) continue;
      const t = path.resolve(path.dirname(abs), m[1]); if (!fs.existsSync(t)) throw new Error(`${css} loads ${m[1]}, which is missing`);
      loaded.add(rel(t));
    }
  }
  ['tokens/tokens.css', 'tokens/wandbild-tokens.css', 'components/components.css', 'logo/lockup.svg'].forEach(f => loaded.add('design/' + f));

  const card = (href, thumb, title, note = '') => `<div class="card"><a href="${href}"><img loading="lazy" src="${thumb}" alt=""><b>${title}</b></a>${note ? `<span>${note}</span>` : ''}</div>`;
  fs.writeFileSync(path.join(OUT, 'index.html'), `${HEAD('Wandbild: how the app looks', '../', BAR('../../', 'Design'))}
<h1>How Wandbild looks</h1>
<p>Wandbild turns a frame TV into a wall that changes through the day: art, the day's plan for the family, what matters now. These are the approved designs, so you can click through the app before it is built. Everything is sample data: the people are invented and the artworks are in the public domain.</p>
<h2>Admin app: clickable wireframes</h2>
<p>All 20 admin screens in black and white, linked the way the app's menu links them. Click the menu, the buttons and the slots.</p>
<p class="big"><a href="wireframes.html">Open the clickable wireframes</a></p>
<h2>Admin app in colour</h2>
<p>The approved look for the admin screens, light and dark. The menu links the colour screens and opens the wireframe where no colour screen exists yet.</p>
<div class="grid">${ADMIN.map(([t, d]) => card(`../screens/${d}/light-1440.html`, thumbOf(`screens/${d}/light-1440.html`), t, `<a href="../screens/${d}/dark-1440.html">Dark</a> · <a href="../screens/${d}/light.html">Phone</a> · <a href="../screens/${d}/dark.html">Phone, dark</a>`)).join('\n')}</div>
<h2>TV blocks</h2>
<p>The pieces a TV screen is built from, each with sample data. A plug-in's data shows in one of these. <a href="blocks.html">See every block</a></p>
<h2>More</h2>
<p>The brand guide, the components and the design rules are in the repository's <code>design/</code> folder, starting at <code>design/BRAND.md</code>.</p>
</main></body></html>
`);

  // the site's start page; build_site.py writes it to _site/index.html, beside docs/ and design/
  // the block gallery: every approved TV block, the target picture for a plug-in author
  fs.writeFileSync(path.join(OUT, 'blocks.html'), `${HEAD('Wandbild: TV blocks', '../', BAR('../../', 'Design'))}
<h1>TV blocks</h1>
<p>A Wandbild TV screen is built from blocks. A plug-in fetches data, and its data shows in a block. These are the approved blocks, each with sample data and the states it has to handle. The TV speaks German, so the blocks do too. If you build a plug-in, find the block it fills here: that is what your data should look like on the wall. The <a href="../../docs/developer/add-a-plugin/">plug-in guide</a> says how to build one.</p>
<p>Every block also handles too much data, old data and no data the same way: see Block states.</p>
<div class="bgrid">${BLOCKS.map(([d, t, st, fit]) => `<div class="card"><a href="../components/${d}/preview.html"><img loading="lazy" src="thumbs/block-${d}.jpg" alt="${t}, sample data"><b>${d.slice(0, 4)} ${t}</b></a><span>Shows: ${st}.${fit ? `<br>${fit[0].toUpperCase() + fit.slice(1)}.` : ''}</span></div>`).join('\n')}</div>
</main></body></html>
`);

  fs.writeFileSync(path.join(OUT, 'start.html'), `${HEAD('Wandbild', 'design/', BAR('', ''))}
<h1>Wandbild</h1>
<p>A frame TV becomes a wall that changes through the day: art, the day's plan for the family, what matters now. Self-hosted, open source.</p>
<div class="grid">
<div class="card"><a href="docs/"><b class="big">Documentation</b><span>Install, set up and use Wandbild.</span></a></div>
<div class="card"><a href="design/site/index.html"><b class="big">How Wandbild looks</b><span>Click through the approved design of the admin app.</span></a></div>
</div>
</main></body></html>
`);
  // the start page loads the same three stylesheets as the index, and the logo
  const list = [...loaded].sort();
  for (const f of list) if (!f.startsWith('design/') || !fs.existsSync(path.join(D, '..', f))) throw new Error('bad path in the file list: ' + f);
  fs.writeFileSync(path.join(OUT, 'files.txt'), list.join('\n') + '\n');
  console.log(`design/site: ${frames.length} frames, ${list.length} files listed`);
})().catch(e => { console.error(e); process.exitCode = 1; });
