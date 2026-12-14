// What a display shows, as words (CO25): the state, its line and whether it is an error. `describe` reads one display's
// status row and does nothing else: no DOM and no network. The look is CO25's, approved as S5 with PP06 and PP07.
const time = iso => (iso ? iso.slice(11, 16) : '');
const WORDS = { art: 'Art Mode', off: 'TV off' };

// One display's state. titles maps a screen id to its title, from the preview's timeline.
export function describe(tv, titles = {}, previewFailed = false) {
  const name = id => (Object.hasOwn(titles, id) && titles[id]) || (Object.hasOwn(WORDS, id) && WORDS[id]) || id;
  // A time that is not known is left out, never shown as a word (design, 2026-12-09).
  const since = [tv.since && `Since ${time(tv.since)}`, tv.last_answer && `TV answered ${time(tv.last_answer)}`]
    .filter(Boolean).join(' · ');
  const works = previewFailed ? '' : 'The preview still works.';  // only when it is true
  if (tv.shown === 'never') return { loading: true };  // before the first check: the loading box, no lines
  if (tv.shown === 'no-answer' || tv.stale) {
    const last = tv.last_answer ? `Last answer ${time(tv.last_answer)}.` : '';
    return { box: 'none', title: 'The TV does not answer', line: [last, works].filter(Boolean).join(' '), error: true };
  }
  const mismatch = tv.mismatch ? `Not as planned: the playlist says ${name(tv.screen_expected)}` : '';
  if (tv.shown === 'tv') return { box: 'tv', title: 'Normal TV, Wandbild waits', line: since };
  if (tv.shown === 'unknown') return { box: 'unknown', title: 'Something else', line: since, mismatch };
  if (tv.shown === 'art' || tv.shown === 'off') return { box: tv.shown, title: name(tv.shown), line: since, mismatch };
  return { box: null, title: name(tv.shown), line: since, mismatch, picture: tv.picture };
}
