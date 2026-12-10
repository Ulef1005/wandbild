// The mat rule of the art screen: from a picture's pixels to the mat's colour and the picture's place on a 1920 x 1080 screen.
// `measure` runs inside a browser page. It returns the trim (shares of the photo), the place (px), the mat and its two cut edges.
module.exports.measure = async (src, evening) => {
  const img = new Image(); img.src = src; await img.decode();
  const W = 400, H = Math.round(W * img.naturalHeight / img.naturalWidth), c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0, W, H); const d = g.getImageData(0, 0, W, H).data;
  const lin = v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
  const P = new Float32Array(W * H * 3);
  for (let i = 0; i < W * H; i++) { const r = lin(d[i * 4]), q = lin(d[i * 4 + 1]), b = lin(d[i * 4 + 2]), l = Math.cbrt(.4122214708 * r + .5363325363 * q + .0514459929 * b), m = Math.cbrt(.2119034982 * r + .6806995451 * q + .1073969566 * b), s = Math.cbrt(.0883024619 * r + .2817188376 * q + .6299787005 * b);
    P[i * 3] = .2104542553 * l + .793617785 * m - .0040720468 * s; P[i * 3 + 1] = 1.9779984951 * l - 2.428592205 * m + .4505937099 * s; P[i * 3 + 2] = .0259040371 * l + .7827717662 * m - .808675766 * s; }
  // 1. Trim: museum photos often show the black background and the frayed canvas edge. Only a black line counts as background.
  const black = (n, at) => { let k = 0; for (let i = 0; i < n; i++) if (P[at(i) * 3] < .13) k++; return k / n > .8; };
  const run = (max, n, at) => { let t = 0; while (t < max && black(n, i => at(t, i))) t++; return t; };
  let T = [run(H * .08, W, (t, i) => t * W + i), run(W * .08, H, (t, i) => i * W + W - 1 - t), run(H * .08, W, (t, i) => (H - 1 - t) * W + i), run(W * .08, H, (t, i) => i * W + t)];
  if (T.some(Boolean)) T = T.map(t => t + 10);
  const [t, rr, bb, l0] = T, x1 = W - rr, y1 = H - bb;
  // 2. Measure the picture: mean lightness, lightness along its edge, and the hue that stands out most against the
  // picture's overall tint (old varnish and paper would otherwise turn every mat brown).
  let ma = 0, mb = 0, mn = 0; for (let y = t; y < y1; y++) for (let x = l0; x < x1; x++) { const i = (y * W + x) * 3; ma += P[i + 1]; mb += P[i + 2]; mn++; } ma /= mn; mb /= mn;
  let L = 0, n = 0, eL = 0, e = 0; const hist = new Float64Array(36), ha = new Float64Array(36), hb = new Float64Array(36);
  for (let y = t; y < y1; y++) for (let x = l0; x < x1; x++) { const i = (y * W + x) * 3, a = P[i + 1], b = P[i + 2], ch = Math.hypot(a, b); L += P[i]; n++;
    if (x < l0 + 14 || y < t + 14 || x >= x1 - 14 || y >= y1 - 14) { eL += P[i]; e++; }
    const k = Math.floor(((Math.atan2(b, a) * 18 / Math.PI) + 36) % 36); const w = ((a - ma) ** 2 + (b - mb) ** 2) * ch; hist[k] += w; ha[k] += a * w; hb[k] += b * w; }
  L /= n; eL /= e;
  let best = 0, bv = -1; for (let k = 0; k < 36; k++) { const v = hist[(k + 35) % 36] + hist[k] + hist[(k + 1) % 36]; if (v > bv) { bv = v; best = k; } }
  const hue = (Math.atan2(hb[best], ha[best]) * 180 / Math.PI + 360) % 360, strength = Math.cbrt(bv / n);
  // 3. Tone: dark picture, dark mat; middle picture, pale mat; light picture, deeper mat so its paper shines. Evening is always dark.
  let mL = L < .47 ? .3 : L < .72 ? .88 : .52; if (evening) mL = .27;
  if (Math.abs(mL - eL) < .07) mL = evening ? Math.max(.15, eL - .12) : eL + (eL < .6 ? .1 : -.16);
  const mC = Math.min(strength * 1.5, mL > .8 ? .026 : mL > .45 ? .06 : .04), ok = (l, c) => `oklch(${l.toFixed(3)} ${c.toFixed(3)} ${hue.toFixed(1)})`;
  // 4. Place: the whole picture, centred, moved left only as far as the label card on its right needs.
  const r = (x1 - l0) / W * img.naturalWidth / ((y1 - t) / H * img.naturalHeight), top = 72, low = 88, rim = 64, gap = 36, card = 248;
  let h = 1080 - top - low, w = h * r; const max = 1920 - 2 * rim - gap - card; if (w > max) { w = max; h = w / r; }
  const x = Math.min((1920 - w) / 2, 1920 - rim - card - gap - w);
  // 5. Label card: cream paper, dimmer beside a dark mat so it does not outshine the picture.
  const cL = evening ? .66 : mL < .45 ? .8 : mL < .7 ? .93 : .975;
  return { card: `oklch(${cL} .02 85)`, cardEdge: `oklch(${(cL - .16).toFixed(3)} .025 85)`, ink: 'oklch(.2 .02 275)', cardX: Math.round(x + w + gap), cardW: card, trim: [t / H, rr / W, bb / H, l0 / W], x: Math.round(x), y: Math.round(top + (1080 - top - low - h) / 2), w: Math.round(w), h: Math.round(h), mat: ok(mL, mC), lightEdge: ok(Math.min(.97, mL + .1), mC * .6), darkEdge: ok(mL - .1, mC), L: +L.toFixed(2), edge: +eL.toFixed(2) };
};
// The art screen's markup for one measured picture.
module.exports.html = (src, m, [who, what, year, how]) => { const [t, r, b, l] = m.trim, W = m.w / (1 - l - r), H = m.h / (1 - t - b);
  return `<div style="position:relative;width:1920px;height:1080px;overflow:hidden;background:${m.mat}"><div style="position:absolute;left:${m.x - 6}px;top:${m.y - 6}px;border:6px solid;border-color:${m.darkEdge} ${m.lightEdge} ${m.lightEdge} ${m.darkEdge}"><div style="position:relative;overflow:hidden;width:${m.w}px;height:${m.h}px"><img alt="" src="${src}" style="position:absolute;max-width:none;width:${W.toFixed(1)}px;height:${H.toFixed(1)}px;left:${(-l * W).toFixed(1)}px;top:${(-t * H).toFixed(1)}px"></div></div><div class="museum" style="position:absolute;left:${m.cardX}px;bottom:${1080 - m.y - m.h - 6}px;width:${m.cardW}px;padding:16px 18px 17px;background:${m.card};color:${m.ink};border:solid ${m.cardEdge};border-width:0 3px 3px 0;font-size:22px;line-height:27px"><p style="font-weight:800">${who}</p><p><i>${what}</i>, <span style="white-space:nowrap">${year}</span></p><p style="margin-top:8px">${how}</p></div></div>`; };
