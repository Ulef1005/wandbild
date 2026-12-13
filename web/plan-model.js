// The slot plan as the editor sees it (#12 slice 4): plain functions on a stored plan (docs/contract.md, "Plans"),
// no DOM and no network, so they can be tested alone. A plan is `{slots, playlist, screens}`: `slots` is one list or
// one list per day type, `playlist[type][slot]` is a screen id or a map from tomorrow's day type to one, and a screen
// of kind `screen` names a template, its blocks per data column and the art's vault word. Every function returns a
// new plan; the one it was given is never changed.
export const FREE = 'Free day';
export const TYPES = ['School day', 'Free day', 'School holidays', 'Public holiday', 'Day off'];
const clone = value => JSON.parse(JSON.stringify(value));
const slug = text => text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

// The information a screen can show, each as the blocks of wandbild/blocks.py that make it.
export const ITEMS = [
  { id: 'weather', label: 'Weather', make: () => [{ block: 'weather' }] },
  { id: 'today', label: 'Today', make: () => [{ block: 'today' }] },
  { id: 'timetables', label: 'Timetables', make: kids => timetables(kids, 'today') },
  { id: 'timetables-tomorrow', label: 'Timetables tomorrow', make: kids => timetables(kids, 'tomorrow') },
  { id: 'tomorrow', label: 'Tomorrow', make: () => [{ block: 'tomorrow' }] },
  { id: 'bin', label: 'Bin', make: () => [{ block: 'bin' }] },
  { id: 'birthdays', label: 'Birthdays', make: () => [{ block: 'birthday' }] },
  { id: 'joke', label: 'Joke', make: () => [{ block: 'joke' }] },
];
const timetables = (kids, day) => Array.from({ length: Math.min(Math.max(kids, 1), 4) }, (_, child) => ({ block: 'timetable', child, day }));
const itemOf = entry => entry.block === 'timetable' ? (entry.day === 'tomorrow' ? 'timetables-tomorrow' : 'timetables')
  : (ITEMS.find(item => item.make(1)[0].block === entry.block) || {}).id;
export const MAX_PER_COLUMN = 3;

export const hhmm = text => /^([01]\d|2[0-3]):[0-5]\d$/.test(text);

// The slots of a day type, as the server reads them: one list for all, or the type's own, or the Free day's.
export function slotsOf(plan, type) {
  const slots = plan.slots;
  return Array.isArray(slots) ? slots : (slots[type] || slots[FREE]);
}
export const typesOf = plan => Object.keys(plan.playlist);
export const baseTimes = plan => slotsOf(plan, typesOf(plan)[0]);
// Which day types have times of their own: the ones whose starts differ from the first column's.
export function ownTimes(plan) {
  const base = baseTimes(plan).map(s => s.start).join();
  return Object.fromEntries(typesOf(plan).map(type => [type, slotsOf(plan, type).map(s => s.start).join() !== base]));
}

// The text for a cell: what the TV does and the information shown.
export function describe(plan, id, templates = []) {
  const screen = plan.screens[id];
  if (!screen) return { mode: 'missing', label: id, items: [] };
  if (screen.kind === 'off') return { mode: 'off', label: 'TV off', items: [] };
  if (screen.kind === 'art-mode') return { mode: 'art', label: 'Art only', items: [] };
  if (screen.template) {
    const shape = templates.find(t => t.id === screen.template);
    const items = [...new Set((screen.blocks || []).flat().map(itemOf).filter(Boolean))].map(i => ITEMS.find(x => x.id === i).label);
    return { mode: 'info', label: shape ? templateLabel(shape) : screen.template, items, shape };
  }
  return { mode: 'page', label: screen.title || id, items: screen.sources || [] };
}
export function templateLabel(shape) {
  if (shape.art === '1') return 'Art, whole screen';
  const columns = shape.columns === 2 ? 'Half and half' : 'Art and the day';
  return `${columns}: art ${shape.art}, data in ${shape.columns} column${shape.columns === 1 ? '' : 's'}`;
}

// The cell's targets: one for a plain screen id, one per tomorrow's day type for a map (the Evening rule).
export function targets(cell) {
  return typeof cell === 'string' ? [{ key: null, id: cell }] : Object.entries(cell).map(([key, id]) => ({ key, id }));
}

// What an editor holds for one screen: the mode, the template and, per item, the data column it goes to (1 or more).
export function draftOf(plan, id, templates = []) {
  const screen = plan.screens[id] || {};
  const shown = describe(plan, id, templates);
  const area = {};
  (screen.blocks || []).forEach((column, index) => column.forEach(entry => { const item = itemOf(entry); if (item && !area[item]) area[item] = index + 1; }));
  return { mode: shown.mode === 'page' || shown.mode === 'missing' ? 'info' : shown.mode,
    template: screen.template || '', area, word: screen.word || 'sun' };
}

// The blocks per data column for a draft, or the sentence that says why it cannot be saved.
export function blocksOf(draft, shape, kids) {
  const columns = Array.from({ length: shape?.columns || 0 }, () => []);
  for (const item of ITEMS) {
    const column = draft.area[item.id];
    if (!column) continue;
    if (!columns[column - 1]) return { problem: `${item.label} goes to a data column this template does not have` };
    columns[column - 1].push(...item.make(kids));
  }
  const empty = columns.findIndex(column => !column.length);
  if (columns.length && empty >= 0) return { problem: `Data ${empty + 1} has no information` };
  const full = columns.findIndex(column => column.length > MAX_PER_COLUMN);
  if (full >= 0) return { problem: `Data ${full + 1} holds more than ${MAX_PER_COLUMN} blocks` };
  return { columns };
}

