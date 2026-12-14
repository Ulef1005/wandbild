// The one source of Wandbild's app tokens: writes wandbild-tokens.css and wandbild-tokens.json, and checks every text pair.
const fs = require('fs'), path = require('path');
const both = { // a wall is paint: the same in light and dark
  '--wb-early': '#E6AC4F', '--wb-on-early': '#1E2233', '--wb-day': '#2F6B52', '--wb-on-day': '#FCF7EC',
  '--wb-afternoon': '#A9503A', '--wb-on-afternoon': '#FCF7EC', '--wb-evening': '#2E3A5C', '--wb-on-evening': '#FCF7EC',
  '--wb-night': '#0C0E16', '--wb-on-night': '#FCF7EC', '--wb-mount': '#FCF7EC', '--wb-on-mount': '#1E2233',
  '--wb-child-1': '#7A3B57', '--wb-child-2': '#1F5C70', '--wb-on-child': '#FCF7EC' };
// A person's colour on the TV (#321): eleven fields for cream text, each apart from the walls and from one another. Plum and Teal are the two child tokens' values.
const person = { '--wb-person-plum': '#7A3B57', '--wb-person-raspberry': '#B52B78', '--wb-person-magenta': '#A040A8', '--wb-person-violet': '#5F3DA8', '--wb-person-blue': '#1D66B5', '--wb-person-turquoise': '#00788F', '--wb-person-teal': '#1F5C70', '--wb-person-leaf': '#4A7A1C', '--wb-person-mustard': '#8A6200', '--wb-person-brown': '#6B4428', '--wb-person-stone': '#6E6862' };
Object.assign(both, person);
// Admin app (#108): a kind tints its vault card, a tag palette colours the tag pills (CO29). Ink text on each, both themes.
const kindL = { '--wb-kind-artwork': '#F3E4E6', '--wb-kind-poster': '#E4E9F1', '--wb-kind-photo': '#E9E5F2', '--wb-kind-drawing': '#E2EFEA', '--wb-tag-1': '#F5D9A8', '--wb-tag-2': '#C3DDF0', '--wb-tag-3': '#CDE5C4', '--wb-tag-4': '#F4C9B4', '--wb-tag-5': '#EBC6DA', '--wb-tag-6': '#D9D0F0', '--wb-tag-7': '#E3E0DA', '--wb-tag-8': '#F1E9D8' };
const kindD = { '--wb-kind-artwork': '#40292F', '--wb-kind-poster': '#26324A', '--wb-kind-photo': '#342D47', '--wb-kind-drawing': '#223B33', '--wb-tag-1': '#6B4E1A', '--wb-tag-2': '#1E4A66', '--wb-tag-3': '#2C5530', '--wb-tag-4': '#6B3826', '--wb-tag-5': '#5E2C47', '--wb-tag-6': '#45396E', '--wb-tag-7': '#47433C', '--wb-tag-8': '#3A3527' };
const L = { '--tw-bg': '#FCF7EC', '--tw-surface': '#FFFFFF', '--tw-surface-2': '#F1E9D8', '--tw-divider': '#DDD3BF', '--tw-divider-strong': '#857D6C',
  '--tw-text': '#1E2233', '--tw-text-2': '#3A3F52', '--tw-text-muted': '#5A5D6E', '--tw-text-faint': '#5A5D6E',
  '--tw-accent': '#1E2233', '--tw-accent-soft': '#E6DFD0', '--tw-accent-text': '#1E2233', '--tw-on-accent': '#FCF7EC',
  '--tw-success': '#1E2233', '--tw-success-soft': '#F1E9D8', '--tw-warning': '#1E2233', '--tw-warning-soft': '#F1E9D8',
  '--tw-danger': '#A8123A', '--tw-danger-soft': '#FBE3E6', '--tw-info': '#1E2233', '--tw-info-soft': '#F1E9D8', '--tw-scrim': 'rgba(12, 14, 22, 0.45)',
  '--tw-viz-ac': '#1E2233', '--tw-viz-py': '#857D6C', '--tw-viz-n1': '#DDD3BF', '--tw-viz-n2': '#5A5D6E', ...both, ...kindL };
