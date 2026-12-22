// A wall of pictures in rows that keep their shape. It knows the place of every picture, but builds only the ones near
// the visible part, so a few thousand pictures stay as quick as fifty.
import { html, useEffect, useMemo, useRef, useState } from '/vendor/htm-preact-3.1.1.module.js';

const SPARE = 600; // px above and below the visible part that are ready before you scroll there

/** Rows that fill `width`, none higher than `high`: [{ top, height, tiles: [{ picture, left, width }] }]. */
export function hang(pictures, width, gap, high) {
  const rows = [];
  let top = 0, row = [], ratios = 0;
  const close = height => {
    let left = 0;
    rows.push({ top, height, tiles: row.map(picture => { const tile = { picture, left, width: height * picture.width / picture.height }; left += tile.width + gap; return tile; }) });
    top += height + gap; row = []; ratios = 0;
  };
  for (const picture of pictures) {
    row.push(picture);
    ratios += picture.width / picture.height;
    const height = (width - gap * (row.length - 1)) / ratios;
    if (height <= high) close(height);
  }
  if (row.length) close(high);
  return rows;
}

/** `tile(picture, style)` returns the button of one picture; it has to use the style. */
export function PictureWall({ pictures, tile }) {
  const box = useRef();
  const [width, setWidth] = useState(0);
  const [seen, setSeen] = useState([0, 0]);
  const large = width >= 560;
  const rows = useMemo(() => width ? hang(pictures, width, large ? 12 : 8, large ? 230 : 150) : [], [pictures, width]);
  const end = rows.at(-1);
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  useEffect(() => {
    let frame = 0;
    const look = () => {
      frame = 0;
      const top = -box.current.getBoundingClientRect().top;
      const first = rows.findIndex(row => row.top + row.height > top - SPARE), after = rows.findIndex(row => row.top > top + innerHeight + SPARE);
      const next = [first < 0 ? rows.length : first, after < 0 ? rows.length : after];
      setSeen(old => old[0] === next[0] && old[1] === next[1] ? old : next);
    };
    const soon = () => { frame ||= requestAnimationFrame(look); };
    look();
    document.addEventListener('scroll', soon, { capture: true, passive: true }); // of the page or of a sheet
    addEventListener('resize', soon);
    return () => { cancelAnimationFrame(frame); document.removeEventListener('scroll', soon, { capture: true }); removeEventListener('resize', soon); };
  }, [rows]);
  return html`<div class="hung" ref=${box} style=${{ height: `${end ? end.top + end.height : 0}px` }}>${rows.slice(...seen).flatMap(row => row.tiles.map(({ picture, left, width: wide }) =>
    tile(picture, { left: `${left}px`, top: `${row.top}px`, width: `${wide}px`, height: `${row.height}px`, backgroundColor: picture.colour })))}</div>`;
}

const words = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
const by = key => (a, b) => !a[key] - !b[key] || words.compare(a[key], b[key]); // the ones without it last
/** Where a colour sits: around the colour wheel, then the greys from light to dark. */
const hue = ({ colour }) => {
  const [r, g, b] = [1, 3, 5].map(at => parseInt(colour.slice(at, at + 2), 16) / 255);
  const high = Math.max(r, g, b), low = Math.min(r, g, b), span = high - low;
  if (span < .08) return 7 - high;
  return high === r ? ((g - b) / span + 6) % 6 : high === g ? (b - r) / span + 2 : (r - g) / span + 4;
};
export const ORDERS = {
  new: ['Newest first', null], old: ['Oldest first', (a, b) => a.added_at - b.added_at || a.id - b.id],
  title: ['Title', by('title')], artist: ['Artist', (a, b) => by('artist')(a, b) || by('title')(a, b)],
  seen: ['Shown last', (a, b) => (b.shown_at || 0) - (a.shown_at || 0)], unseen: ['Not shown for longest', (a, b) => (a.shown_at || 0) - (b.shown_at || 0)],
  colour: ['Colour', (a, b) => hue(a) - hue(b)],
};
/** The server sends the newest first, and sorting keeps that order among equals. */
export const sorted = (pictures, order) => ORDERS[order]?.[1] ? [...pictures].sort(ORDERS[order][1]) : pictures;

/** A test for the words of a search. The text of each picture is put together once. */
const texts = new WeakMap();
export function matcher(search) {
  const wanted = search.toLowerCase().split(' ').filter(Boolean);
  return picture => {
    if (!wanted.length) return true;
    if (!texts.has(picture)) texts.set(picture, `${picture.title} ${picture.artist} ${picture.note} ${picture.tags.join(' ')}`.toLowerCase());
    return wanted.every(word => texts.get(picture).includes(word));
  };
}
