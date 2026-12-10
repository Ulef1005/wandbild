// Clicks through the dummy that proto.cjs builds; build it first: node proto.cjs <design folder> index.html
const { chromium } = require(process.argv[2]);
(async () => {
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1280, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  const go = h => p.goto('file://' + __dirname + '/index.html#' + h);
  await go('');
  let n = 0;
  for (const g of ['Plan', 'Art', 'Look', 'Data', 'Setup']) {
    await p.click(`.scr.on .wf-nav > .row:first-child button:text-is("${g}")`);
    const subs = await p.$$eval('.scr.on .wf-sub button', b => b.map(x => x.dataset.go));
    for (const t of subs) { await p.click(`.scr.on .wf-sub button[data-go="${t}"]`); console.log(g, t, '->', await p.$eval('.scr.on', s => s.dataset.id)); n++; }
  }
  console.log('screens reached', n);
  await go('wf04-data-services'); await p.click('.scr.on button:text-is("Open")'); console.log('Open ->', await p.$eval('.scr.on', s => s.dataset.id));
  await go('wf02-relevance');
  const h = await p.$$('.scr.on [data-drag]'); const a = await h[0].boundingBox(), c = await h[2].boundingBox();
  const before = await p.$$eval('.scr.on h3', x => x.map(y => y.textContent).slice(0, 3));
  await p.mouse.move(a.x + 10, a.y + 10); await p.mouse.down(); await p.mouse.move(c.x + 10, c.y + 30, { steps: 10 }); await p.mouse.up();
  console.log(before, '=>', await p.$$eval('.scr.on h3', x => x.map(y => y.textContent).slice(0, 3)));
  console.log('errors', errs);
  await b.close();
  if (errs.length) process.exitCode = 1;
})();
