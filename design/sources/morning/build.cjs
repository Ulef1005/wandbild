// Writes the school morning S7 (design/screens/12-school-morning-wall/): an artwork with its sign, a poster without one, and a full day.
// The picture's trim and mat colour come from the mat rule (screens/mat.cjs); the frame takes the mat colour. Checks text size, edges
// and that no time or mark touches its subject. Content is invented; the pictures are public domain (blocks/pics, screens/pics).
// Usage: node design/sources/morning/build.cjs <path to the playwright module>
if (!process.argv[2]) { console.error('Usage: node design/sources/morning/build.cjs <path to the playwright module>'); process.exit(2); }
const fs = require('fs'), path = require('path'), { pathToFileURL } = require('url'), { chromium } = require(path.resolve(process.argv[2])), mat = require('../screens/mat.cjs');
const DESIGN = path.resolve(__dirname, '../..'), OUT = path.join(DESIGN, 'screens/12-school-morning-wall'), R = '../../';
// A poster has no sign; an artwork has its museum line.
const PICS = { rain: ['sources/blocks/pics/rain.jpg', null], winter: ['sources/screens/pics/winter.jpg', ['Camille Pissarro', 'Wintermorgen in Paris', '1897', 'Öl auf Leinwand']],
  vermeer: ['sources/screens/pics/vermeer.jpg', ['Johannes Vermeer', 'Junge Frau mit Wasserkanne', 'um 1662', 'Öl auf Leinwand']] };
const doc = body => `<!doctype html>\n<html lang="de"><head><meta charset="utf-8"><title>Wandbild</title><meta name="frame-size" content="1920 1080"><link rel="stylesheet" href="${R}tokens/tokens.css"><link rel="stylesheet" href="${R}tokens/wandbild-tokens.css"><link rel="stylesheet" href="${R}components/components.css"><link rel="stylesheet" href="${R}components/morning.css"></head><body style="margin:0;background:#fff">${body}</body></html>\n`;
const M = {};
// The picture fills the left 1280 x 1080: 72 px of wall at the sides, 60 px top and bottom, 130 px more under it for an artwork's sign.
const art = k => { const m = M[k], lab = PICS[k][1], q = m.w / m.h, bh = 1080 - 120 - (lab ? 130 : 0) - 68, bw = 1280 - 144 - 68;
  let w = bw, h = w / q; if (h > bh) { h = bh; w = h * q; } w = Math.round(w); h = Math.round(h);
  const [t, r, b, l] = m.trim, W = w / (1 - l - r), H = h / (1 - t - b);
  return `<div class="sm-art"><div class="sm-frame" style="width:${w}px;height:${h}px;--fc:${m.mat};--dk:${m.darkEdge};--lt:${m.lightEdge}"><div class="in"><img src="${R}${PICS[k][0]}" alt="" style="width:${W.toFixed(1)}px;height:${H.toFixed(1)}px;left:${(-l * W).toFixed(1)}px;top:${(-t * H).toFixed(1)}px"></div></div>`
    + (lab ? `<div class="sm-sign"><p><b>${lab[0]}</b></p><p><i>${lab[1]}</i>, ${lab[2]}, ${lab[3]}</p></div>` : '') + '</div>'; };
