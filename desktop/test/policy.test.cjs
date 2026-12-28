'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { workspaceUrl, allowedNavigation, trustedShell, validateCommand } = require('../policy.cjs');
const platforms = require('../platforms.cjs');

test('workspace permits HTTPS deployments and loopback HTTP only', () => {
  assert.equal(workspaceUrl(), 'http://127.0.0.1:8010/workspace');
  assert.equal(workspaceUrl('https://x3.example/workspace'), 'https://x3.example/workspace');
  for (const value of ['http://evil.test/', 'file:///tmp/x', 'javascript:alert(1)', 'https://user:pass@example.com/', 'https://example.com/\n']) assert.throws(() => workspaceUrl(value));
});

test('remote navigation rejects privileged schemes and insecure remote content', () => {
  for (const url of ['file:///etc/passwd', 'javascript:alert(1)', 'data:text/html,bad', 'http://evil.test', 'http://127.0.0.1:8000', 'https://u:p@bigo.tv', 'https://bigo.tv\\evil.test/']) assert.equal(allowedNavigation(url), false, url);
  assert.equal(allowedNavigation('https://accounts.google.com/o/oauth2/auth'), true);
  assert.equal(allowedNavigation('http://127.0.0.1:8010/workspace', {workspaceOrigin:'http://127.0.0.1:8010'}), true);
});

test('desktop IPC trusts the exact shell main frame and no other frame', () => {
  const shellPath = path.resolve('ui/index.html');
  const frame = {url:pathToFileURL(shellPath).href};
  const contents = {mainFrame:frame};
  assert.equal(trustedShell({sender:contents,senderFrame:frame},contents,shellPath),true);
  assert.equal(trustedShell({sender:contents,senderFrame:{url:frame.url}},contents,shellPath),false);
  frame.url='https://evil.test';assert.equal(trustedShell({sender:contents,senderFrame:frame},contents,shellPath),false);
});

test('only fixed commands and known platform IDs are accepted', () => {
  const ids = new Set(['workspace', ...platforms.map(p=>p.id)]);
  assert.deepEqual(validateCommand({action:'select',id:'bigo'},ids),{action:'select',id:'bigo'});
  for (const cmd of [{action:'eval',code:'bad'}, {action:'select',id:'unknown'}, {action:'navigate',url:'file:///tmp'}, null, []]) assert.equal(validateCommand(cmd,ids),null);
  assert.equal(platforms.length,20);
  assert.equal(new Set(platforms.map(p=>p.id)).size,20);
  for (const item of platforms) assert.equal(allowedNavigation(item.url),true);
});
