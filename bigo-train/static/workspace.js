/* Personal workspace. Provider text is always rendered with textContent. */
(function () {
  'use strict';
  const root = document.querySelector('.workspace');
  if (!root) return;
  const view = root.dataset.view;
  const notice = document.querySelector('#workspace-notice');
  const $ = (selector) => document.querySelector(selector);
  function node(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = String(text);
    return el;
  }
  function tell(text, error = false) {
    notice.textContent = text;
    notice.hidden = false;
    notice.classList.toggle('notice-error', error);
  }
  async function api(url, data) {
    const response = await fetch(url, {
      credentials: 'same-origin', headers: {Accept: 'application/json'},
      ...(data ? {method: 'POST', body: data} : {}),
    });
    let body;
    try { body = await response.json(); }
    catch (_) { throw new Error('The server did not return a usable response. Please try again.'); }
    if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'This request could not be completed.');
    return body;
  }
  function action(label, handler, className = 'button button-outline button-small') {
    const button = node('button', className, label);
    button.type = 'button';
    button.addEventListener('click', async () => {
      button.disabled = true;
      try { await handler(); }
      catch (error) { tell(error.message, true); }
      finally { button.disabled = false; }
    });
    return button;
  }
  function link(text, url) {
    const a = node('a', 'text-link', text);
    a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer';
    return a;
  }
  function date(value) {
    if (!value) return '';
    const d = new Date(typeof value === 'number' ? value * 1000 : value);
    return Number.isNaN(d.valueOf()) ? '' : d.toLocaleString();
  }
  let savedSources = [];
  async function reloadSources() {
    savedSources = (await api('/api/workspace/sources')).sources;
    if (view === 'feed') renderFeedSources();
    if (view === 'watch') renderWatchSources();
  }
  document.querySelectorAll('.source-form').forEach((form) => {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const button = form.querySelector('button'); button.disabled = true;
      try {
        await api('/api/workspace/sources', new FormData(form));
        form.querySelector('[name=value]').value = '';
        await reloadSources();
        if (view === 'feed') await loadFeed();
        tell('Saved to your workspace.');
      } catch (error) { tell(error.message, true); }
      finally { button.disabled = false; }
    });
  });
  async function removeSource(source) {
    await api('/api/workspace/sources/' + source.id + '/remove', new FormData());
    await reloadSources();
    if (view === 'feed') await loadFeed();
    tell('Source removed from your workspace.');
  }
  function renderFeedSources() {
    const target = $('#feed-sources'); target.replaceChildren();
    savedSources.filter(s => s.platform === 'bluesky').forEach(source => {
      const chip = node('div', 'source-chip'); chip.append(node('span', '', source.identifier));
      chip.append(action('Remove', () => removeSource(source), 'text-link plain-button'));
      target.append(chip);
    });
  }
  let feedEpoch = 0;
  async function loadFeed() {
    const epoch = ++feedEpoch;
    const authors = savedSources.filter(s => s.platform === 'bluesky');
    const target = $('#feed-posts');
    if (!authors.length) { target.replaceChildren(node('p', 'muted', 'Add a public Bluesky author to start your feed.')); return; }
    target.replaceChildren(node('p', 'muted', 'Loading your authors…'));
    const posts = new Map(); const errors = []; let index = 0;
    async function worker() {
      while (index < authors.length) {
        const author = authors[index++];
        try {
          const result = await api('/api/connectors/bluesky/feed?actor=' + encodeURIComponent(author.identifier));
          result.posts.forEach(post => posts.set(post.id, post));
        } catch (error) { errors.push(author.identifier + ': ' + error.message); }
      }
    }
    await Promise.all(Array.from({length: Math.min(4, authors.length)}, worker));
    if (epoch !== feedEpoch) return;
    target.replaceChildren();
    if (errors.length) target.append(node('p', 'notice notice-error', errors.join('\n')));
    const sorted = [...posts.values()].sort((a,b) => (Date.parse(b.created_at)||0) - (Date.parse(a.created_at)||0));
    sorted.slice(0, 200).forEach(post => {
      const card = node('article', 'feed-post');
      card.append(node('strong', '', post.author));
      card.append(node('div', 'post-meta', 'Bluesky · @' + post.handle + ' · ' + date(post.created_at)));
      card.append(node('p', '', post.text));
      card.append(link('View original on Bluesky ↗', post.url)); target.append(card);
    });
    if (!sorted.length && !errors.length) target.append(node('p', 'muted', 'No public text posts were returned.'));
  }
  function renderWatchSources() {
    const target = $('#watch-sources'); target.replaceChildren();
    const items = savedSources.filter(s => s.platform !== 'bluesky');
    if (!items.length) target.append(node('p', 'muted', 'Save a public video or Twitch channel to watch here.'));
    items.forEach(source => {
      const card = node('article', 'watch-card');
      card.append(node('p', 'eyebrow', '// ' + (source.platform === 'youtube' ? 'YouTube video' : 'Twitch channel')));
      card.append(node('h3', '', source.label));
      const controls = node('div', 'actions'); const players = node('div');
      controls.append(action('Load player', () => {
        if (source.platform === 'twitch' && card.clientWidth < 432) {
          tell('Twitch requires a player at least 400 pixels wide. Use a wider window or open the channel.'); return;
        }
        const iframe = node('iframe', 'player-frame'); iframe.src = source.embed_url;
        iframe.title = source.label + ' player'; iframe.allow = 'encrypted-media; fullscreen; picture-in-picture';
        iframe.allowFullscreen = true; iframe.referrerPolicy = 'strict-origin-when-cross-origin';
        players.replaceChildren(iframe);
      }));
      if (source.chat_url) controls.append(action('Load Twitch chat', () => {
        if (players.querySelector('.chat-frame')) return;
        const frame = node('iframe', 'chat-frame'); frame.src = source.chat_url;
        frame.title = source.label + ' Twitch chat'; frame.referrerPolicy = 'strict-origin-when-cross-origin';
        players.append(frame);
      }));
      controls.append(action('Close players', () => players.replaceChildren()));
      controls.append(action('Remove', () => removeSource(source)));
      card.append(controls, link('Open on ' + (source.platform === 'youtube' ? 'YouTube' : 'Twitch') + ' ↗', source.url));
      card.append(node('p', 'small muted', 'If the provider does not allow this content to play here, open the original. Chat uses your Twitch session and may require signing in there.'));
      card.append(players); target.append(card);
    });
  }
  async function loadConnection() {
    const status = (await api('/api/connectors/status')).bluesky;
    $('#bluesky-state').textContent = status.connected ? 'Connected' : 'Not connected';
    $('#bluesky-detail').textContent = status.connected ? 'Connected as @' + status.handle :
      (status.configured ? 'Connect to read your Bluesky conversations, reply and publish.' : 'Public feeds work now. The server operator must configure encrypted connector storage before account sign-in is available.');
    $('#bluesky-connect').hidden = status.connected || !status.configured;
    $('#bluesky-disconnect').hidden = !status.connected;
  }
  if (view === 'connections') {
    $('#bluesky-connect').addEventListener('submit', async event => {
      event.preventDefault(); const form = event.currentTarget; const button = form.querySelector('button'); button.disabled = true;
      const data = new FormData(form); $('#bluesky-password').value = '';
      try { await api('/account/connectors/bluesky', data); await loadConnection(); tell('Bluesky connected. Open Feed or Inbox to continue.'); }
      catch (error) { tell(error.message, true); }
      finally { button.disabled = false; }
    });
    $('#bluesky-disconnect').addEventListener('click', async () => {
      try { await api('/account/connectors/bluesky/disconnect', new FormData()); await loadConnection(); tell('Bluesky disconnected from X3·STAR. You can also revoke the app password in Bluesky.'); }
      catch (error) { tell(error.message, true); }
    });
    loadConnection().catch(error => tell(error.message, true));
  }
  if (view === 'feed' || view === 'watch') reloadSources().then(() => view === 'feed' ? loadFeed() : null).catch(error => tell(error.message, true));
  if (view === 'feed') {
    $('#refresh-feed').addEventListener('click', () => loadFeed().catch(error => tell(error.message, true)));
    $('#publish-form').addEventListener('submit', async event => {
      event.preventDefault(); const form = event.currentTarget; const button = form.querySelector('button'); button.disabled = true;
      try { await api('/api/connectors/bluesky/posts',new FormData(form)); form.reset(); tell('Published to your connected Bluesky account.'); }
      catch (error) { tell(error.message, true); }
      finally { button.disabled = false; }
    });
  }
  if (view !== 'inbox') return;
  let active = null; let before = null; let threadsEpoch = 0; let loadingMessages = false; let messagesEpoch = 0;
  let blockedByMe = false;
  const drafts = new Map(); const pendingNonces = new Map(); const readCursors = new Map();
  const identity = item => item ? item.provider + ':' + item.id : '';
  function endpoint(item) { return item.provider === 'x3' ? '/api/inbox/threads/' + item.id : '/api/connectors/bluesky/conversations/' + encodeURIComponent(item.id); }
  function saveDraft() { if (active) drafts.set(identity(active), $('#message-text').value); }
  async function loadThreads() {
    const epoch = ++threadsEpoch;
    const provider = $('#inbox-provider').value;
    try {
      const data = await api(provider === 'x3' ? '/api/inbox/threads' : '/api/connectors/bluesky/conversations');
      if (epoch !== threadsEpoch || provider !== $('#inbox-provider').value) return;
      const list = provider === 'x3' ? data.threads : data.conversations;
      const target = $('#thread-list'); target.replaceChildren();
      if (!list.length) target.append(node('p', 'small muted', 'No recent conversations.'));
      list.forEach(item => {
        item.provider = provider;
        const button = node('button', 'thread-item'); button.type = 'button';
        button.setAttribute('aria-pressed', String(identity(active) === identity(item)));
        button.append(node('strong', '', item.title || item.username));
        button.append(node('p', '', item.last_message || 'No messages yet'));
        button.append(node('span', 'tag', (provider === 'x3' ? 'X3·STAR' : 'Bluesky') + (item.unread_count ? ' · ' + item.unread_count + ' unread' : '')));
        button.addEventListener('click', () => choose(item).catch(error => tell(error.message, true))); target.append(button);
      });
    } catch (error) { tell(error.message, true); }
  }
  async function choose(item) {
    saveDraft(); active = item; before = null; blockedByMe = false;
    $('#messages').replaceChildren(node('p', 'muted', 'Loading conversation…'));
    $('#thread-title').textContent = item.title || item.username || 'Conversation';
    $('#thread-platform').textContent = item.provider === 'x3' ? 'X3·STAR' : 'Bluesky';
    $('#send-destination').textContent = 'Send to ' + (item.provider === 'x3' ? 'X3·STAR' : 'Bluesky');
    $('#message-text').maxLength = item.provider === 'x3' ? 4000 : 1000;
    $('#message-text').value = drafts.get(identity(item)) || '';
    $('#message-form').hidden = true; $('#block-person').hidden = true;
    await loadMessages(false); await loadThreads();
  }
  async function loadMessages(older = false) {
    if (!active || (older && loadingMessages)) return;
    const epoch = ++messagesEpoch;
    loadingMessages = true;
    const current = {...active}; const key = identity(current);
    try {
    const query = older && before ? '?' + (current.provider === 'x3' ? 'before=' : 'cursor=') + encodeURIComponent(before) : '';
    const result = await api(endpoint(current) + '/messages' + query);
    if (epoch !== messagesEpoch || identity(active) !== key) return;
    const target = $('#messages');
    const stickBottom = target.scrollTop + target.clientHeight >= target.scrollHeight - 60;
    if (!older) target.replaceChildren();
    const fragment = document.createDocumentFragment();
    result.messages.forEach(message => {
      const row = node('article', 'message' + (message.is_mine ? ' mine' : ''));
      row.append(node('div', 'small', message.author + ' · ' + date(message.created_at)));
      row.append(node('p', '', message.text)); fragment.append(row);
    });
    if (older) target.prepend(fragment); else target.append(fragment);
    if (!result.messages.length && !older) target.append(node('p', 'muted', 'No messages yet.'));
    before = current.provider === 'x3' ? result.next_before : result.cursor;
    $('#older-messages').hidden = !before;
    $('#message-form').hidden = Boolean(result.blocked);
    blockedByMe = Boolean(result.blocked_by_me);
    $('#block-person').hidden = current.provider !== 'x3';
    $('#block-person').textContent = blockedByMe ? 'Unblock messages' : 'Block messages';
    if (result.username) active.username = result.username;
    if (!older && stickBottom) target.scrollTop = target.scrollHeight;
    if (!older && result.messages.length) {
      const last = result.messages[result.messages.length-1].id;
      if (current.provider === 'x3' ? last > (readCursors.get(key) || 0) : last !== readCursors.get(key)) {
        const form = new FormData(); form.set('last_id', last);
        await api(endpoint(current) + '/read', form); readCursors.set(key,last);
      }
    }
    } finally { if (epoch === messagesEpoch) loadingMessages = false; }
  }
  $('#older-messages').addEventListener('click', () => loadMessages(true).catch(error => tell(error.message,true)));
  $('#refresh-inbox').addEventListener('click', () => {
    loadThreads(); loadMessages(false).catch(error => tell(error.message,true));
  });
  $('#inbox-provider').addEventListener('change', () => {
    saveDraft(); active = null; before = null; messagesEpoch++; loadingMessages = false;
    $('#message-form').hidden = true; $('#block-person').hidden = true;
    $('#thread-list').replaceChildren(node('p','muted','Loading inbox…'));
    $('#older-messages').hidden = true; $('#messages').replaceChildren(node('p','muted','Choose a conversation.'));
    $('#thread-title').textContent = 'Choose a conversation'; loadThreads();
  });
  $('#new-thread').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      const {thread} = await api('/api/inbox/threads',new FormData(event.currentTarget));
      $('#inbox-provider').value = 'x3'; await choose({...thread,title:thread.username,provider:'x3'});
    } catch (error) { tell(error.message,true); }
  });
  $('#message-form').addEventListener('submit', async event => {
    event.preventDefault(); if (!active) return;
    const current = {...active}; const key = identity(current); const form = event.currentTarget;
    const text = $('#message-text').value; const body = new FormData(); body.set('text',text);
    let pending = pendingNonces.get(key);
    if (!pending || pending.text !== text) pending = {text,nonce:crypto.randomUUID()};
    pendingNonces.set(key,pending); body.set('nonce',pending.nonce);
    const button = form.querySelector('button'); button.disabled = true;
    try {
      await api(endpoint(current) + '/messages',body); pendingNonces.delete(key);
      const latestDraft = identity(active) === key ? $('#message-text').value : drafts.get(key);
      if (latestDraft === text) drafts.delete(key);
      else if (latestDraft !== undefined) drafts.set(key, latestDraft);
      if (identity(active) === key) {
        if ($('#message-text').value === text) $('#message-text').value = '';
        await loadMessages();
      }
      await loadThreads(); tell('Message sent to ' + (current.provider === 'x3' ? 'X3·STAR.' : 'Bluesky.'));
    } catch (error) { tell(error.message,true); }
    finally { button.disabled = false; }
  });
  $('#block-person').addEventListener('click', async () => {
    if (!active || active.provider !== 'x3') return;
    const data = new FormData(); data.set('username',active.username);
    try { await api(blockedByMe ? '/api/inbox/unblock' : '/api/inbox/block',data); await loadMessages(); await loadThreads(); }
    catch (error) { tell(error.message,true); }
  });
  async function poll() {
    if (document.hidden || loadingMessages) return;
    try {
      await loadThreads();
      // Leave older-history reading undisturbed; the refresh button returns to recent messages.
      const target = $('#messages');
      if (active && target.scrollTop + target.clientHeight >= target.scrollHeight-60) await loadMessages(false);
    } catch (error) { tell(error.message,true); }
  }
  loadThreads();
  const recipient = new URLSearchParams(location.search).get('to');
  if (recipient) {
    $('#recipient').value = recipient;
    const data = new FormData(); data.set('username',recipient);
    api('/api/inbox/threads',data).then(({thread}) => choose({...thread,title:thread.username,provider:'x3'})).catch(error => tell(error.message,true));
  }
  window.setInterval(poll,15000);
})();
