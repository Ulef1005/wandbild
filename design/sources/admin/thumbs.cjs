// The small pictures in the cells of the slot plan (#396): the screen a cell would render, 480 px wide, from the same styles as the TV screens.
// Run by hand when the TV's look changes: node design/sources/admin/thumbs.cjs <path to the playwright module>. Writes design/sources/admin/thumbs/*.jpg.
// The content is invented; the pictures are the public-domain ones in screens/pics/ and blocks/pics/.
const fs = require('fs'), path = require('path');
const D = path.resolve(__dirname, '../..'), OUT = path.join(__dirname, 'thumbs');
const PIC = { snow: ['blocks/pics/snow.jpg', 84.7, 'Utagawa Hiroshige', 'Abendschnee in Kambara, 1833'], mountain: ['blocks/pics/mountain.jpg', 95, 'Félix Vallotton', 'Die Jungfrau, 1892'], wave: ['screens/pics/wave.jpg', 244.6, 'Katsushika Hokusai', 'Die große Welle, um 1831'], rain: ['blocks/pics/rain.jpg', 30, 'Utagawa Hiroshige', 'Plötzlicher Schauer, 1857'], twilight: ['screens/pics/twilight.jpg', 40, 'Frederic Edwin Church', 'Dämmerung in der Wildnis, 1860'], flowers: ['blocks/pics/flowers.jpg', 60, 'Ambrosius Bosschaert', 'Blumen im Glas, 1606'], clouds: ['blocks/pics/clouds.jpg', 150, 'John Henry Twachtman', 'Gewitterwolken, 1880'] };
const ev = xs => `<ul class="ev">${xs.map(([t, x]) => `<li><time>${t}</time><span>${x}</span></li>`).join('')}</ul>`;
const kid = (n, end, xs, bring) => `<section class="sm-kid"><h2>${n}<span>aus um ${end}</span></h2><ul>${xs.map(([t, x]) => `<li><time>${t}</time><span>${x}</span></li>`).join('')}</ul><p class="bring">${bring}</p></section>`;
const MIA = kid('Mia', '13:10', [['8:00', 'Mathematik'], ['8:55', 'Deutsch'], ['9:50', 'Englisch'], ['10:55', 'Bewegung & Sport'], ['11:50', 'Biologie']], 'Turnsachen'), JONAS = kid('Jonas', '11:45', [['8:00', 'Gesamtunterricht'], ['10:00', 'Musik'], ['10:55', 'Schwimmen']], 'Schwimmsachen');
const h = (t, d) => `<h1>${t}<span>${d}</span></h1>`, wx = t => `<p class="wx">${t}</p>`, bin = '<p class="wx">Altpapier: heute raus</p>';
const T = { // name: [picture, share of the width for the art, the data]; share 1 is art on the whole screen
  'school-early': ['snow', 2 / 3, h('Heute', 'Dienstag, 15. Dezember') + `<div>${wx('−2° bis 3°, Schnee')}${ev([['15:30', 'Zahnarzt Jonas']])}</div>` + MIA + JONAS],
  'school-early-clouds': ['clouds', 2 / 3, h('Heute', 'Dienstag, 15. Dezember') + `<div>${wx('−2° bis 3°, Schnee')}${ev([['15:30', 'Zahnarzt Jonas']])}</div>` + MIA + JONAS],
  'school-early-none': [null, 2 / 3, h('Heute', 'Samstag, 19. Dezember') + `<div>${wx('−4° bis 1°, sonnig')}${ev([['10:00', 'Oma und Opa kommen']])}</div>`],
  'school-evening': ['twilight', 1 / 2, h('Morgen', 'Mittwoch, 16. Dezember') + `<div>${ev([['18:00', 'Elternabend']])}${bin}</div>` + MIA + JONAS],
  'free-afternoon': ['wave', 2 / 3, h('Heute', 'Samstag, 19. Dezember') + `<div>${wx('−4° bis 1°, sonnig')}${ev([['16:00', 'Kino mit Freunden'], ['19:30', 'Yoga']])}</div>`],
  'free-evening': ['twilight', 1 / 2, h('Morgen', 'Sonntag, 20. Dezember') + `<div>${ev([['10:00', 'Oma und Opa kommen'], ['15:00', 'Eislaufen']])}${bin}</div>`],
  'holidays-afternoon': ['rain', 2 / 3, h('Heute', 'Donnerstag, 24. Dezember') + `<div>${wx('1° bis 4°, Regen')}</div><div>${wx('Noch 7 Tage bis Silvester')}</div>`],
  'holidays-evening': ['twilight', 1 / 2, h('Morgen', 'Freitag, 25. Dezember') + `<div>${ev([['12:00', 'Essen bei Oma Lisi']])}</div>`],
  'public-evening': ['twilight', 1 / 2, h('Morgen', 'Samstag, 26. Dezember') + `<div>${ev([['11:00', 'Spaziergang'], ['17:00', 'Besuch']])}</div>`],
  'full-mountain': ['mountain', 1], 'full-flowers': ['flowers', 1],
};
(async () => {
  const { chromium } = require(path.resolve(process.argv[2])), b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: .25 });
  fs.mkdirSync(OUT, { recursive: true });
  for (const [name, [id, share, data]] of Object.entries(T)) {
    const [src, hue, artist, title] = id ? PIC[id] : ['', 84.7], w = Math.round(1920 * share), css = f => `<link rel="stylesheet" href="file://${D}/${f}">`;
    const limit = share === 1 ? 'max-width:1560px;max-height:900px' : `max-width:${w - 210}px;max-height:800px`;
    const art = id ? `<img src="file://${D}/sources/${src}" style="position:static;display:block;${limit}">` : `<div class="in empty" style="position:static;width:${w - 260}px;height:800px">Kein Bild</div>`;
    const f = path.join(OUT, '_.html');
    fs.writeFileSync(f, `<!doctype html><html lang="de"><head><meta charset="utf-8">${['tokens/tokens.css', 'tokens/wandbild-tokens.css', 'components/components.css', 'components/morning.css'].map(css).join('')}</head><body style="margin:0"><div class="sm"${share === 1 ? ` style="background:oklch(.52 .05 ${hue})"` : ''}><div class="sm-art" style="width:${w}px"><div class="sm-frame" style="--fc:oklch(.88 .022 ${hue});--dk:oklch(.78 .022 ${hue});--lt:oklch(.97 .013 ${hue})">${art}</div>${id && share < 1 ? `<div class="sm-sign"><p><b>${artist}</b></p><p>${title}</p></div>` : ''}</div>${data ? `<div class="sm-info dense" style="width:${1920 - w}px;left:${w}px">${data}</div>` : ''}</div></body></html>`);
    await p.goto('file://' + f); await p.evaluate(() => Promise.all([400, 600, 800].map(x => document.fonts.load(`${x} 16px 'Hanken Grotesk'`))));
    await p.screenshot({ path: path.join(OUT, name + '.jpg'), type: 'jpeg', quality: 82 }); fs.unlinkSync(f);
  }
  await b.close();
})();
