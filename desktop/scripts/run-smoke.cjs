'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const electron = require('electron');

(async () => {
  const state = fs.mkdtempSync(path.join(os.tmpdir(), 'x3star-desktop-'));
  const evidence = path.resolve(__dirname, '..', 'evidence');
  fs.mkdirSync(evidence, {recursive:true});
  const requests = [];
  const server = http.createServer((req,res) => {
    if (req.url === '/favicon.ico') {res.writeHead(204);res.end();return;}
    requests.push({path:req.url, cookie:req.headers.cookie || ''});
    const id = req.url.split('?')[0];
    if (id === '/a') res.setHeader('Set-Cookie','fixture_session=alpha; Path=/; Max-Age=600; HttpOnly; SameSite=Lax');
    if (id === '/b') res.setHeader('Set-Cookie','fixture_session=beta; Path=/; Max-Age=600; HttpOnly; SameSite=Lax');
    res.setHeader('Content-Type','text/html');
    res.end(`<!doctype html><html><head><title>Local desktop fixture</title></head><body style="background:#0e0e1c;color:#eef0ff;font:18px monospace;padding:60px"><p style="color:#7fe0ff">// LOCAL INTEGRATION FIXTURE</p><h1>Signed-in experiences.<br>One X3 workspace.</h1><p>Fixture page ${id}. This is not a live platform account.</p><script>fetch('/report?stage='+encodeURIComponent('${id}')+'&node='+typeof require+'&bridge='+typeof x3Desktop+'&process='+typeof process)</script></body></html>`);
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const port = server.address().port;
  const origin = `http://127.0.0.1:${port}`;
  const stages = [];
  try {
    for (const stage of [1,2]) {
      await new Promise((resolve,reject) => {
        const child=spawn(electron,[path.join(__dirname,'smoke-electron.cjs')],{env:{...process.env,
          DISPLAY:process.env.DISPLAY || ':1', X3_SMOKE_STATE:state,X3_SMOKE_ORIGIN:origin,
          X3_SMOKE_STAGE:String(stage),X3_SMOKE_EVIDENCE:evidence},stdio:['ignore','pipe','pipe']});
        let output='';child.stdout.on('data',b=>output+=b);child.stderr.on('data',b=>output+=b);
        const timeout=setTimeout(()=>{child.kill('SIGTERM');reject(new Error('Electron smoke timed out. '+output.slice(-2500)));},30000);
        child.on('exit',code=>{clearTimeout(timeout);if(code===0){stages.push(stage);resolve();}else reject(new Error(`Electron smoke stage ${stage} failed (${code}). ${output.slice(-5000)}`));});
      });
    }
    const isolation=requests.find(r=>r.path==='/b');assert.equal(isolation.cookie,'');
    const aVisits=requests.filter(r=>r.path==='/a');assert.equal(aVisits.length,2);assert.ok(aVisits[1].cookie.includes('fixture_session=alpha'));
    const alpha=requests.filter(r=>r.path==='/probe-a');assert.ok(alpha.length>=2);assert.ok(alpha.every(r=>r.cookie.includes('fixture_session=alpha')));
    const reports=requests.filter(r=>r.path.startsWith('/report?'));
    assert.ok(reports.length>=4);assert.ok(reports.every(r=>r.path.includes('node=undefined')&&r.path.includes('bridge=undefined')&&r.path.includes('process=undefined')));
    const report={result:'PASS',electron:require('electron/package.json').version,stages,checks:[
      'Actual Electron WebContentsViews run local HTTP fixture pages',
      'Platform sessions isolate cookies from the same-origin fixture on other platforms',
      'Switching away and back retains the same view and page state',
      'Persistent platform cookie survives full Electron process restart',
      'Remote content has no require, process or desktop bridge',
      'Remote WebContents cannot invoke the trusted desktop command handler',
      'Remote WebPreferences preserve sandbox, contextIsolation, webSecurity and disabled Node',
      'Desktop shell has all 20 platform launch destinations, lazily loaded'
    ],scope:'Local owned fixture only. No provider login, messages, media playback or platform compatibility is claimed.',captured_requests:requests.length};
    fs.writeFileSync(path.join(evidence,'smoke.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
  } finally {await new Promise(resolve=>server.close(resolve));fs.rmSync(state,{recursive:true,force:true});}
})().catch(error=>{console.error(error.message);process.exitCode=1;});
