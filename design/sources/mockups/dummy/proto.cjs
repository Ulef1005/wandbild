// Clickable dummy of the #108 wireframes: one page, every screen, inline tokens. Content is invented.
// Usage: node proto.cjs <design dir> <out file>
const fs = require('fs'), path = require('path');
const D = process.argv[2], OUT = process.argv[3];
const tokens = fs.readFileSync(path.join(D, 'tokens/tokens.css'), 'utf8');
const files = fs.readdirSync(path.join(D, 'mockups')).filter(f => /^wf\d\d-.*\.html$/.test(f)).sort();
let css = '', screens = [];
for (const f of files) {
  const h = fs.readFileSync(path.join(D, 'mockups', f), 'utf8');
  if (!css) css = h.match(/<style>([\s\S]*?)<\/style>/)[1];
  const t = h.match(/<title>(.*?)<\/title>/)[1];
  let body = h.match(/<div class="wf">([\s\S]*)<\/div><\/body>/)[1];
  // each screen keeps its own two-row menu
  screens.push({ id: f.replace('.html', ''), t, body });
}
const NAV = ['Slot plan', 'Day types', 'Relevance', 'Templates', 'Art settings', 'Art selection', 'Tags', 'Data services', 'Art review', 'Preview'];
const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Wandbild admin app: clickable wireframes (#108)</title>
<style>${tokens}
${css}
.banner{background:#000;color:#fff;font-size:13px;padding:6px 16px}
.wf .scr{display:none}.wf .scr.on{display:block}
.wf [data-drag]{touch-action:none;cursor:grab}
.wf .dragging{opacity:.5;outline:2px dashed #000}
.toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:#000;color:#fff;padding:10px 16px;font-size:14px;opacity:0;transition:opacity .2s;pointer-events:none}
.toast.on{opacity:1}
</style></head><body>
<div class="banner">Clickable dummy of the #108 wireframes. Nothing is saved. Comment anywhere on the page.</div>
<div class="wf">
${screens.map(s => `<section class="scr" data-t="${s.t}" data-id="${s.id}">${s.body}</section>`).join('\n')}
</div><div class="toast" role="status"></div>
<script>
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const toast = m => { const t = document.querySelector('.toast'); t.textContent = m; t.classList.add('on'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('on'), 1600); };
function show(id) {
  $$('.scr').forEach(s => s.classList.toggle('on', s.dataset.id === id));
  const cur = document.querySelector('.scr.on').dataset.t;
  if (location.hash.slice(1) !== id) history.replaceState(null, '', '#' + id);
  window.scrollTo(0, 0);
}
const byTitle = t => $$('.scr').find(s => s.dataset.t === t && !s.dataset.id.includes('service-designs') && !s.dataset.id.includes('wf18-picture')).dataset.id;
document.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  const scr = b.closest('.scr'), txt = b.textContent.trim();
  if (b.dataset.go) return show(byTitle(b.dataset.go));
  if (b.dataset.drag !== undefined) return;
  if (txt === 'Open' && scr.dataset.id.includes('data-services')) return show('wf11-service-designs');
  if (txt === 'Back to plug-ins') return show('wf04-data-services');
  if (txt === 'Edit' && scr.dataset.id.includes('wf17-vault')) return show('wf18-picture');
  if (txt === 'Back to the vault') return show('wf17-vault');
  if (b.hasAttribute('aria-pressed')) {
    const g = $$('button[aria-pressed]', b.parentElement);
    if (b.disabled) return;
    if (b.parentElement.closest('.row') && g.length > 1 && !b.closest('.grid.three') && !b.parentElement.hasAttribute('data-multi')) g.forEach(x => x.setAttribute('aria-pressed', x === b));
    else b.setAttribute('aria-pressed', b.getAttribute('aria-pressed') !== 'true');
    if (scr.dataset.id.includes('templates')) tpl(scr);
    return;
  }
  // a row of plain buttons where one is filled acts as a choice (Info / Art only / TV off, None 1 2 3, review tabs)
  const sib = $$(':scope > button', b.parentElement);
  if (sib.length > 1 && sib.some(x => x.classList.contains('pri')) && !/^(Save|Cancel|Keep|Add|New|Pin)/.test(txt) && !sib.some(x => /^(Save|Cancel)$/.test(x.textContent.trim()))) {
    sib.forEach(x => x.classList.toggle('pri', x === b)); return;
  }
  if (txt === 'Add a tag' || (b.title === 'Add a tag')) { const s = document.createElement('span'); s.className = 'tag'; s.style.margin = '0'; s.textContent = '[New tag]'; b.before(s); return toast('Tag added (dummy)'); }
  if (txt === 'Keep') { const c = b.closest('.box,.thin'); if (c) { c.style.opacity = .35; } return toast('Kept (dummy)'); }
  toast(txt + ' (dummy: nothing happens)');
});
// templates: the preview follows the chosen split, side and columns
function tpl(scr) {
  const box = scr.querySelector('.box'); if (!box) return;
  const split = $$('button[aria-pressed=true]', box).find(b => /^Art /.test(b.textContent));
  const side = $$('button[aria-pressed=true]', box).find(b => /^(Left|Right)$/.test(b.textContent));
  const colsB = $$('button[aria-pressed]', box).filter(b => /^[12]$/.test(b.textContent));
  const m = split.textContent.match(/Art (\\d+) %|Art (\\d)\\/(\\d)/); const art = m[1] ? 1 : m[2] / m[3];
  colsB[1].disabled = !(art <= 0.5); if (colsB[1].disabled && colsB[1].getAttribute('aria-pressed') === 'true') { colsB[1].setAttribute('aria-pressed', 'false'); colsB[0].setAttribute('aria-pressed', 'true'); }
  const cols = colsB[1].getAttribute('aria-pressed') === 'true' ? 2 : 1;
  const prev = [...box.querySelectorAll('div')].find(d => d.style.aspectRatio); const pic = prev.querySelector(':scope > .pic');
  let data = [...prev.children].find(c => c !== pic);
  pic.style.flex = art; if (data) { data.style.flex = 1 - art; data.style.display = art === 1 ? 'none' : 'flex'; }
  if (data && !data.querySelector('[style*="dashed"]')) data.innerHTML = Array.from({ length: cols }, (_, k) => '<div class="thin" style="flex:1;height:100%;font-size:13px">[Data ' + (k + 1) + ']</div>').join('');
  else if (data) { const col = data.firstElementChild; data.innerHTML = ''; data.appendChild(col); if (cols === 2) data.insertAdjacentHTML('beforeend', '<div class="thin" style="flex:1;height:100%;font-size:13px">[Data 2]</div>'); }
  prev.style.flexDirection = side && side.textContent === 'Right' ? 'row-reverse' : 'row';
}
// drag to reorder: the handle moves its card among its siblings (mouse and touch)
$$('button[aria-label="Drag to reorder"]').forEach(h => { h.dataset.drag = ''; });
let drag = null;
document.addEventListener('pointerdown', e => {
  const h = e.target.closest('[data-drag]'); if (!h) return;
  const card = h.parentElement; drag = { card, list: card.parentElement }; card.classList.add('dragging'); h.setPointerCapture(e.pointerId); e.preventDefault();
});
document.addEventListener('pointermove', e => {
  if (!drag) return;
  const sibs = [...drag.list.children].filter(c => c !== drag.card && c.querySelector('[data-drag]'));
  for (const s of sibs) { const r = s.getBoundingClientRect();
    if (e.clientY > r.top && e.clientY < r.bottom) { drag.list.insertBefore(drag.card, e.clientY < r.top + r.height / 2 ? s : s.nextSibling); break; } }
});
document.addEventListener('pointerup', () => { if (drag) { drag.card.classList.remove('dragging'); drag = null; toast('New order (dummy)'); } });
window.addEventListener('hashchange', () => { const h = location.hash.slice(1); if ($$('.scr').some(s => s.dataset.id === h)) show(h); });
const h0 = location.hash.slice(1); show($$('.scr').some(s => s.dataset.id === h0) ? h0 : 'wf01-slot-plan');
</script></body></html>
`;
fs.writeFileSync(OUT, html);
console.log(screens.length, 'screens', html.length, 'bytes');
