// The door: the first run in three small steps, and the sign-in afterwards.
import { html, useState } from '/vendor/htm-preact-3.1.1.module.js';
import { api } from './api.js';
import { Button, Field, SwitchRow, go } from './ui.js';

export function Welcome({ state, onDone }) {
  return html`<main class="door"><div class="door-in"><img src="/brand/mark.svg" alt="" width="72" height="72" />
    ${state.set_up ? html`<${SignIn} onDone=${onDone} />` : html`<${First} state=${state} onDone=${onDone} />`}</div></main>`;
}

function SignIn({ onDone }) {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const enter = async () => { try { await api('POST', '/session', { password }); await onDone(); } catch (problem) { setError(problem.message); } };
  return html`<h1>Wandbild</h1><form onSubmit=${event => event.preventDefault()}>
    <${Field} label="Password" type="password" autocomplete="current-password" autofocus value=${password} onInput=${setPassword} />
    ${error && html`<p class="alert" role="alert">${error}</p>`}<${Button} kind="main" type="submit" disabled=${!password} onClick=${enter}>Sign in<//></form>`;
}

function First({ state, onDone }) {
  const [password, setPassword] = useState('');
  const [paintings, setPaintings] = useState(true);
  const [error, setError] = useState('');
  if (!state.at_home) return html`<h1>Wandbild</h1><p>Open this page on your home network to set Wandbild up.</p>`;
  const begin = async () => {
    try {
      await api('POST', '/setup', { password, paintings, language: navigator.language });
      go('today');
      await onDone();
    } catch (problem) { setError(problem.message); }
  };
  return html`<h1>Your home is a gallery</h1><p>Wandbild hangs your own pictures and great paintings on the displays you already have, and changes them through the day.</p>
    <form onSubmit=${event => event.preventDefault()}>
      <${Field} label="Choose a password" type="password" autocomplete="new-password" value=${password} onInput=${setPassword} help="At least 8 characters. Everyone in your home uses the same one." />
      <div class="rows"><${SwitchRow} title="Start with 30 paintings" text="From Monet to Mondrian, free to use" on=${paintings} onChange=${setPaintings} /></div>
      ${error && html`<p class="alert" role="alert">${error}</p>`}
      <${Button} kind="main" type="submit" disabled=${password.length < 8} onClick=${begin}>Open the gallery<//>
      ${paintings && html`<p class="note">Hanging the paintings takes about half a minute.</p>`}</form>`;
}
