// A web screen: asks every ten seconds what to show, and fades to it. A lost connection keeps the picture.
const base = location.pathname.replace(/\/$/, '');
let [back, front] = [document.getElementById('a'), document.getElementById('b')];
let shown = null;

async function look() {
  const now = await (await fetch(`${base}/now`)).json();
  if (now.show === 'nothing') {
    front.classList.remove('on');
    shown = null;
  } else if (now.picture && now.picture !== shown) {
    back.src = `${base}/${now.picture}.jpg`;
    await back.decode();
    back.classList.add('on');
    front.classList.remove('on');
    [back, front] = [front, back];
    shown = now.picture;
  }
}

async function loop() {
  try { await look(); } catch { /* tried again */ }
  setTimeout(loop, 10_000);
}
loop();

const awake = () => navigator.wakeLock?.request('screen').catch(() => {}); // keeps a tablet from going to sleep
document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && awake());
document.addEventListener('click', () => { awake(); document.documentElement.requestFullscreen?.().catch(() => {}); });
awake();
