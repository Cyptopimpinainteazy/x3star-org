'use strict';
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('x3Desktop', Object.freeze({
  list: () => ipcRenderer.invoke('x3:list'),
  command: (payload) => ipcRenderer.invoke('x3:command', payload),
  onState: (callback) => {
    if (typeof callback !== 'function') return;
    ipcRenderer.on('x3:state', (_event, state) => callback(state));
  }
}));