const kid = (n, end, ls, bring) => `<section class="sm-kid"><h2>${n}<span>aus um ${end}</span></h2><ul>${ls.map(([t, s, x]) => `<li class="${x || ''}"><time>${t}</time><span>${s}</span>${x ? `<em>${x === 'new' ? 'anders' : 'entfällt'}</em>` : ''}</li>`).join('')}</ul>${bring ? `<p class="bring">${bring}</p>` : ''}</section>`;
const info = (date, wx, es, kids, dense) => `<div class="sm-info${dense ? ' dense' : ''}"><h1>Heute<span>${date}</span></h1><div><p class="wx">${wx}</p><ul class="ev">${es.map(([t, x]) => `<li><time>${t}</time><span>${x}</span></li>`).join('')}</ul></div>${kids.join('')}</div>`;
const MIA = kid('Mia', '13:10', [['8:00', 'Mathematik'], ['8:55', 'Deutsch'], ['9:50', 'Englisch', 'new'], ['10:55', 'Bewegung & Sport'], ['11:50', 'Biologie']], 'Turnsachen + Fußballschuhe');
const JONAS = kid('Jonas', '11:45', [['8:00', 'Gesamtunterricht'], ['10:00', 'Musik'], ['10:55', 'Schwimmen']], 'Schwimmsachen');
const WED = ['Mittwoch, 9. Dezember', '−2° bis 3°, Schnee ab 14 Uhr', [['15:30', 'Zahnarzt Jonas'], ['18:00', 'Elternabend']]];
const FRAMES = () => ({
  'light-1920': `<div class="sm">${art('winter')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-poster': `<div class="sm">${art('rain')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-full': `<div class="sm">${art('vermeer')}${info(...WED, [kid('Mia', '15:30', [['8:00', 'Mathematik'], ['8:55', 'Deutsch'], ['9:50', 'Englisch'], ['10:55', 'Digitale Grundbildung', 'new'], ['11:50', 'Biologie'], ['12:45', 'Mittagspause'], ['13:40', 'Bildnerische Erziehung', 'off'], ['14:35', 'Bewegung & Sport']], 'Turnsachen'), JONAS], true)}</div>`,
});
(async () => {
  const b = await chromium.launch(), p0 = await b.newPage();
  for (const k of Object.keys(PICS)) { const u = 'data:image/jpeg;base64,' + fs.readFileSync(path.join(DESIGN, PICS[k][0])).toString('base64'); M[k] = await p0.evaluate(`(${mat.measure})(${JSON.stringify(u)},0)`); }
  await p0.close(); fs.mkdirSync(OUT, { recursive: true });
  for (const [n, body] of Object.entries(FRAMES())) {
    const f = path.join(OUT, n + '.html'); fs.writeFileSync(f, doc(body));
    const p = await b.newPage({ viewport: { width: 1920, height: 1080 }, colorScheme: 'light' }); p.on('requestfailed', r => { console.log('missing', r.url()); process.exitCode = 1; });
    await p.goto(pathToFileURL(f).href); await p.evaluate(() => Promise.all([400, 600, 700, 800].map(x => document.fonts.load(`${x} 16px 'Hanken Grotesk'`)).concat(document.fonts.load("italic 400 16px 'Hanken Grotesk'"))));
    const bad = await p.evaluate(() => { const r = [], I = document.querySelector('.sm-info').getBoundingClientRect(), A = document.querySelector('.sm-art').getBoundingClientRect();
      for (const e of document.querySelectorAll('.sm *')) { if (![...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())) continue;
        const g = document.createRange(); g.selectNodeContents(e); const q = (getComputedStyle(e).textOverflow === 'ellipsis' ? e : g).getBoundingClientRect(), B = e.closest('.sm-info') ? I : A;
        if (parseFloat(getComputedStyle(e).fontSize) < (e.closest('.sm-sign') ? 22 : 36)) r.push('small ' + e.textContent);
        if (q.right > B.right - 24 || q.left < B.left + 24 || q.bottom > B.bottom - 20 || q.top < B.top + 20) r.push(`edge ${e.textContent}`); }
      for (const li of document.querySelectorAll('.sm-info li')) { const [tt, sp, em] = [...li.children].map(x => x.getBoundingClientRect()), tr = document.createRange(); tr.selectNodeContents(li.children[0]); const t = tr.getBoundingClientRect();
        if (sp && t.right > sp.left - 8) r.push('time touches ' + li.textContent); if (em && sp.right > em.left - 8) r.push('mark touches ' + li.textContent);
        const m = li.querySelector('em'); if (m && m.scrollWidth > m.clientWidth + 1) r.push('mark cut ' + li.textContent); }
      const fr = document.querySelector('.sm-frame').getBoundingClientRect(); if (fr.left < A.left + 40 || fr.right > A.right - 40 || fr.top < 30 || fr.bottom > 1050) r.push('frame too near the edge');
      return r; });
    console.log(n, bad.join('; ') || 'ok'); if (bad.length) process.exitCode = 1;
    await p.screenshot({ path: path.join(OUT, n + '.png'), animations: 'disabled' }); await p.close();
  }
  await b.close();
})();
