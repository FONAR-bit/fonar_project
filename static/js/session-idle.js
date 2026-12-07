/* The server is authoritative. Status polling never renews the session.
   Real input sends a CSRF-protected activity signal, including while editing. */
(() => {
  const script = document.currentScript;
  const statusURL = script.dataset.status;
  const activityURL = script.dataset.activity;
  const loginURL = script.dataset.login;
  let busy = false, dirty = false, expired = false, deadline = Date.now() + 600000;
  let lastSent = 0, checkTimer;
  const cover = document.createElement('div');
  cover.setAttribute('role', 'status');
  cover.textContent = 'Verificando sesión…';
  cover.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:#fff;color:#15334b;display:grid;place-items:center;font:18px system-ui';
  const mask = () => { if (!cover.isConnected) document.body.appendChild(cover); };
  const leave = () => { expired = true; mask(); window.location.replace(loginURL + '?expired=1'); };
  const csrf = () => {
    const cookie = document.cookie.split('; ').find(c => c.startsWith('csrftoken='));
    return cookie ? decodeURIComponent(cookie.slice(10)) : document.querySelector('[name=csrfmiddlewaretoken]')?.value || '';
  };
  async function check(activity = false) {
    if (busy || expired) return;
    busy = true;
    try {
      const response = await fetch(activity ? activityURL : statusURL, {
        method: activity ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store',
        headers: activity ? {'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest'} : {'X-Requested-With': 'XMLHttpRequest'}
      });
      if (response.status === 401) { leave(); return; }
      if (!response.ok) { if (Date.now() >= deadline) mask(); return; }
      const data = await response.json();
      deadline = Date.now() + Math.max(0, data.remaining) * 1000;
      cover.remove();
      clearTimeout(checkTimer);
      checkTimer = setTimeout(() => { mask(); check(false); }, Math.max(100, deadline - Date.now() + 100));
    } catch (_) {
      // Do not expose an old financial screen while offline after its deadline.
      if (Date.now() >= deadline) {
        mask(); cover.textContent = 'Conéctate a internet para verificar tu sesión.';
      }
    } finally { busy = false; }
  }
  function activity(event) {
    if (!event.isTrusted || document.hidden || expired || Date.now() >= deadline) return;
    dirty = true;
    if (Date.now() - lastSent >= 15000) {
      lastSent = Date.now(); dirty = false; check(true);
    }
  }
  ['pointerdown', 'keydown', 'input', 'touchstart', 'scroll'].forEach(name =>
    document.addEventListener(name, activity, {passive: true, capture: true}));
  setInterval(() => {
    if (document.hidden || expired) return;
    if (Date.now() >= deadline) { mask(); check(false); return; }
    const send = dirty; dirty = false;
    if (send) lastSent = Date.now();
    check(send);
  }, 15000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) { if (Date.now() >= deadline) mask(); check(false); }
  });
  window.addEventListener('pageshow', event => { if (event.persisted) mask(); check(false); });
  window.addEventListener('online', () => check(false));
  check(false);
})();
