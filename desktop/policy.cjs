'use strict';

const { pathToFileURL } = require('node:url');

function parseWebUrl(value) {
  if (typeof value !== 'string' || value.length > 4096 || /[\u0000-\u0020\u007f\\]/u.test(value)) return null;
  try {
    const url = new URL(value);
    if (url.username || url.password || !['https:', 'http:'].includes(url.protocol)) return null;
    return url;
  } catch { return null; }
}

function isLoopback(hostname) {
  return ['localhost', '127.0.0.1', '[::1]'].includes(hostname);
}

function workspaceUrl(value = 'http://127.0.0.1:8010/workspace') {
  const url = parseWebUrl(value);
  if (!url || (url.protocol === 'http:' && !isLoopback(url.hostname))) {
    throw new Error('X3_WORKSPACE_URL must be HTTPS or loopback HTTP.');
  }
  return url.href;
}

function allowedNavigation(value, { workspaceOrigin = null, fixtureOrigin = null } = {}) {
  const url = parseWebUrl(value);
  if (!url) return false;
  return url.protocol === 'https:' || (url.protocol === 'http:' &&
    (url.origin === workspaceOrigin || url.origin === fixtureOrigin) && isLoopback(url.hostname));
}

function trustedShell(event, contents, shellPath) {
  return Boolean(event && event.sender === contents && event.senderFrame === contents.mainFrame &&
    event.senderFrame.url === pathToFileURL(shellPath).href);
}

function validateCommand(payload, serviceIds) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return null;
  if (payload.action === 'select' && serviceIds.has(payload.id)) return { action: 'select', id: payload.id };
  if (['back', 'forward', 'reload', 'external'].includes(payload.action)) return { action: payload.action };
  return null;
}

module.exports = { parseWebUrl, workspaceUrl, allowedNavigation, trustedShell, validateCommand };
