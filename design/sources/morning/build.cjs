// Writes the school morning S7 (design/screens/12-school-morning-wall/): an artwork with its sign, a poster without one, and a full day.
// The picture's trim and mat colour come from the mat rule (screens/mat.cjs); the frame takes the mat colour. Checks text size, edges
// and that no time or mark touches its subject. Content is invented; the pictures are public domain (blocks/pics, screens/pics).
// Usage: node design/sources/morning/build.cjs <path to the playwright module>
if (!process.argv[2]) { console.error('Usage: node design/sources/morning/build.cjs <path to the playwright module>'); process.exit(2); }
const fs = require('fs'), path = require('path'), { pathToFileURL } = require('url'), { chromium } = require(path.resolve(process.argv[2])), mat = require('../screens/mat.cjs');
const DESIGN = path.resolve(__dirname, '../..'), OUT = path.join(DESIGN, 'screens/12-school-morning-wall'), R = '../../';
// A poster has no sign; an artwork has its museum line.
const PICS = { rain: ['sources/blocks/pics/rain.jpg', null], winter: ['sources/screens/pics/winter.jpg', ['Camille Pissarro', 'Wintermorgen in Paris', '1897', 'Öl auf Leinwand']],
  vermeer: ['sources/screens/pics/vermeer.jpg', ['Johannes Vermeer', 'Junge Frau mit Wasserkanne', 'um 1662', 'Öl auf Leinwand']],
  // from an art source (#301): the credit is the sign's last line
  winterCr: ['sources/screens/pics/winter.jpg', ['Camille Pissarro', 'Wintermorgen in Paris', '1897', 'Öl auf Leinwand', 'Camille Pissarro, Public domain, via Wikimedia Commons']],
  vermeerCr: ['sources/screens/pics/vermeer.jpg', ['Johannes Vermeer', 'Junge Frau mit Wasserkanne', 'um 1662', 'Öl auf Leinwand', 'Johannes Vermeer, Public domain, via Wikimedia Commons']],
  winterEn: ['sources/screens/pics/winter.jpg', ['Camille Pissarro', 'The Boulevard Montmartre on a Winter Morning', '1897', 'oil on canvas']] };
// The TV speaks German; the README shows the same morning in English (light-1920-en), and readme-hero puts it on a TV.
const LANG = { de: { today: 'Heute', out: 'aus um', new: 'anders', off: 'entfällt' }, en: { today: 'Today', out: 'out at', new: 'changed', off: 'cancelled' } };
let L = LANG.de;
const doc = (body, lang = 'de') => `<!doctype html>\n<html lang="${lang}"><head><meta charset="utf-8"><title>Wandbild</title><meta name="frame-size" content="1920 1080"><link rel="stylesheet" href="${R}tokens/tokens.css"><link rel="stylesheet" href="${R}tokens/wandbild-tokens.css"><link rel="stylesheet" href="${R}components/components.css"><link rel="stylesheet" href="${R}components/morning.css"></head><body style="margin:0;background:#fff">${body}</body></html>\n`;
const M = {};
// The picture fills the left 1280 x 1080: 72 px of wall at the sides, 60 px top and bottom, 130 px more under it for an artwork's sign.
// #24: a moulding drawn from its file in design/textures/frames (the app's FRAME_FILES): its width replaces the 34 px border, the box
// shrinks by twice the difference, and the 5 px bevel drops. A wall texture covers the art area only; the data column stays white.
const MOULD = { wood: [44, 'wood-frame.jpg', '128'], walnut: [72, 'carved-walnut.png', '118 120 119 120'], black: [72, 'carved-black.png', '113'], gilt: [72, 'carved-gilt.png', '137 141 137 140'] };
const mould = f => f ? `;border-width:${MOULD[f][0]}px;border-image:url(${R}textures/frames/${MOULD[f][1]}) ${MOULD[f][2]} / ${MOULD[f][0]}px stretch` : '';
const grow = f => f ? 2 * (MOULD[f][0] - 34) : 0;
const art = (k, box = 1280, side = 'left', f = '') => { const m = M[k], lab = PICS[k][1], q = m.w / m.h, bh = 1080 - 120 - (lab ? (lab[4] ? 164 : 130) : 0) - 68 - grow(f), bw = box - 144 - 68 - grow(f);
  let w = bw, h = w / q; if (h > bh) { h = bh; w = h * q; } w = Math.round(w); h = Math.round(h);
  const [t, r, b, l] = m.trim, W = w / (1 - l - r), H = h / (1 - t - b);
  return `<div class="sm-art" style="width:${box}px;left:${side === 'left' ? 0 : 1920 - box}px"><div class="sm-frame${f ? ' mould' : ''}" style="width:${w}px;height:${h}px;--fc:${m.mat};--dk:${m.darkEdge};--lt:${m.lightEdge}${mould(f)}"><div class="in"><img src="${R}${PICS[k][0]}" alt="" style="width:${W.toFixed(1)}px;height:${H.toFixed(1)}px;left:${(-l * W).toFixed(1)}px;top:${(-t * H).toFixed(1)}px"></div></div>`
    + (lab ? `<div class="sm-sign"><p><b>${lab[0]}</b></p><p><i>${lab[1]}</i>, ${lab[2]}, ${lab[3]}</p>${lab[4] ? `<p class="cr">${lab[4]}</p>` : ''}</div>` : '') + '</div>'; };
