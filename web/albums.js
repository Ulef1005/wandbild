// Photo albums from somewhere else, such as Immich: connect once, choose albums, and their photos hang.
import { html, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api, useLoad } from './api.js';
import { Button, Confirm, Group, Icon, Loading, Row, SettingsForm, Sheet, SwitchRow, attempt, go, say } from './ui.js';

const many = (number, word) => `${number} ${word}${number === 1 ? '' : 's'}`;

function summary(source) {
  if (!source.connected) return source.about;
  if (source.error) return source.error;
  if (source.running) return `Copying photo ${source.running.done + 1} of ${source.running.total}`;
  if (!source.at) return 'Looking for photos';
  return source.chosen.length ? `${many(source.photos, 'photo')} from ${many(source.chosen.length, 'album')}` : 'Choose the albums to show';
}

export function Albums({ open: wanted }) {
  const [data, error, reload] = useLoad('/albums', 3000);
  if (!data) return html`<${Loading} error=${error} reload=${reload} />`;
  const source = data.sources.find(item => item.id === wanted);
  const close = () => go('setup/albums');
  return html`<header class="top inner"><a class="back" href="#/setup"><${Icon} name="back" />Setup</a><h1>Photo albums</h1></header>
    <${Group} note="Choose albums, and their photos hang on your displays. New photos follow within the hour.">${data.sources.map(item => html`<${Row} key=${item.id} icon=${item.icon} title=${item.name} text=${summary(item)} alert=${Boolean(item.error)} onClick=${() => go(`setup/albums/${item.id}`)} />`)}<//>
    ${source && (source.connected ? html`<${Choose} key=${source.id} source=${source} reload=${reload} onClose=${close} />` : html`<${Connect} key=${source.id} source=${source} reload=${reload} onClose=${close} />`)}`;
}

function Connect({ source, reload, onClose, onDone }) {
  const [values, setValues] = useState(source.values);
  const [error, setError] = useState('');
  const save = async () => {
    setError('');
    try { await api('PUT', `/albums/${source.id}`, { settings: values }); await reload(); onDone?.(); } catch (problem) { setError(problem.message); }
  };
  return html`<${Sheet} title=${source.name} onClose=${onClose} action=${html`<${Button} kind="text strong" onClick=${save}>${source.connected ? 'Save' : 'Connect'}<//>`}>
    ${error && html`<p class="alert" role="alert">${error}</p>`}<${SettingsForm} fields=${source.settings} values=${values} kept=${source.secrets} onChange=${setValues} />
    <p class="note">Wandbild only reads there. It changes and deletes nothing.</p><//>`;
}

function Choose({ source, reload, onClose }) {
  const [data, error, again] = useLoad(`/albums/${source.id}`);
  const [picked, setPicked] = useState(null);
  const [screen, setScreen] = useState('');
  const [walls] = useLoad('/displays');
  const saved = source.chosen.map(album => album.id);
  const now = picked || data?.albums.filter(album => album.chosen).map(album => album.id) || saved;
  const changed = data && (now.length !== saved.length || now.some(id => !saved.includes(id)));
  const save = async () => {
    await api('PUT', `/albums/${source.id}/chosen`, { albums: now });
    say(now.length ? 'Saved. The photos are on their way.' : 'Saved.');
    onClose();
    await reload();
  };
  if (screen === 'connection') return html`<${Connect} source=${source} reload=${reload} onClose=${() => setScreen('')} onDone=${() => { setScreen(''); again(); }} />`;
  return html`<${Sheet} title=${source.name} onClose=${onClose} action=${changed && html`<${Button} kind="text strong" onClick=${save}>Save<//>`}>
    <p class="${source.error ? 'alert' : 'note'}" role="status">${source.running && html`<span class="spinner" /> `}${summary(source)}</p>
    ${walls?.displays.length > 0 && walls.displays.every(display => !display.shows_private) && html`<p class="alert">These photos are private, and no display shows private pictures. Turn that on under Displays.</p>`}
    ${!data ? html`<${Loading} error=${error} reload=${again} />` : !data.albums.length ? html`<p class="note">There are no albums yet. Make one in ${source.name}, or share one with the person whose key this is.</p>`
      : html`<${Group} title="Albums" note="Each album becomes a tag. A moment of your day can then ask for exactly these photos. When you turn an album off, its photos leave Wandbild and stay in ${source.name}.">${data.albums.map(album => html`<${SwitchRow} key=${album.id} title=${album.name} text=${many(album.count, 'item')} on=${now.includes(album.id)} onChange=${on => setPicked(on ? [...now, album.id] : now.filter(id => id !== album.id))} />`)}<//>`}
    ${source.refused.length > 0 && html`<details><summary>${many(source.refused.length, 'photo')} could not be read</summary><ul class="alert">${source.refused.slice(0, 20).map(text => html`<li key=${text}>${text}</li>`)}</ul></details>`}
    <${Group}><${Row} icon="undo" title="Look for new photos now" onClick=${() => attempt(async () => { await api('POST', `/albums/${source.id}/look`); say('Looking.'); await reload(); })} />
      <${Row} icon="key" title="Connection" text=${source.values.address} onClick=${() => setScreen('connection')} /><//>
    <${Button} kind="danger" onClick=${() => setScreen('leave')}>Disconnect ${source.name}<//>
    ${screen === 'leave' && html`<${Confirm} title=${`Disconnect ${source.name}?`} text="Its photos and the key are removed from Wandbild. The originals stay where they are." verb="Disconnect" onYes=${async () => { await api('DELETE', `/albums/${source.id}`); onClose(); await reload(); }} onClose=${() => setScreen('')} />`}<//>`;
}
