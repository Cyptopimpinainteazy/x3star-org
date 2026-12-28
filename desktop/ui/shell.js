'use strict';
(async () => {
  const api = window.x3Desktop;
  const nav = document.getElementById('platforms');
  const status = document.getElementById('status');
  function error() { status.textContent = 'The desktop command failed. Select a platform or restart the app.'; status.classList.add('error'); }
  async function command(action, id) { try { await api.command({ action, id }); } catch { error(); } }
  api.onState((state) => {
    document.getElementById('name').textContent = state.name;
    document.getElementById('url').textContent = state.url || 'Loading…';
    document.getElementById('back').disabled = !state.back;
    document.getElementById('forward').disabled = !state.forward;
    document.getElementById('open-count').textContent = `${state.openCount} open session${state.openCount === 1 ? '' : 's'}`;
    status.textContent = state.error || (state.loading ? 'Loading this platform…' : 'Separate signed-in session. Sign in directly with the service; credentials stay with that website.');
    status.classList.toggle('error', Boolean(state.error));
    nav.querySelectorAll('button').forEach((button) => {
      if (button.dataset.id === state.id) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
  });
  try {
    for (const item of await api.list()) {
      const button = document.createElement('button'); button.textContent = item.name;
      button.dataset.id = item.id; button.addEventListener('click', () => command('select', item.id)); nav.append(button);
    }
  } catch { error(); }
  for (const action of ['back', 'forward', 'reload', 'external']) document.getElementById(action).addEventListener('click', () => command(action));
  document.getElementById('workspace-logo').addEventListener('click', (event) => { event.preventDefault(); command('select', 'workspace'); });
})();
