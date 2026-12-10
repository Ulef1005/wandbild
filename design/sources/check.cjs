// Rebuilds every approved file from its source in a copy of design/ and compares it with the committed one:
// text files byte for byte, pictures within 0.1 % of their pixels. Nothing in design/ is written.
// Usage: node design/sources/check.cjs <path to the playwright module>
const fs = require('fs'), os = require('os'), path = require('path'), { spawnSync } = require('child_process');
if (!process.argv[2]) { console.error('Usage: node design/sources/check.cjs <path to the playwright module>'); process.exit(2); }
const PW = path.resolve(process.argv[2]), { chromium } = require(PW), DESIGN = path.resolve(__dirname, '..');
const MADE = ['logo', 'app-icon', 'tokens', 'components', 'screens', 'mockups', 'site'];
const files = d => fs.readdirSync(d, { withFileTypes: true }).flatMap(e => e.isDirectory() ? files(path.join(d, e.name)) : [path.join(d, e.name)]);
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'wandbild-design-')), copy = path.join(tmp, 'design');
let b;
(async () => {
  const bad = [];
  fs.cpSync(DESIGN, copy, { recursive: true });
  // Remove what the scripts write, so a file they no longer write is found too. What they do not write stays.
  const written = files(copy).filter(f => MADE.includes(path.relative(copy, f).split(path.sep)[0]) && (/\.(png|svg|html)$/.test(f) || /wandbild-tokens\.(css|json)$/.test(f) || /^site[\\/](nav\.js|files\.txt|thumbs[\\/][^\\/]+\.jpg)$/.test(path.relative(copy, f))));
  written.forEach(f => fs.unlinkSync(f));
  for (const [s, ...a] of [['logo/build.cjs', PW], ['tokens/tokens.cjs', path.join(copy, 'tokens')], ['components/build.cjs', PW], ['blocks/build.cjs', PW], ['morning/build.cjs', PW], ['screens/build.cjs', PW], ['mockups/build.cjs', PW], ['admin/build.cjs', PW], ['site/build.cjs', PW]]) {
    const r = spawnSync('node', [path.join(copy, 'sources', s), ...a], { encoding: 'utf8', timeout: 600000 });
    if (r.status !== 0) bad.push(`${s} failed: ${(r.stderr || r.stdout || String(r.error)).slice(-1500)}`);
  }
  b = await chromium.launch(); const p = await b.newPage();
  const uri = f => `data:image/${f.endsWith('.jpg') ? 'jpeg' : 'png'};base64,` + fs.readFileSync(f).toString('base64');
  for (const f of written) {
    const n = path.relative(copy, f), o = path.join(DESIGN, n);
    if (!fs.existsSync(f)) { bad.push(`${n}: no script writes it`); continue; }
    if (!fs.existsSync(o)) { bad.push(`${n}: not in design/`); continue; }
    if (fs.readFileSync(f).equals(fs.readFileSync(o))) continue;
    if (!/\.(png|jpg)$/.test(f)) { bad.push(`${n}: differs from its source`); continue; }
    const share = await p.evaluate(async uris => {
      const [x, y] = await Promise.all(uris.map(async u => { const i = new Image(); i.src = u; await i.decode(); const c = document.createElement('canvas'); c.width = i.width; c.height = i.height; const g = c.getContext('2d'); g.drawImage(i, 0, 0); return g.getImageData(0, 0, i.width, i.height); }));
      if (x.width !== y.width || x.height !== y.height) return 1;
      let d = 0; for (let i = 0; i < x.data.length; i += 4) if ([0, 1, 2, 3].some(k => Math.abs(x.data[i + k] - y.data[i + k]) > 2)) d++;
      return d / (x.width * x.height); }, [uri(f), uri(o)]);
    if (share > .001) bad.push(`${n}: ${(share * 100).toFixed(2)} % of the pixels differ`);
  }
  const extra = files(copy).filter(f => !fs.existsSync(path.join(DESIGN, path.relative(copy, f)))).map(f => path.relative(copy, f) + ': written, but not in design/');
  bad.push(...extra);
  console.log(bad.join('\n') || `${written.length} files match their sources`); process.exitCode = bad.length ? 1 : 0;
})().catch(e => { console.error(e); process.exitCode = 1; })
  .finally(async () => { try { await b?.close(); } finally { fs.rmSync(tmp, { recursive: true, force: true }); } });
