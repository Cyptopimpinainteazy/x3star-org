'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { app } = require('electron');
const { createCompanion } = require('../core.cjs');
const {spawnSync}=require('node:child_process');
const catalog=require('../platforms.cjs');
app.setPath('userData',process.env.X3_SMOKE_STATE);
app.setName('X3StarSmoke');
// Deterministic fixture rendering on hosts without an accessible GPU device.
app.disableHardwareAcceleration();
app.whenReady().then(async()=>{
  const origin=process.env.X3_SMOKE_ORIGIN;
  const companion=createCompanion({url:origin+'/workspace',visible:false,fixtureOrigin:origin,
    services:catalog.map(item=>({...item,url:item.id==='bigo'?origin+'/a':item.id==='tiktok'?origin+'/b':item.url}))});
  await companion.ready;
  assert.equal((await companion.win.webContents.executeJavaScript('window.x3Desktop.list()')).length,21);
  assert.equal(companion.views.size,1);
  if(process.env.X3_SMOKE_STAGE==='1'){
    await companion.select('bigo');const first=companion.views.get('bigo');
    const preferences=first.webContents.getLastWebPreferences();
    for(const name of ['sandbox','contextIsolation','webSecurity'])assert.equal(preferences[name],true,name);
    assert.equal(preferences.nodeIntegration,false);assert.equal(preferences.preload,undefined);
    await assert.rejects(()=>companion.command({sender:first.webContents,senderFrame:first.webContents.mainFrame},{action:'select',id:'workspace'}),/Untrusted caller/);
    await companion.select('tiktok');await companion.select('bigo');assert.equal(companion.views.get('bigo'),first);
    await first.webContents.loadURL(origin+'/probe-a');
    await first.webContents.session.flushStorageData();
    await new Promise(resolve=>setTimeout(resolve,250));
    // Show only the owned fixture window briefly to create a composited surface.
    companion.win.showInactive();await new Promise(resolve=>setTimeout(resolve,500));
    const image=await companion.win.capturePage();fs.writeFileSync(path.join(process.env.X3_SMOKE_EVIDENCE,'desktop-shell.png'),image.toPNG());
    const handle=companion.win.getNativeWindowHandle().readUInt32LE(0);
    const capture=spawnSync('import',['-window',String(handle),path.join(process.env.X3_SMOKE_EVIDENCE,'desktop-native.png')],{env:process.env});
    if(capture.error || capture.status!==0)console.warn('Native test-window screenshot unavailable; shell snapshot retained.');
    companion.win.hide();
  }else{
    await companion.select('bigo');await companion.views.get('bigo').webContents.loadURL(origin+'/probe-a');
  }
  await new Promise(resolve=>setTimeout(resolve,250));
  companion.win.destroy();app.quit();
}).catch(error=>{console.error(error.stack);app.exit(1);});