// The plan with the cell (type, slot, key) set to the draft. `key` is the tomorrow's-day-type key of a map cell.
export function withCell(plan, type, slot, key, draft, shape, kids) {
  const next = clone(plan);
  const place = id => {
    const cell = next.playlist[type][slot];
    if (key === null || typeof cell === 'string') next.playlist[type][slot] = id;
    else cell[key] = id;
  };
  if (draft.mode === 'art' || draft.mode === 'off') {
    const id = draft.mode === 'art' ? 'art-mode' : 'off';
    next.screens[id] = next.screens[id] || { kind: draft.mode === 'art' ? 'art-mode' : 'off', title: draft.mode === 'art' ? 'Art Mode' : 'TV off', sources: [], picture: null };
    place(id);
    return next;
  }
  const built = blocksOf(draft, shape, kids);
  if (built.problem) throw new Error(built.problem);
  const id = [slug(type), slug(slot), key ? slug(key) : ''].filter(Boolean).join('-');
  next.screens[id] = { kind: 'screen', title: `${slot}, ${type}`, sources: [], picture: null, template: draft.template,
    ...(built.columns.length ? { blocks: built.columns } : { blocks: [] }), word: draft.word || 'sun' };
  place(id);
  return next;
}

// Day types shown in the plan: add one (its column starts as a copy of the Free day's) or take one away.
export function withType(plan, type, shown) {
  const next = clone(plan);
  if (shown) {
    if (!next.playlist[type]) next.playlist[type] = clone(next.playlist[FREE]);
  } else if (type !== FREE) {
    delete next.playlist[type];
    if (!Array.isArray(next.slots)) delete next.slots[type];
  }
  return next;
}

// Starts: `own` is the day type whose own times are edited, or null for the first column's, which every day type
// that has no times of its own (not in `owned`) follows.
export function withStart(plan, own, slot, start, owned = []) {
  const next = clone(plan);
  const types = typesOf(next);
  const lists = Object.fromEntries(types.map(type => [type, clone(slotsOf(next, type))]));
  for (const type of own ? [own] : types.filter(t => t === types[0] || (!owned.includes(t) && slotsOf(next, t).map(s => s.start).join() === baseTimes(next).map(s => s.start).join()))) {
    const entry = lists[type].find(s => s.slot === slot);
    if (entry) entry.start = start;
  }
  next.slots = lists;
  return normaliseSlots(next);
}
// One list when no day type has times of its own; otherwise a list for every type that is shown.
export function normaliseSlots(plan) {
  const next = clone(plan);
  const types = typesOf(next);
  const lists = Object.fromEntries(types.map(type => [type, slotsOf(next, type)]));
  const same = types.every(type => lists[type].map(s => `${s.slot}@${s.start}`).join() === lists[types[0]].map(s => `${s.slot}@${s.start}`).join());
  next.slots = same ? clone(lists[types[0]]) : clone(lists);
  return next;
}

export function addSlot(plan, name, start) {
  const next = clone(plan);
  const types = typesOf(next);
  const lists = Object.fromEntries(types.map(type => [type, clone(slotsOf(next, type))]));
  for (const type of types) {
    const list = lists[type];
    const before = [...list].reverse().find(s => s.start < start) || list[list.length - 1];
    list.push({ slot: name, start });
    list.sort((a, b) => a.start < b.start ? -1 : 1);
    next.playlist[type][name] = clone(next.playlist[type][before.slot]);
  }
  next.slots = lists;
  return normaliseSlots(next);
}
export function removeSlot(plan, name) {
  const next = clone(plan);
  const types = typesOf(next);
  const lists = Object.fromEntries(types.map(type => [type, slotsOf(next, type).filter(s => s.slot !== name)]));
  for (const type of types) delete next.playlist[type][name];
  next.slots = lists;
  return normaliseSlots(next);
}
export function renameSlot(plan, from, to) {
  const next = clone(plan);
  const types = typesOf(next);
  const lists = Object.fromEntries(types.map(type => [type, clone(slotsOf(next, type)).map(s => ({ ...s, slot: s.slot === from ? to : s.slot }))]));
  for (const type of types) { next.playlist[type][to] = next.playlist[type][from]; delete next.playlist[type][from]; }
  next.slots = lists;
  return normaliseSlots(next);
}

// A sentence for what stops the slot list being saved, or ''.
export function problemWith(plan) {
  for (const type of typesOf(plan)) {
    const list = slotsOf(plan, type);
    if (!list.length) return 'A plan needs at least one slot';
    const names = new Set();
    for (let i = 0; i < list.length; i++) {
      if (!list[i].slot.trim()) return 'A slot needs a name';
      if (names.has(list[i].slot)) return `Two slots are called ${list[i].slot}`;
      names.add(list[i].slot);
      if (!hhmm(list[i].start)) return `${list[i].slot} needs a start like 06:00`;
      if (i && list[i].start <= list[i - 1].start) return `${list[i].slot} must start after ${list[i - 1].slot}`;
    }
  }
  return '';
}
