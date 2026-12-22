// Your home, Backup: download one file with everything, and put it back.
import { html, useEffect, useRef, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api, sendBackup } from './api.js';
import { Button, Confirm, Field, Group, Row, Sheet } from './ui.js';

const day = text => { const when = new Date(text); return Number.isNaN(when.getTime()) ? text : when.toLocaleString([], { dateStyle: 'long', timeStyle: 'short' }); };
const wait = ms => new Promise(done => { setTimeout(done, ms); });

export function Backup() {
  const [open, setOpen] = useState('');
  return html`<${Group} title="Backup" note="One file with your pictures, settings and your own add-ons.">
      <${Row} icon="down" title="Download a backup" onClick=${() => setOpen('save')} />
      <${Row} icon="up" title="Restore a backup" text="Replaces everything here" onClick=${() => setOpen('restore')} /><//>
    ${open === 'save' && html`<${Save} onClose=${() => setOpen('')} />`}
    ${open === 'restore' && html`<${Restore} onClose=${() => setOpen('')} />`}`;
}

const Password = ({ value, onInput }) => html`<div class="form"><${Field} label="Your password" type="password" autocomplete="current-password" value=${value} onInput=${onInput} /></div>`;

function Save({ onClose }) {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const download = async () => {
    setError('');
    try {
      const { ticket } = await api('POST', '/backup', { password });
      Object.assign(document.createElement('a'), { href: `/api/v1/backup?ticket=${ticket}`, download: '' }).click();
      onClose();
    } catch (problem) { setError(problem.message); }
  };
  return html`<${Sheet} title="Download a backup" onClose=${onClose}>
    <p>The file is not encrypted. It holds your private pictures, your keys and the pairing of your displays. Whoever has it can use them, so keep it in a safe place.</p>
    ${error && html`<p class="alert" role="alert">${error}</p>`}
    <${Password} value=${password} onInput=${setPassword} />
    <${Button} kind="main" disabled=${!password} onClick=${download}>Download<//><//>`;
}

function Restore({ onClose }) {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [sent, setSent] = useState(null); // 0 to 1
  const [found, setFound] = useState(null);
  const [asking, setAsking] = useState(false);
  const [state, setState] = useState('');
  const input = useRef();
  const ticket = useRef('');
  const upload = useRef();
  useEffect(() => () => upload.current?.abort(), []);
  const start = async file => {
    setError('');
    try {
      ticket.current = (await api('POST', '/backup', { password })).ticket;
      setSent(0);
      setFound(await sendBackup(file, ticket.current, setSent, request => { upload.current = request; }));
    } catch (problem) { setError(problem.message); }
    setSent(null);
  };
  const restore = async () => {
    try {
      ticket.current = (await api('POST', '/backup', { password })).ticket; // the check of a large file can outlast the first one
      const { restarts } = await api('POST', '/restore/now', { id: found.id }, { 'X-Ticket': ticket.current });
      setState(restarts ? 'busy' : 'stopped');
      if (!restarts) return;
      const end = Date.now() + 180000;
      while (Date.now() < end) {
        await wait(3000);
        try {
          const answer = await fetch('/api/v1/state', { signal: AbortSignal.timeout(8000) }); // the old one still knows this browser, the new one does not
          if (answer.ok && !(await answer.json()).signed_in) { location.reload(); return; }
        } catch { /* still starting */ }
      }
      setState('late');
    } catch (problem) { setError(problem.message); }
  };
  if (state) return html`<${Sheet} title="Restore a backup" onClose=${onClose}><p role="status">${state === 'busy' ? 'Wandbild starts again with your backup. This page opens by itself.' : state === 'late' ? 'Wandbild has not answered for three minutes. Look at its computer: the log says why, and what was there before is in the folder before-restore.' : 'Start Wandbild again on its computer. It puts the backup in place while it starts.'}</p><//>`;
  return html`<${Sheet} title="Restore a backup" onClose=${onClose}>
    ${error && html`<p class="alert" role="alert">${error}</p>`}
    ${found ? html`<p><strong>This backup is whole.</strong> It was made on ${day(found.made)} and has ${found.pictures} ${found.pictures === 1 ? 'picture' : 'pictures'}.</p>
        <p>It replaces your pictures, settings and password. What is here now is moved to the folder <code>before-restore</code>.</p>
        ${found.add_ons > 0 && html`<p>Its own add-ons are programs, so they are not switched on. You find them in the folder <code>restored-add-ons</code>.</p>`}
        <${Button} kind="danger" onClick=${() => setAsking(true)}>Restore<//>`
      : html`<p>Wandbild checks the whole file first. Nothing changes until you say yes.</p>
        <${Password} value=${password} onInput=${setPassword} />
        ${sent === null ? html`<${Button} kind="main" disabled=${!password} onClick=${() => input.current.click()}>Choose the backup<//>`
          : html`<p role="status">${sent < 1 ? `Sending, ${Math.floor(sent * 100)} %` : 'Checking'}</p><progress value=${sent} max="1" aria-label="Sending the backup" />`}
        <input ref=${input} type="file" accept=".tar" hidden onChange=${event => { const [file] = event.target.files; event.target.value = ''; if (file) start(file); }} />`}
    ${asking && html`<${Confirm} title="Replace everything?" text="Your displays, plan and pictures change to those of the backup. Everyone signs in again, with the password of that time." verb="Restore" onYes=${restore} onClose=${() => setAsking(false)} />`}<//>`;
}
