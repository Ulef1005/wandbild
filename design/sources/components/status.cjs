// CO25 TV status (#64): the bar's markup for every state, shared by components/build.cjs and screens/build.cjs.
// bar(state, picture, remote): state is a key of STATES; picture is the <img> for a Wandbild screen; remote adds the #66 buttons (room only).
const BOX = { art: '<span class="art-mode">Art Mode</span>', off: '<span class="tv-off">Off</span>', tv: '<span class="tv-off">Normal TV</span>', unknown: '<span class="ph">Not known</span>', none: '<span class="ph">No answer</span>' };
const STATES = { // box, title, line, mismatch line, error
  screen: [null, 'School morning', 'Since 06:00 · TV answered 07:42'],
  art: [BOX.art, 'Art Mode', 'Since 08:00 · TV answered 09:14'],
  off: [BOX.off, 'TV off', 'Since 22:00 · TV answered 22:31'],
  tv: [BOX.tv, 'Normal TV, Wandbild waits', 'Since 19:12 · TV answered 19:40'],
  unknown: [BOX.unknown, 'Something else', 'Since 07:30 · TV answered 07:42'],
  mismatch: [BOX.art, 'Art Mode', 'Since 07:10 · TV answered 07:42', 'Not as planned: the playlist says School morning'],
  none: [BOX.none, 'The TV does not answer', 'Last answer 07:12. The preview still works.', '', true],
};
const bar = (k, picture, remote = true) => { const [b, t, l, m, e] = STATES[k], dis = k === 'tv' ? ' disabled' : '';
  return `<div class="status${e ? ' err" role="alert' : ''}"><section class="tvstate" aria-label="TV status"><div class="tv">${b || picture}</div><p><b>${t}</b><small>${l}</small>${m ? `<span class="off">${m}</span>` : ''}</p></section>${remote ? `<div class="remote" role="group" aria-label="Remote"><button class="btn"${dis}>${k === 'off' ? 'Screen on' : 'Screen off'}</button><button class="btn"${dis}>Show playlist</button><button class="btn"${dis}>Art Mode now</button>${dis ? '<p>Normal TV is on</p>' : ''}</div>` : ''}</div>`; };
module.exports = { STATES, bar };