const nopic = (box = 1280, side = 'left', f = '') => { const h = 1080 - 120 - 68 - grow(f), w = Math.min(box - 212 - grow(f), Math.round(h * 1.25)); return `<div class="sm-art" style="width:${box}px;left:${side === 'left' ? 0 : 1920 - box}px"><div class="sm-frame${f ? ' mould' : ''}" style="width:${w}px;height:${Math.round(w / 1.25)}px;--fc:oklch(.88 .02 85);--dk:rgba(0,0,0,.18);--lt:rgba(255,255,255,.6)${mould(f)}"><div class="in empty"><span>Kein Bild</span></div></div></div>`; };
const kid = (n, end, ls, bring) => `<section class="sm-kid"><h2>${n}<span>${L.out} ${end}</span></h2><ul>${ls.map(([t, s, x]) => `<li class="${x || ''}"><time>${t}</time><span>${s}</span>${x ? `<em>${L[x]}</em>` : ''}</li>`).join('')}</ul>${bring ? `<p class="bring">${bring}</p>` : ''}</section>`;
const info = (date, wx, es, kids, dense, box = 640, side = 'right', cls = '') => `<div class="sm-info${dense ? ' dense' : ''}${cls}" style="width:${box}px;left:${side === 'right' ? 1920 - box : 0}px;${side === 'right' ? '' : 'border-left:0;border-right:3px solid #000;'}">${cls.includes('two') ? '<div class="c">' : ''}<h1>${L.today}<span>${date}</span></h1><div><p class="wx">${wx}</p><ul class="ev">${es.map(([t, x]) => `<li><time>${t}</time><span>${x}</span></li>`).join('')}</ul></div>${cls.includes('two') ? '</div><div class="c">' : ''}${kids.join('')}${cls.includes('two') ? '</div>' : ''}</div>`;
const MIA = kid('Mia', '13:10', [['8:00', 'Mathematik'], ['8:55', 'Deutsch'], ['9:50', 'Englisch', 'new'], ['10:55', 'Bewegung & Sport'], ['11:50', 'Biologie']], 'Turnsachen + Fußballschuhe');
const JONAS = kid('Jonas', '11:45', [['8:00', 'Gesamtunterricht'], ['10:00', 'Musik'], ['10:55', 'Schwimmen']], 'Schwimmsachen');
const WED = ['Mittwoch, 9. Dezember', '−2° bis 3°, Schnee ab 14 Uhr', [['15:30', 'Zahnarzt Jonas'], ['18:00', 'Elternabend']]];
const TODAY = (box, side, cls = '') => info(WED[0], WED[1].replace(', ', '<br>'), WED[2], [], false, box, side, cls);
const AREAS = () => ({
  '../43-art-areas/light-1920-3-4': `<div class="sm">${art('winter', 1440)}${TODAY(480, 'right', ' narrow')}</div>`,
  '../43-art-areas/light-1920-1-2': `<div class="sm">${art('winter', 960)}${info(...WED, [MIA, JONAS], true, 960, 'right')}</div>`,
  '../43-art-areas/light-1920-1-3-right': `<div class="sm">${art('vermeer', 640, 'right')}${info(...WED, [MIA, JONAS], false, 1280, 'left', ' two')}</div>`,
  '../43-art-areas/light-1920-1-3-right-credit': `<div class="sm">${art('vermeerCr', 640, 'right')}${info(...WED, [MIA, JONAS], false, 1280, 'left', ' two')}</div>`,
  '../43-art-areas/light-1920-2-3-no-picture': `<div class="sm">${nopic(1280)}${info(...WED, [MIA, JONAS])}</div>`,
});
const FRAMES = () => ({
  'light-1920': `<div class="sm">${art('winter')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-credit': `<div class="sm">${art('winterCr')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-poster': `<div class="sm">${art('rain')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-en': (() => { L = LANG.en; const h = `<div class="sm">${art('winterEn')}${info('Wednesday, 9 December', '−2° to 3°, snow from 2 pm', [['15:30', 'Dentist, Jonas'], ['18:00', 'Parents’ evening']],
    [kid('Mia', '13:10', [['8:00', 'Maths'], ['8:55', 'German'], ['9:50', 'English', 'new'], ['10:55', 'PE'], ['11:50', 'Biology']], 'PE kit + football boots'),
     kid('Jonas', '11:45', [['8:00', 'Class lessons'], ['10:00', 'Music'], ['10:55', 'Swimming']], 'Swimming kit')])}</div>`; L = LANG.de; return h; })(),
  // #24: the frames and walls of the pack, the data column unchanged.
  'light-1920-wood-plaster': `<div class="sm wall-plaster">${art('winter', 1280, 'left', 'wood')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-carved-walnut-wood-panel': `<div class="sm wall-wood-panel">${art('winter', 1280, 'left', 'walnut')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-carved-gilt-brick-credit': `<div class="sm wall-brick">${art('winterCr', 1280, 'left', 'gilt')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-carved-black-plaster-no-picture': `<div class="sm wall-plaster">${nopic(1280, 'left', 'black')}${info(...WED, [MIA, JONAS])}</div>`,
  'light-1920-full': `<div class="sm">${art('vermeer')}${info(...WED, [kid('Mia', '15:30', [['8:00', 'Mathematik'], ['8:55', 'Deutsch'], ['9:50', 'Englisch'], ['10:55', 'Digitale Grundbildung', 'new'], ['11:50', 'Biologie'], ['12:45', 'Mittagspause'], ['13:40', 'Bildnerische Erziehung', 'off'], ['14:35', 'Bewegung & Sport']], 'Turnsachen'), JONAS], true)}</div>`,
});
(async () => {
  const b = await chromium.launch(), p0 = await b.newPage();
  for (const k of Object.keys(PICS)) { const u = 'data:image/jpeg;base64,' + fs.readFileSync(path.join(DESIGN, PICS[k][0])).toString('base64'); M[k] = await p0.evaluate(`(${mat.measure})(${JSON.stringify(u)},0)`); }
  await p0.close(); fs.mkdirSync(OUT, { recursive: true });
  for (const [n, body] of Object.entries({ ...FRAMES(), ...AREAS() })) {
    const f = path.join(OUT, n + '.html'); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, doc(body, n.endsWith('-en') ? 'en' : 'de'));
    const p = await b.newPage({ viewport: { width: 1920, height: 1080 }, colorScheme: 'light' }); p.on('requestfailed', r => { console.log('missing', r.url()); process.exitCode = 1; });
    await p.goto(pathToFileURL(f).href); await p.evaluate(() => Promise.all([400, 600, 700, 800].map(x => document.fonts.load(`${x} 16px 'Hanken Grotesk'`)).concat(document.fonts.load("italic 400 16px 'Hanken Grotesk'"))));
    const bad = await p.evaluate(() => { const r = [], ie = document.querySelector('.sm-info'), I = ie ? ie.getBoundingClientRect() : null, A = document.querySelector('.sm-art').getBoundingClientRect();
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
  // readme-hero: the English morning on a TV hung on a pale wall, for the README
  const hero = path.join(OUT, 'readme-hero.html');
  fs.writeFileSync(hero, `<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>Wandbild on a TV</title><meta name="frame-size" content="1760 1040"><style>body{margin:0;width:1760px;height:1040px;display:grid;place-items:center;background:linear-gradient(#efeee9,#e4e2dc)}.tv{padding:16px 16px 22px;background:#16161a;border-radius:12px;box-shadow:0 30px 60px -18px rgba(20,20,30,.45),0 8px 18px rgba(20,20,30,.22),inset 0 0 0 1px #333}.tv img{display:block;width:1600px;height:900px;border-radius:2px}</style></head><body><div class="tv"><img src="light-1920-en.png" alt="Wandbild on a TV: a framed Pissarro on the left, today and the children's timetables on the right"></div></body></html>\n`);
  const ph = await b.newPage({ viewport: { width: 1760, height: 1040 } }); ph.on('requestfailed', r => { console.log('missing', r.url()); process.exitCode = 1; });
  await ph.goto(pathToFileURL(hero).href); await ph.screenshot({ path: hero.replace('.html', '.png') }); await ph.close(); console.log('readme-hero ok');
  await b.close();
})();
