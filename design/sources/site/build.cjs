// The click-through of Wandbild's design for the public site: the clickable wireframes, the admin app in colour,
// the preview pane and the TV screens, on one index page. Writes design/site/ and, in files.txt, every file the
// click-through loads; scripts/build_site.py copies exactly those to _site/design/ and writes start.html as the
// site's start page. Content is invented and every picture public domain, like all of design/.
// Usage: node design/sources/site/build.cjs <path to the playwright module>
const fs = require('fs'), path = require('path'), { spawnSync } = require('child_process');
if (!process.argv[2]) { console.error('Usage: node design/sources/site/build.cjs <path to the playwright module>'); process.exit(2); }
const { chromium } = require(path.resolve(process.argv[2]));
const D = path.resolve(__dirname, '../..'), OUT = path.join(D, 'site'), rel = f => path.relative(path.dirname(D), f).split(path.sep).join('/');

const ADMIN = [['Slot plan', '13-admin-slot-plan'], ['Vault', '14-admin-vault'], ['Picture', '15-admin-picture'], ['Displays', '16-admin-displays'], ['Templates', '17-admin-templates'], ['Plug-ins', '18-admin-plugins']];
const PANE = [['03-preview-pane', 'Now and next'], ['04-preview-pane-3h', 'The next 3 hours'], ['05-preview-pane-24h', 'The next 24 hours'],
  ['10-preview-pane-mismatch', 'The TV shows something else'], ['11-preview-pane-normal-tv', 'Normal TV is on'], ['06-preview-pane-loading', 'Loading'],
  ['07-preview-pane-error', 'The TV does not answer']];
const TV = [['12-school-morning-wall', 'light-1920.html', 'School morning', 'an artwork beside the day'],
  ['12-school-morning-wall', 'light-1920-poster.html', 'School morning', 'with a poster'], ['12-school-morning-wall', 'light-1920-full.html', 'School morning', 'a full day'],
  ['09-evening', 'light-1920-evening.html', 'Evening before a school day', ''], ['09-evening', 'light-1920-calm.html', 'An ordinary evening', ''],
  ['08-block-examples', 'light-1920-weekend.html', 'Weekend', 'made of blocks'], ['08-block-examples', 'light-1920-afternoon.html', 'Afternoon', 'made of blocks'],
  ...['vermeer', 'wave', 'rembrandt', 'cypress', 'twilight', 'drawing'].map(n => ['01-art-only', `light-1920-${n}.html`, 'Art only', n === 'drawing' ? 'a sample drawing, as a child would make it' : ''])];

// The admin menu: a colour screen where there is one, else the wireframe of that screen.
const GO = { Plan: '13-admin-slot-plan', Art: '14-admin-vault', Setup: '16-admin-displays', Look: '17-admin-templates', Data: '18-admin-plugins', Templates: '17-admin-templates', 'Plug-ins': '18-admin-plugins', 'Slot plan': '13-admin-slot-plan', Vault: '14-admin-vault',
  Displays: '16-admin-displays', Edit: '15-admin-picture', 'Back to the vault': '14-admin-vault' };
const WF = { 'Day types': 'wf07-day-types', Preview: 'wf09-preview', Import: 'wf15-art-import',
  Review: 'wf05-art-review', Selection: 'wf10-art-selection', Tags: 'wf12-tags', 'Art settings': 'wf08-art-settings',
  Relevance: 'wf02-relevance', People: 'wf16-people', Settings: 'wf14-settings', 'Getting started': 'wf19-start' };
const NAV = `// Links the menu of the admin frames AD01 to AD06 on the public site; scripts/build_site.py adds it to every admin frame.
(() => {
  const GO = ${JSON.stringify(GO)};
  const WF = ${JSON.stringify(WF)};
  const page = location.pathname.split('/').pop(), theme = page.startsWith('dark') ? 'dark' : 'light', wide = page.includes('-1440');
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  document.addEventListener('click', e => {
    const b = e.target.closest('button,a'); if (!b) return;
    const t = (b.textContent || '').trim();
    if (t === 'Edit' && !location.pathname.includes('14-admin-vault')) return;
    if (own(GO, t)) { e.preventDefault(); location.href = '../' + GO[t] + '/' + theme + (wide ? '-1440' : '') + '.html'; }
    else if (own(WF, t)) { e.preventDefault(); location.href = '../../site/wireframes.html#' + WF[t]; }
  });
  const a = document.createElement('a');
  a.href = '../../site/index.html'; a.textContent = 'All screens';
  a.style.cssText = 'position:fixed;right:12px;bottom:12px;z-index:9;background:#1E2233;color:#fff;padding:12px 14px;font:600 14px/1 sans-serif;text-decoration:none';
  document.body.append(a);
})();
`;

const HEAD = (title, up) => `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title}</title>
<link rel="stylesheet" href="${up}tokens/tokens.css"><link rel="stylesheet" href="${up}tokens/wandbild-tokens.css"><link rel="stylesheet" href="${up}components/components.css">
<style>body{margin:0;font-family:'Hanken Grotesk',system-ui,sans-serif;background:var(--tw-bg);color:var(--tw-text)}
main{max-width:1200px;margin:0 auto;padding:32px 20px 64px}header img{height:40px;display:block}
h1{font-size:34px;line-height:1.2;margin:16px 0 8px}h2{font-size:22px;margin:40px 0 8px}p{max-width:70ch;line-height:1.5}a{color:inherit}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:20px;margin-top:16px}
.card{display:flex;flex-direction:column;gap:6px;background:var(--tw-surface,#fff);padding:10px;border:1px solid var(--tw-border,#d8d0c0)}
.card>a{display:flex;flex-direction:column;gap:6px;text-decoration:none;min-height:44px}.card>a:focus-visible{outline:3px solid var(--tw-accent)}
.card img{width:100%;aspect-ratio:16/10;object-fit:cover;object-position:top;background:#eee}.card span{font-size:14px}
.card span a{display:inline-block;padding:12px 4px 4px}.big{font-size:20px;font-weight:600}.big a{display:inline-block;padding:10px 0}</style></head><body><main>`;