const D = { '--tw-bg': '#161925', '--tw-surface': '#1F2333', '--tw-surface-2': '#2A2F42', '--tw-divider': '#383E54', '--tw-divider-strong': '#7E859C',
  '--tw-text': '#FCF7EC', '--tw-text-2': '#DAD6CF', '--tw-text-muted': '#ABAEBC', '--tw-text-faint': '#ABAEBC',
  '--tw-accent': '#FCF7EC', '--tw-accent-soft': '#383E54', '--tw-accent-text': '#FCF7EC', '--tw-on-accent': '#161925',
  '--tw-success': '#FCF7EC', '--tw-success-soft': '#2A2F42', '--tw-warning': '#FCF7EC', '--tw-warning-soft': '#2A2F42',
  '--tw-danger': '#FF96A8', '--tw-danger-soft': '#4A1C2A', '--tw-info': '#FCF7EC', '--tw-info-soft': '#2A2F42', '--tw-scrim': 'rgba(0, 0, 0, 0.60)',
  '--tw-viz-ac': '#FCF7EC', '--tw-viz-py': '#7E859C', '--tw-viz-n1': '#383E54', '--tw-viz-n2': '#ABAEBC', ...both, ...kindD };
const fixed = { '--tw-font': "'Hanken Grotesk', -apple-system, system-ui, sans-serif", '--tw-mono': 'var(--tw-font)',
  '--wb-tv-label': '36px', '--wb-tv-text': '40px', '--wb-tv-name': '68px', '--wb-tv-title': '76px', '--wb-tv-time': '250px' };
const refs = { '--tw-sheet-bg': 'var(--tw-bg)', '--tw-toast-bg': 'var(--tw-text)', '--tw-toast-fg': 'var(--tw-bg)', '--tw-focus-color': 'var(--tw-accent)' };
const rows = (o, n) => Object.entries(o).map(([k, v]) => `${' '.repeat(n)}${k}: ${v};`).join('\n');
const css = `/* Wandbild token layer, loaded after the pinned base copy tokens.css. Written by design/sources/tokens/tokens.cjs
   together with wandbild-tokens.json; never edited by hand. Names starting with --wb- are Wandbild's own: the wall of
   each slot, the picture mount, the two children, the colours a person can have and the TV type sizes (for a 1920 x 1080 page). */

:root {
${rows({ ...L, ...refs }, 2)}

  /* The same in both themes */
${rows(fixed, 2)}
}

@media (prefers-color-scheme: dark) {
  :root:not(.tw-light) {
${rows({ ...D, ...refs }, 4)}
  }
}

.tw-dark {
${rows({ ...D, ...refs }, 2)}
}

.tw-light {
${rows({ ...L, ...refs }, 2)}
}
`;
const lum = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0);
const cr = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
const pairs = [];
for (const g of ['bg', 'surface', 'surface-2']) for (const t of ['text', 'text-2', 'text-muted', 'danger']) pairs.push([`--tw-${t}`, `--tw-${g}`, 4.5]);
pairs.push(['--tw-on-accent', '--tw-accent', 4.5], ['--tw-accent-text', '--tw-accent-soft', 4.5], ['--tw-danger', '--tw-danger-soft', 4.5], ['--tw-divider-strong', '--tw-bg', 3], ['--wb-on-mount', '--wb-mount', 4.5], ['--wb-child-1', '--wb-mount', 4.5], ['--wb-child-2', '--wb-mount', 4.5], ['--wb-on-child', '--wb-child-1', 4.5], ['--wb-on-child', '--wb-child-2', 4.5]);
for (const k of Object.keys(kindL)) pairs.push(['--tw-text', k, 4.5]);
for (const k of Object.keys(person)) pairs.push(['--wb-on-child', k, 4.5]);
for (const s of ['early', 'day', 'afternoon', 'evening', 'night']) pairs.push([`--wb-on-${s}`, `--wb-${s}`, 4.5]);
const contrast = {}; let bad = 0;
for (const [n, t] of [['light', L], ['dark', D]]) contrast[n] = pairs.map(([a, b, min]) => { const r = cr(t[a], t[b]); if (r < min) { bad++; console.log('FAIL', n, a, 'on', b, r.toFixed(2)); } return [a, b, +(Math.floor(r * 10) / 10).toFixed(1)]; });
module.exports = { L, D, contrast, write(dir) { fs.writeFileSync(path.join(dir, 'wandbild-tokens.css'), css); fs.writeFileSync(path.join(dir, 'wandbild-tokens.json'), JSON.stringify({ app: 'wandbild', note: 'Colour roles per theme, with the contrast of every text pair. Written with wandbild-tokens.css by design/sources/tokens/tokens.cjs; kept in step by tests/test_app_tokens.py.', themes: { light: L, dark: D }, contrast }, null, 2) + '\n'); } };
if (require.main === module) { module.exports.write(path.resolve(process.argv[2])); console.log(`${pairs.length * 2} pairs, ${bad} failing`); process.exit(bad ? 1 : 0); }
