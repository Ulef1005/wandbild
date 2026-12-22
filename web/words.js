// The app's sentences about states, reasons and rules, in one place.
export const TOPICS = { season: 'Season', weather: 'Weather', time: 'Time of day', occasion: 'Occasion', people: 'People', subject: 'What it shows', shape: 'Shape' };
export const SHOWS = {
  art: ['Art', 'The picture alone'], art_info: ['Art and information', 'The picture with your cards beside it'],
  collage: ['Collage', 'Several pictures that belong together'],
  info: ['Information', 'Your cards alone'], rest: ['Rest', 'The display goes dark'], leave: ['Leave alone', 'Wandbild does nothing'],
};
export const RULES = {
  christmas: 'Christmas', halloween: 'Halloween', easter: 'Easter', birthday: 'Birthdays',
  snow: 'Snow', rain: 'Rain', storm: 'Thunderstorm', fog: 'Fog',
};
const MONTHS = 'January February March April May June July August September October November December'.split(' ');
export const monthDay = text => `${Number(text.slice(3))} ${MONTHS[Number(text.slice(0, 2)) - 1]}`;
export const time = iso => iso.slice(11, 16);
export const label = tag => { const words = tag.replaceAll('-', ' '); return words[0].toUpperCase() + words.slice(1); };
export const list = names => names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;

export function dayName(iso, today = new Date()) {
  const day = new Date(`${iso.slice(0, 10)}T12:00`);
  const ahead = Math.round((day - new Date(today.getFullYear(), today.getMonth(), today.getDate(), 12)) / 864e5);
  if (ahead === 0) return 'Today';
  if (ahead === 1) return 'Tomorrow';
  return day.toLocaleDateString('en-GB', ahead > 1 && ahead < 7 ? { weekday: 'long' } : { weekday: 'short', day: 'numeric', month: 'long' });
}
export const when = iso => dayName(iso) === 'Today' ? time(iso) : `${dayName(iso)} ${time(iso)}`;

export function ruleSentence(rule) {
  const tags = list(rule.tags.map(tag => `“${label(tag)}”`));
  let cause = rule.from && `From ${monthDay(rule.from)} to ${monthDay(rule.to)}`;
  if (rule.easter) cause = 'Around Easter';
  if (rule.fact === 'birthday') cause = 'When someone has a birthday';
  if (rule.fact === 'weather') cause = { snow: 'When it snows', rain: 'When it rains', storm: 'When there is a thunderstorm', fog: 'When it is foggy', sun: 'When the sun shines', clouds: 'When it is cloudy' }[rule.is];
  cause ||= rule.is ? `When ${rule.fact} is ${rule.is}` : `When ${rule.fact} has something to say`;
  return `${cause}, show pictures tagged ${tags}`;
}

export function why(reason, moment) {
  switch (reason?.kind) {
    case 'by_hand': return 'You chose it';
    case 'special_day': return 'Today is its day';
    case 'rule': return RULES[reason.rule] ? { snow: 'It is snowing', rain: 'It is raining', storm: 'There is a thunderstorm', fog: 'It is foggy', birthday: 'It is a birthday', christmas: 'It is Christmas time', easter: 'It is Easter time', halloween: 'It is Halloween' }[reason.rule] : 'One of your rules';
    case 'moment': return `It fits “${moment}”`;
    case 'any': return 'Not seen for a while';
    default: return '';
  }
}

/** What to say about a display: [short state, sentence, tone]. */
export function status(display) {
  const now = display.now || {};
  const until = now.until ? ` until ${when(now.until)}` : '';
  if (!display.enabled) return ['Paused', 'Wandbild does not use this display.', 'quiet'];
  if (display.needs === 'missing') return ['Not installed', 'The add-on for this display is missing.', 'alert'];
  if (display.needs === 'pairing') return ['Not connected yet', 'Allow Wandbild once on the TV itself.', 'alert'];
  switch (now.state) {
    case 'showing': return ['Now', `On the wall${until}`, 'good'];
    case 'in_use': return ['In use', 'Someone is watching. Wandbild leaves it alone.', 'quiet'];
    case 'waking': return ['Waking up', 'It is being switched on.', 'quiet'];
    case 'off_by_hand': return ['Off', 'Someone switched it off, so it stays off. Turn it on to bring the art back.', 'quiet'];
    case 'resting': case 'going_to_sleep': case 'rest': return ['Resting', `Dark${until}`, 'quiet'];
    case 'turned_on_by_hand': return ['Left alone', 'Someone turned it on during its rest.', 'quiet'];
    case 'chosen_by_hand': return ['Left alone', 'Someone chose another picture on the display. Wandbild continues with the next moment.', 'quiet'];
    case 'left_alone': return now.why?.kind === 'no_pictures' ? ['No picture', 'No picture may hang here yet. Add some in Art.', 'alert'] : ['Left alone', `Wandbild does nothing here${until}.`, 'quiet'];
    case 'no_answer': return ['No answer', 'It may be unplugged or out of the network.', 'alert'];
    case 'does_not_wake': return ['Does not wake', 'It was asked three times. Turn it on once by hand.', 'alert'];
    case 'sleep_failed': return ['Does not go dark', 'It did not take the command.', 'alert'];
    case 'failed': case 'render_failed': return ['Problem', now.error || 'Something went wrong. Wandbild tries again.', 'alert'];
    default: return ['One moment', 'Wandbild is looking at the display.', 'quiet'];
  }
}