(async () => {
  fs.rmSync(OUT, { recursive: true, force: true }); fs.mkdirSync(path.join(OUT, 'thumbs'), { recursive: true });
  const loaded = new Set(['design/site/index.html', 'design/site/wireframes.html', 'design/site/nav.js', 'design/site/start.html']);

  // the clickable wireframes, from the same script as the review dummy
  const r = spawnSync('node', [path.join(D, 'sources/mockups/dummy/proto.cjs'), D, path.join(OUT, 'wireframes.html')], { encoding: 'utf8', timeout: 120000 });
  if (r.status !== 0) throw new Error('proto.cjs failed: ' + (r.stderr || r.stdout || String(r.error)));
  const wf = fs.readFileSync(path.join(OUT, 'wireframes.html'), 'utf8')
    .replace(/<title>[^<]*<\/title>/, '<title>Wandbild admin app: clickable wireframes</title>')
    .replace(/<div class="banner">[^<]*<\/div>/, '<div class="banner">Wandbild admin app, clickable wireframes in black and white. Nothing is saved. <a href="index.html" style="color:#fff">All screens</a></div>');
  fs.writeFileSync(path.join(OUT, 'wireframes.html'), wf);
  fs.writeFileSync(path.join(OUT, 'nav.js'), NAV);

  // every frame the index links, with what it loads; one jpg thumbnail each, drawn from its png
  const frames = [...ADMIN.flatMap(([, d]) => ['light-1440', 'dark-1440', 'light', 'dark'].map(v => `screens/${d}/${v}.html`)),
    ...PANE.map(([d]) => `screens/${d}/light-1440.html`), ...TV.map(([d, f]) => `screens/${d}/${f}`)];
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
  fs.writeFileSync(path.join(OUT, 'index.html'), `${HEAD('Wandbild: how the app looks', '../')}
<header><a href="../../index.html"><img src="../logo/lockup.svg" alt="Wandbild, back to the start page"></a></header>
<h1>How Wandbild looks</h1>
<p>Wandbild turns a frame TV into a wall that changes through the day: art, the day's plan for the family, what matters now. These are the approved designs, so you can click through the app before it is built. Everything is sample data: the people are invented, the artworks are in the public domain, and the drawing was made for Wandbild.</p>
<h2>Admin app: clickable wireframes</h2>
<p>All 20 admin screens in black and white, linked the way the app's menu links them. Click the menu, the buttons and the slots.</p>
<p class="big"><a href="wireframes.html">Open the clickable wireframes</a></p>
<h2>Admin app in colour</h2>
<p>The approved look for the admin screens, light and dark. The menu links the colour screens and opens the wireframe where no colour screen exists yet.</p>
<div class="grid">${ADMIN.map(([t, d]) => card(`../screens/${d}/light-1440.html`, thumbOf(`screens/${d}/light-1440.html`), t, `<a href="../screens/${d}/dark-1440.html">Dark</a> · <a href="../screens/${d}/light.html">Phone</a> · <a href="../screens/${d}/dark.html">Phone, dark</a>`)).join('\n')}</div>
<h2>The preview pane</h2>
<p>What the TV shows now and what comes next, with the TV's status on top.</p>
<div class="grid">${PANE.map(([d, t]) => card(`../screens/${d}/light-1440.html`, thumbOf(`screens/${d}/light-1440.html`), t)).join('\n')}</div>
<h2>On the TV</h2>
<p>A TV screen is 1920 × 1080. Open one and zoom out to see it whole.</p>
<div class="grid">${TV.map(([d, f, t, n]) => card(`../screens/${d}/${f}`, thumbOf(`screens/${d}/${f}`), t, n)).join('\n')}</div>
<h2>More</h2>
<p>The brand guide, the components and the design rules are in the repository's <code>design/</code> folder, starting at <code>design/BRAND.md</code>.</p>
</main></body></html>
`);

  // the site's start page; build_site.py writes it to _site/index.html, beside docs/ and design/
  fs.writeFileSync(path.join(OUT, 'start.html'), `${HEAD('Wandbild', 'design/')}
<header><img src="design/logo/lockup.svg" alt="Wandbild"></header>
<h1>Wandbild</h1>
<p>A frame TV becomes a wall that changes through the day: art, the day's plan for the family, what matters now. Self-hosted, open source.</p>
<div class="grid">
<div class="card"><a href="docs/"><b class="big">Documentation</b><span>Install, set up and use Wandbild.</span></a></div>
<div class="card"><a href="design/site/index.html"><b class="big">How Wandbild looks</b><span>Click through the approved design of the admin app and the TV screens.</span></a></div>
</div>
</main></body></html>
`);
  // the start page loads the same three stylesheets as the index, and the logo
  const list = [...loaded].sort();
  for (const f of list) if (!f.startsWith('design/') || !fs.existsSync(path.join(D, '..', f))) throw new Error('bad path in the file list: ' + f);
  fs.writeFileSync(path.join(OUT, 'files.txt'), list.join('\n') + '\n');
  console.log(`design/site: ${frames.length} frames, ${list.length} files listed`);
})().catch(e => { console.error(e); process.exitCode = 1; });
