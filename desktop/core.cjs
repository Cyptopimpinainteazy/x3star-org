'use strict';

const path = require('node:path');
const { BrowserWindow, WebContentsView, dialog, ipcMain, session, shell } = require('electron');
const { allowedNavigation, trustedShell, validateCommand, workspaceUrl } = require('./policy.cjs');
const catalog = require('./platforms.cjs');
const SHELL_PATH = path.join(__dirname, 'ui', 'index.html');
const REMOTE_PREFERENCES = Object.freeze({
  nodeIntegration: false, nodeIntegrationInWorker: false, nodeIntegrationInSubFrames: false,
  contextIsolation: true, sandbox: true, webSecurity: true, allowRunningInsecureContent: false,
  webviewTag: false, navigateOnDragDrop: false
});

function createCompanion({ url = workspaceUrl(process.env.X3_WORKSPACE_URL), visible = true,
  services = catalog, fixtureOrigin = null, partitionPrefix = 'persist:x3star-' } = {}) {
  const appUrl = workspaceUrl(url);
  const items = [{ id: 'workspace', name: 'X3 workspace', url: appUrl }, ...services];
  const ids = new Set(items.map((item) => item.id));
  const views = new Map();
  const usedSessions = new Set();
  const popups = new Set();
  let activeId = null;
  let lastError = '';
  let closing = false;
  const win = new BrowserWindow({
    width: 1380, height: 920, minWidth: 900, minHeight: 620, show: visible,
    title: 'X3·STAR — connected workspace', backgroundColor: '#05050d',
    webPreferences: { ...REMOTE_PREFERENCES, preload: path.join(__dirname, 'preload.cjs') }
  });
  win.setMenuBarVisibility(false);
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (event) => event.preventDefault());

  function publish() {
    if (closing || win.isDestroyed() || !win.webContents.mainFrame) return;
    const view = views.get(activeId);
    const wc = view?.webContents;
    win.webContents.send('x3:state', {
      id: activeId, name: items.find((item) => item.id === activeId)?.name || '',
      url: wc?.getURL() || '', loading: Boolean(wc?.isLoading()), error: lastError,
      back: Boolean(wc?.navigationHistory.canGoBack()), forward: Boolean(wc?.navigationHistory.canGoForward()),
      openCount: views.size
    });
  }

  function layout() {
    const [width, height] = win.getContentSize();
    const view = views.get(activeId);
    if (view) view.setBounds({ x: 224, y: 112, width: Math.max(1, width - 224), height: Math.max(1, height - 144) });
  }

  function secureSession(ses) {
    if (usedSessions.has(ses)) return;
    usedSessions.add(ses);
    const grants = new Set();
    ses.setPermissionCheckHandler((_wc, permission, origin, details) => {
      const scope = permission === 'media' ? `${permission}:${details.mediaType || 'unknown'}` : permission;
      return grants.has(`${origin}|${scope}`);
    });
    ses.setPermissionRequestHandler(async (wc, permission, callback, details) => {
      let origin;
      try { origin = new URL(details.requestingUrl || wc.getURL()).origin; } catch { callback(false); return; }
      if (!['media', 'notifications'].includes(permission) || !allowedNavigation(origin, {
        workspaceOrigin: new URL(appUrl).origin, fixtureOrigin
      })) { callback(false); return; }
      if (!wc.isFocused() || closing) { callback(false); return; }
      const requested = permission === 'media' ? (details.mediaTypes || ['camera / microphone']).join(' and ') : 'notifications';
      const result = await dialog.showMessageBox(win, {
        type: 'question', title: 'Platform permission', message: `Allow ${origin} to use ${requested}?`,
        detail: 'This permission applies only to this platform session. Close the app to clear the permission decision.',
        buttons: ['Deny', 'Allow'], defaultId: 0, cancelId: 0, noLink: true
      });
      const allow = !closing && result.response === 1;
      if (allow) {
        if (permission === 'media') {
          for (const type of details.mediaTypes || []) grants.add(`${origin}|media:${type}`);
        } else grants.add(`${origin}|${permission}`);
      }
      callback(allow);
    });
    ses.on('will-download', (event) => {
      event.preventDefault();
      lastError = 'Downloads are not saved automatically. Use Open in browser for downloads.';
      publish();
    });
  }

  function guardRemote(contents, item, ses) {
    const options = { workspaceOrigin: item.id === 'workspace' ? new URL(appUrl).origin : null, fixtureOrigin };
    contents.on('will-navigate', (event, target) => {
      if (!allowedNavigation(target, options)) { event.preventDefault(); lastError = 'That navigation is not a supported secure web address.'; publish(); }
    });
    contents.on('will-redirect', (event, target) => {
      if (!allowedNavigation(target, options)) event.preventDefault();
    });
    contents.setWindowOpenHandler(({ url: target }) => {
      if (!allowedNavigation(target, options)) return { action: 'deny' };
      return { action: 'allow', overrideBrowserWindowOptions: {
        width: 620, height: 760, parent: win, autoHideMenuBar: true,
        webPreferences: { ...REMOTE_PREFERENCES, session: ses }
      } };
    });
    contents.on('did-create-window', (popup) => {
      popups.add(popup); guardRemote(popup.webContents, item, ses);
      const updateTitle = () => {
        try { popup.setTitle(`${item.name} · ${new URL(popup.webContents.getURL()).origin}`); } catch { /* Blank popup before initial navigation. */ }
      };
      popup.on('page-title-updated', (event) => { event.preventDefault(); updateTitle(); });
      popup.webContents.on('did-navigate', updateTitle);
      popup.on('closed', () => popups.delete(popup));
    });
    contents.on('will-attach-webview', (event) => event.preventDefault());
  }

  async function select(id) {
    if (!ids.has(id) || closing) throw new Error('Unknown platform.');
    if (activeId && views.has(activeId)) win.contentView.removeChildView(views.get(activeId));
    let view = views.get(id);
    const item = items.find((entry) => entry.id === id);
    let firstLoad = false;
    if (!view) {
      const ses = session.fromPartition(partitionPrefix + id);
      secureSession(ses);
      view = new WebContentsView({ webPreferences: { ...REMOTE_PREFERENCES, session: ses } });
      view.setBackgroundColor('#05050d');
      views.set(id, view); guardRemote(view.webContents, item, ses); firstLoad = true;
      for (const event of ['did-start-loading', 'did-stop-loading', 'did-navigate', 'did-navigate-in-page', 'page-title-updated']) {
        view.webContents.on(event, () => { if (id === activeId) publish(); });
      }
      view.webContents.on('did-fail-load', (_event, code, _description, _target, isMainFrame) => {
        if (isMainFrame && code !== -3 && id === activeId) {
          lastError = 'This service could not load. Reload or open it in your browser. Some providers restrict embedded clients.';
          publish();
        }
      });
      view.webContents.on('render-process-gone', () => {
        if (id === activeId) { lastError = 'This platform stopped responding. Select it again or reload.'; publish(); }
      });
    }
    activeId = id; lastError = '';
    win.contentView.addChildView(view); layout(); publish();
    if (firstLoad) {
      try { await view.webContents.loadURL(item.url); } catch { /* did-fail-load supplies a non-sensitive status. */ }
    }
    publish();
    return { selected: id };
  }

  function assertTrusted(event) {
    if (!trustedShell(event, win.webContents, SHELL_PATH)) throw new Error('Untrusted caller.');
  }
  const list = (event) => { assertTrusted(event); return items.map(({ id, name }) => ({ id, name })); };
  const command = async (event, payload) => {
    assertTrusted(event);
    const cmd = validateCommand(payload, ids);
    if (!cmd) throw new Error('Unsupported desktop command.');
    if (cmd.action === 'select') return select(cmd.id);
    const wc = views.get(activeId)?.webContents;
    if (!wc || wc.isDestroyed()) return { ok: false };
    if (cmd.action === 'back' && wc.navigationHistory.canGoBack()) wc.navigationHistory.goBack();
    if (cmd.action === 'forward' && wc.navigationHistory.canGoForward()) wc.navigationHistory.goForward();
    if (cmd.action === 'reload') { lastError = ''; wc.reload(); }
    if (cmd.action === 'external') {
      const target = wc.getURL();
      if (!allowedNavigation(target, { workspaceOrigin: new URL(appUrl).origin, fixtureOrigin })) throw new Error('Unsupported address.');
      await shell.openExternal(target);
    }
    return { ok: true };
  };
  ipcMain.handle('x3:list', list);
  ipcMain.handle('x3:command', command);
  win.webContents.on('did-finish-load', () => { publish(); });
  win.on('resize', layout);
  win.on('closed', () => {
    closing = true;
    ipcMain.removeHandler('x3:list'); ipcMain.removeHandler('x3:command');
    for (const popup of popups) if (!popup.isDestroyed()) popup.destroy();
    for (const view of views.values()) if (!view.webContents.isDestroyed()) view.webContents.close();
  });
  const ready = win.loadFile(SHELL_PATH).then(() => select('workspace'));
  return { win, ready, select, views, active: () => activeId, command };
}

module.exports = { createCompanion, REMOTE_PREFERENCES };
