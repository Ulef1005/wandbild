// Writes every file in design/logo/ and design/app-icon/ from one drawing, the mark "Hanging cords".
// Usage: node build.cjs <path to the playwright module> [output folder, default design/]. The word comes from wordmark.json (wordmark.py).
const fs = require('fs'), path = require('path');
const { chromium } = require(process.argv[2]);
const OUT = path.resolve(process.argv[3] || path.join(__dirname, '../..')), W = JSON.parse(fs.readFileSync(path.join(__dirname, 'wordmark.json')));
const C = { ochre: '#e6ac4f', green: '#2f6b52', terra: '#a9503a', navy: '#2e3a5c', ink: '#1e2233', cream: '#fcf7ec', dark: '#161925' };
for (const d of ['logo', 'app-icon']) fs.mkdirSync(path.join(OUT, d), { recursive: true });
const draw = (cord, pic, small) => `<path d="M16 4L80 56M80 4L16 56" stroke="${cord}" stroke-width="${small ? 13 : 10}" fill="none"/><path d="M6 50H90V94H6Z" fill="${pic}"/>`;
const doc = (w, h, inner) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}">${inner}</svg>\n`;
const V = { '': [C.ink, C.ochre], '-on-dark': [C.cream, C.ochre], '-mono-ink': [C.ink, C.ink], '-mono-cream': [C.cream, C.cream] };
const put = (f, s) => fs.writeFileSync(path.join(OUT, f), s);
const k = 0.64, lw = +(96 + 24 + W.w * k).toFixed(1); // gap = a quarter of the mark; the word stands on the picture's lower edge
for (const [n, [c, p]] of Object.entries(V)) {
  put(`logo/mark${n}.svg`, doc(96, 96, draw(c, p)));
  put(`logo/mark-small${n}.svg`, doc(96, 96, draw(c, p, true)));
  put(`logo/lockup${n}.svg`, doc(lw, 96, draw(c, p) + `<path transform="translate(114 94) scale(${k})" d="${W.d}" fill="${c}"/>`));
}
const tile = (s, bg, [c, p], m = .62) => `<rect width="100" height="100" fill="${bg}"/><g transform="translate(${50 - 50 * m} ${50 - 50 * m - .6}) scale(${m * 100 / 96})">${draw(c, p)}</g>`;
put('app-icon/app-icon.svg', doc(100, 100, tile(100, C.cream, V[''])));
put('app-icon/favicon.svg', doc(96, 96, `<style>.c{stroke:${C.ink}}@media(prefers-color-scheme:dark){.c{stroke:${C.cream}}}</style>` + draw(C.ink, C.ochre, true).replace(`stroke="${C.ink}"`, 'class="c"')));
const splash = (bg, v) => `<rect width="1170" height="2532" fill="${bg}"/><g transform="translate(${585 - lw * .9} 1180) scale(1.8)">${fs.readFileSync(path.join(OUT, `logo/lockup${v}.svg`), 'utf8').replace(/<\/?svg[^>]*>/g, '')}</g>`;
(async () => {
  const b = await chromium.launch();
  const shot = async (f, svg, w, h = w) => { const p = await b.newPage({ viewport: { width: w, height: h } }); await p.setContent(`<style>body{margin:0}svg{display:block;width:${w}px;height:${h}px}</style>${svg}`); await p.screenshot({ path: path.join(OUT, 'app-icon', f), omitBackground: true }); await p.close(); };
  const icon = fs.readFileSync(path.join(OUT, 'app-icon/app-icon.svg'), 'utf8');
  for (const s of [120, 152, 167, 180, 192, 512, 1024]) await shot(`icon-${s}.png`, icon, s);
  await shot('icon-512-maskable.png', doc(100, 100, tile(100, C.cream, V[''], .56)), 512);
  await shot('favicon-32.png', fs.readFileSync(path.join(OUT, 'logo/mark-small.svg'), 'utf8'), 32);
  await shot('splash-light.png', doc(1170, 2532, splash(C.cream, '')), 1170, 2532);
  await shot('splash-dark.png', doc(1170, 2532, splash(C.dark, '-on-dark')), 1170, 2532);
  await b.close();
})();
