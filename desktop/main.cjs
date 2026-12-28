'use strict';
const { app } = require('electron');
const { createCompanion } = require('./core.cjs');
app.setName('X3Star');
let companion;
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.whenReady().then(() => { companion = createCompanion(); });
  app.on('second-instance', () => { if (companion?.win) { companion.win.show(); companion.win.focus(); } });
  app.on('window-all-closed', () => app.quit());
}
