/*
 * app.js — Mersal's controller: connects the screens to the data.
 * Owner: Member 4
 *
 *   login screen  ->  startSession()  ->  ChatConnection (transport/connection.js)
 *                                    \->  Store (store.js) keeps chats in localStorage
 *   every server event goes through handleEvent() and updates the screen.
 */
import { api, setToken } from './api.js';
import { runLatencyTest } from './bench.js';
import { Store } from './store.js';
import { ChatConnection } from './transport/connection.js';
import { ChatView, avatar, closeSheet, openSheet, renderChatList, sheetHead, skeletonRows, toast } from './ui.js';
import { debounce, el, formatLastSeen, icon } from './util.js';

const $ = (id) => document.getElementById(id);
const app = $('app');
const shell = $('shell');
const input = $('composer-input');
const wide = window.matchMedia('(min-width: 880px)');

const state = {
  session: null,     // {token, user: {username, display_name}}
  store: null,       // Store
  conn: null,        // ChatConnection
  users: {},         // username -> {username, display_name, online, last_seen}
  groups: {},        // 'g:3' -> {id, name, members}
  openKey: null,     // chat currently on screen, e.g. 'u:omar' or 'g:3'
  view: null,        // ChatView of the open chat
  unseen: 0,         // new messages below the visible area
};

const me = () => state.session.user.username;
const PROTOCOL_NAME = { ws: 'CHAT/1 over WebSocket', http: 'HTTP + SSE' };

// ====================================================================== boot
function boot() {
  $('server-addr').textContent = location.host;
  $('placeholder-addr').textContent = `http://${location.host}`;
  app.classList.toggle('show-proto', localStorage.getItem('mersal:showProto') !== '0');
  wireAuth();
  wireMain();

  const saved = JSON.parse(localStorage.getItem('mersal:session') || 'null');
  if (saved?.token) startSession(saved);
  else showAuth();
}

// ================================================================ auth screen
let authMode = 'login';

function showAuth() {
  app.dataset.view = 'auth';
  setTimeout(() => document.querySelector('#auth-form [name=username]').focus(), 50);
}

function setAuthMode(mode) {
  authMode = mode;
  $('auth').dataset.mode = mode;
  $('auth-tabs').dataset.mode = mode;
  for (const tab of document.querySelectorAll('#auth-tabs .seg')) {
    tab.setAttribute('aria-selected', String(tab.dataset.mode === mode));
  }
  $('auth-submit').textContent = mode === 'login' ? 'Log in' : 'Create account';
  document.querySelector('#auth-form [name=password]').autocomplete =
    mode === 'login' ? 'current-password' : 'new-password';
  $('auth-error').textContent = '';
}

function wireAuth() {
  for (const tab of document.querySelectorAll('#auth-tabs .seg')) {
    tab.addEventListener('click', () => setAuthMode(tab.dataset.mode));
  }
  $('auth-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    const username = String(form.get('username') || '').trim().toLowerCase();
    const password = String(form.get('password') || '');
    const displayName = String(form.get('display_name') || '').trim();
    if (!username || !password) {
      $('auth-error').textContent = 'Enter a username and a password.';
      return;
    }
    const button = $('auth-submit');
    button.disabled = true;
    button.classList.add('loading');
    try {
      const session = authMode === 'login'
        ? await api.login(username, password)
        : await api.register(username, password, displayName);
      e.target.reset();
      startSession(session);
    } catch (err) {
      $('auth-error').textContent = err.message;
    } finally {
      button.disabled = false;
      button.classList.remove('loading');
    }
  });
}

// =================================================================== session
function startSession(session) {
  state.session = session;
  setToken(session.token);
  localStorage.setItem('mersal:session', JSON.stringify(session));
  state.store = new Store(session.user.username);
  app.dataset.view = 'main';

  state.conn = new ChatConnection({
    token: session.token,
    store: state.store,
    me: session.user.username,
    onEvent: handleEvent,
    onStatus: showStatus,
  });
  state.conn.start();
  showStatus(state.conn.status);
  refreshDirectory();
  renderList();
}

async function logout(reason) {
  state.conn?.stop();
  api.logout().catch(() => {});
  localStorage.removeItem('mersal:session');
  closeChat(true);
  Object.assign(state, { session: null, store: null, conn: null, users: {}, groups: {} });
  setToken(null);
  showAuth();
  if (reason) toast(reason);
}

/** Load the user list and my groups (names, members, online flags). */
async function refreshDirectory() {
  try {
    const [users, groups] = await Promise.all([api.users(), api.groups()]);
    state.users = Object.fromEntries(users.map((u) => [u.username, u]));
    state.groups = Object.fromEntries(groups.map((g) => [g.key, g]));
    renderList();
    if (state.openKey) updateChatHeader();
  } catch (err) {
    if (err.status === 401) logout('Please log in again.');
  }
}
const refreshDirectorySoon = debounce(refreshDirectory, 300);

// ====================================================== events from the server
function handleEvent(e) {
  const store = state.store;
  if (!store) return;
  switch (e.type) {
    case 'welcome':
      if (e.sync > 0) toast(`Synced ${e.sync} message${e.sync === 1 ? '' : 's'} you missed`);
      renderList();
      break;

    case 'message': {
      const msg = store.find(e.id);
      if (!msg) return;
      const key = store.chatKeyOf(msg);
      if ((key.startsWith('g:') && !state.groups[key]) || (msg.from !== me() && !state.users[msg.from])) {
        refreshDirectorySoon();               // a new group or a new user -> learn their names
      }
      if (key === state.openKey && state.view) {
        const visible = state.view.add(msg);
        if (document.visibilityState === 'visible') store.markRead(key);
        if (!visible && msg.from !== me()) showJump(1);
      }
      renderListSoon();
      break;
    }

    case 'ack':
    case 'receipt':
    case 'error': {
      const msg = store.find(e.type === 'error' ? e.ref : e.id);
      if (msg && store.chatKeyOf(msg) === state.openKey) state.view?.update(msg);
      if (e.type === 'error') toast(e.ref ? `Not sent: ${e.reason}` : `Server: ${e.reason}`);
      renderListSoon();
      break;
    }

    case 'presence': {
      const user = state.users[e.user];
      if (user) Object.assign(user, { online: e.online, last_seen: e.last_seen ?? user.last_seen });
      else refreshDirectorySoon();
      if (state.openKey === `u:${e.user}`) updateChatHeader();
      renderListSoon();
      break;
    }

    case 'check-login':
      api.me().catch((err) => { if (err.status === 401) logout('Your session expired. Please log in again.'); });
      break;

    case 'unauthorized':
      logout('Your session expired. Please log in again.');
      break;

    default:
      break;
  }
}

function showStatus(status) {
  const pill = $('status-pill');
  pill.dataset.status = status;
  const protocol = state.conn?.protocol || 'ws';
  pill.querySelector('.label').textContent =
    status === 'online' ? `Online · ${protocol === 'http' ? 'HTTP + SSE' : 'CHAT/1'}`
      : status === 'connecting' ? 'Connecting…' : 'Offline, retrying';
  $('offline-banner').hidden = status === 'online';
  $('chat-proto').textContent = protocol === 'http' ? 'HTTP' : 'WS';
  if (state.openKey) updateChatHeader();
}

// ================================================================= chat list
function chatInfo(key) {
  if (key.startsWith('g:')) {
    return { title: state.groups[key]?.name || 'Group', group: true };
  }
  const username = key.slice(2);
  const user = state.users[username];
  return { title: user?.display_name || username, online: !!user?.online, group: false, user };
}

function renderList() {
  if (!state.store) return;
  renderChatList(state.store.chatList(), {
    info: chatInfo, me: me(), activeKey: state.openKey, filter: $('search').value, onOpen: openChat,
  });
}
const renderListSoon = debounce(renderList, 60);

// ================================================================= chat view
function openChat(key) {
  const store = state.store;
  store.chat(key);                                 // make sure it exists
  state.openKey = key;
  state.view = new ChatView({ me: me(), isGroup: key.startsWith('g:') });
  state.view.render(store.chat(key).messages);
  store.markRead(key);
  hideJump();
  updateChatHeader();
  $('chat-view').hidden = false;
  $('chat-placeholder').hidden = true;
  shell.classList.add('chat-open');
  if (!history.state?.chat) history.pushState({ chat: true }, '');   // phone "back" closes the chat
  renderList();
  updateSendButton();
  if (wide.matches) input.focus();
}

function closeChat(silent) {
  shell.classList.remove('chat-open');
  state.openKey = null;
  if (wide.matches || silent) {
    $('chat-view').hidden = true;
    $('chat-placeholder').hidden = false;
  }
  if (!silent) renderList();
}

function updateChatHeader() {
  const key = state.openKey;
  if (!key) return;
  const info = chatInfo(key);
  $('chat-name').textContent = info.title;
  $('chat-avatar').replaceWith(Object.assign(avatar(info.title, { group: info.group, small: true }), { id: 'chat-avatar' }));
  const sub = $('chat-sub');
  if (info.group) {
    const members = state.groups[key]?.members || [];
    sub.textContent = members.map((m) => (m.username === me() ? 'You' : m.display_name)).join(', ');
    sub.classList.remove('online');
  } else if (state.conn?.status !== 'online') {
    sub.textContent = 'connecting…';             // we can't know their status while we're offline
    sub.classList.remove('online');
  } else {
    sub.textContent = info.online ? 'online' : formatLastSeen(info.user?.last_seen) || 'offline';
    sub.classList.toggle('online', info.online);
  }
}

function showJump(n) {
  state.unseen += n;
  $('btn-jump').hidden = false;
  $('jump-count').textContent = state.unseen ? String(state.unseen) : '';
}

function hideJump() {
  state.unseen = 0;
  $('btn-jump').hidden = true;
  $('jump-count').textContent = '';
}

function updateSendButton() {
  $('send-btn').disabled = !input.value.trim();
}

function autosize() {
  input.style.height = 'auto';
  input.style.height = `${Math.min(input.scrollHeight, 140)}px`;
}

function sendCurrent() {
  const text = input.value.replace(/^\s+|\s+$/g, '');
  if (!text || !state.openKey) return;
  const msg = state.conn.send(state.openKey, text);
  state.view.add(msg);
  input.value = '';
  autosize();
  updateSendButton();
  renderListSoon();
}

// ========================================================= wiring the screen
function wireMain() {
  $('composer').addEventListener('submit', (e) => {
    e.preventDefault();
    sendCurrent();
    input.focus();
  });
  input.addEventListener('input', () => { autosize(); updateSendButton(); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendCurrent();
    }
  });

  $('btn-back').addEventListener('click', () => {
    if (history.state?.chat) history.back();
    else closeChat();
  });
  window.addEventListener('popstate', () => { if (state.openKey && !wide.matches) closeChat(); });

  $('messages').addEventListener('scroll', () => {
    if (state.view?.isNearBottom()) hideJump();
  }, { passive: true });
  $('btn-jump').addEventListener('click', () => { state.view?.scrollToBottom(true); hideJump(); });

  $('search').addEventListener('input', renderListSoon);
  $('btn-new-chat').addEventListener('click', openNewChatSheet);
  $('btn-new-group').addEventListener('click', openNewGroupSheet);
  $('btn-settings').addEventListener('click', openSettingsSheet);
  $('status-pill').addEventListener('click', openSettingsSheet);
  $('chat-peer').addEventListener('click', openInfoSheet);

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && state.openKey && state.store) {
      state.store.markRead(state.openKey);
      renderList();
    }
  });
}

// ===================================================================== sheets
function rowButton({ iconName, avatarNode, title, sub, subOnline, onClick, danger, checked }) {
  const attrs = { class: `row-btn${danger ? ' danger' : ''}`, type: 'button', onclick: onClick };
  if (checked !== undefined) { attrs.role = 'checkbox'; attrs['aria-checked'] = String(checked); }
  return el('li', {}, el('button', attrs,
    avatarNode || el('span', { class: 'row-icon', html: icon(iconName) }),
    el('span', { class: 'row-text' },
      el('span', { class: 'row-title', text: title }),
      sub ? el('span', { class: `row-sub${subOnline ? ' online' : ''}`, text: sub }) : null),
    checked !== undefined ? el('span', { class: 'check', html: '<svg><use href="#i-tick1"></use></svg>' }) : null));
}

function userSub(u) {
  return u.online ? 'online' : (formatLastSeen(u.last_seen) || `@${u.username}`);
}

async function loadUsers() {
  const users = await api.users();
  state.users = Object.fromEntries(users.map((u) => [u.username, u]));
  return users.sort((a, b) => (b.online - a.online) || a.display_name.localeCompare(b.display_name));
}

function openNewChatSheet() {
  openSheet((close) => {
    const list = el('ul', { class: 'row-list', 'aria-busy': 'true' }, ...skeletonRows(4));
    loadUsers().then((users) => {
      list.removeAttribute('aria-busy');
      list.replaceChildren(
        rowButton({ iconName: 'group', title: 'New group', onClick: () => { close(); setTimeout(openNewGroupSheet, 250); } }),
        ...users.map((u) => rowButton({
          avatarNode: avatar(u.display_name, { small: true, online: u.online }),
          title: u.display_name, sub: userSub(u), subOnline: u.online,
          onClick: () => { close(); openChat(`u:${u.username}`); },
        })));
      if (!users.length) list.append(el('li', { class: 'sheet-note', text: 'Nobody else has an account yet. Ask a teammate to open Mersal on their phone and create one.' }));
    }).catch((err) => list.replaceChildren(el('li', { class: 'sheet-note', text: err.message })));
    return el('div', {}, sheetHead('New chat', close), list);
  });
}

function openNewGroupSheet() {
  openSheet((close) => {
    const picked = new Set();
    const nameInput = el('input', { placeholder: 'e.g. CSEN 503 Team', maxlength: '40' });
    const error = el('p', { class: 'form-error' });
    const create = el('button', { class: 'btn btn-primary', type: 'button', text: 'Create group' });
    const list = el('ul', { class: 'row-list', 'aria-busy': 'true' }, ...skeletonRows(3));

    loadUsers().then((users) => {
      list.replaceChildren(...users.map((u) => {
        const row = rowButton({
          avatarNode: avatar(u.display_name, { small: true }), title: u.display_name, sub: `@${u.username}`,
          checked: false,
          onClick: (e) => {
            const btn = e.currentTarget;
            if (picked.has(u.username)) picked.delete(u.username); else picked.add(u.username);
            btn.setAttribute('aria-checked', String(picked.has(u.username)));
          },
        });
        return row;
      }));
    }).catch((err) => list.replaceChildren(el('li', { class: 'sheet-note', text: err.message })));

    create.addEventListener('click', async () => {
      const name = nameInput.value.trim();
      if (!name) { error.textContent = 'Give the group a name.'; return; }
      if (!picked.size) { error.textContent = 'Pick at least one member.'; return; }
      create.disabled = true;
      try {
        const group = await api.createGroup(name, [...picked]);
        state.groups[group.key] = group;
        close();
        openChat(group.key);
      } catch (err) {
        error.textContent = err.message;
      } finally {
        create.disabled = false;
      }
    });

    return el('div', {}, sheetHead('New group', close),
      el('label', { class: 'field' }, el('span', { text: 'Group name' }), nameInput),
      el('p', { class: 'sheet-section', text: 'Members' }), list, error, create);
  });
}

function openInfoSheet() {
  const key = state.openKey;
  if (!key) return;
  const info = chatInfo(key);
  openSheet((close) => {
    if (info.group) {
      const members = state.groups[key]?.members || [];
      return el('div', {}, sheetHead(info.title, close),
        el('p', { class: 'sheet-section', text: `${members.length} members` }),
        el('ul', { class: 'row-list' }, ...members.map((m) => {
          const u = state.users[m.username];
          return rowButton({
            avatarNode: avatar(m.display_name, { small: true, online: m.username === me() ? true : !!u?.online }),
            title: m.username === me() ? `${m.display_name} (you)` : m.display_name,
            sub: m.username === me() ? 'online' : (u ? userSub(u) : `@${m.username}`),
            subOnline: m.username === me() || !!u?.online,
            onClick: () => { if (m.username !== me()) { close(); openChat(`u:${m.username}`); } },
          });
        })));
    }
    const u = info.user || { username: key.slice(2), display_name: info.title };
    return el('div', {}, sheetHead(info.title, close),
      el('dl', { class: 'kv' },
        el('dt', { text: 'Username' }), el('dd', { text: `@${u.username}` }),
        el('dt', { text: 'Status' }), el('dd', { text: userSub(u) })),
      el('ul', { class: 'row-list' }, rowButton({
        iconName: 'bolt', title: 'Run latency test with this person',
        sub: 'Measures message round trips for the report',
        onClick: () => { close(); setTimeout(() => openBenchSheet(key), 250); },
      })));
  });
}

function openSettingsSheet() {
  let timer = null;
  openSheet((close) => {
    const conn = state.conn;
    const seg = el('div', { class: 'segmented', role: 'radiogroup', 'data-value': conn.protocol });
    const kv = el('dl', { class: 'kv' });
    const fill = () => {
      kv.replaceChildren(
        el('dt', { text: 'Status' }), el('dd', { text: conn.status }),
        el('dt', { text: 'Protocol' }), el('dd', { text: PROTOCOL_NAME[conn.protocol] }),
        el('dt', { text: 'Round trip' }), el('dd', { text: conn.rtt == null ? '—' : `${conn.rtt.toFixed(0)} ms` }),
        el('dt', { text: 'Waiting to send' }), el('dd', { text: String(state.store.outbox.length) }),
        el('dt', { text: 'Last seq' }), el('dd', { text: String(state.store.lastSeq) }),
        el('dt', { text: 'Server' }), el('dd', { text: location.host }));
    };
    for (const p of ['ws', 'http']) {
      seg.append(el('button', {
        class: 'seg', type: 'button', role: 'radio', 'aria-checked': String(conn.protocol === p),
        'aria-selected': String(conn.protocol === p),
        text: p === 'ws' ? 'WebSocket (CHAT/1)' : 'HTTP + SSE',
        onclick: (e) => {
          conn.setProtocol(p);
          seg.dataset.value = p;
          for (const b of seg.querySelectorAll('.seg')) {
            const on = b === e.currentTarget;
            b.setAttribute('aria-checked', String(on));
            b.setAttribute('aria-selected', String(on));
          }
          showStatus(conn.status);
          fill();
          toast(`Switched to ${PROTOCOL_NAME[p]}`);
        },
      }));
    }
    seg.append(el('span', { class: 'seg-thumb', 'aria-hidden': 'true' }));
    fill();
    timer = setInterval(fill, 1000);

    const showProto = app.classList.contains('show-proto');
    return el('div', {}, sheetHead('Settings', close),
      el('p', { class: 'sheet-section', text: 'Application protocol' }), seg,
      el('p', { class: 'sheet-note', text: 'Switching is live: chats keep working and nothing is lost.' }),
      kv,
      el('p', { class: 'sheet-section', text: 'Display' }),
      el('ul', { class: 'row-list' }, rowButton({
        iconName: 'settings', title: 'Show protocol on each message', sub: 'WS / HTTP badge next to the time',
        checked: showProto,
        onClick: (e) => {
          const on = !app.classList.contains('show-proto');
          app.classList.toggle('show-proto', on);
          localStorage.setItem('mersal:showProto', on ? '1' : '0');
          e.currentTarget.setAttribute('aria-checked', String(on));
        },
      })),
      el('p', { class: 'sheet-section', text: 'Performance' }),
      el('ul', { class: 'row-list' },
        rowButton({ iconName: 'bolt', title: 'Latency test', sub: 'Round trips to an online contact',
          onClick: () => { close(); setTimeout(() => openBenchSheet(state.openKey), 250); } }),
        rowButton({ iconName: 'dashboard', title: 'Server dashboard', sub: 'Live connections and traffic',
          onClick: () => window.open('/dashboard', '_blank') })),
      el('p', { class: 'sheet-section', text: 'Account' }),
      el('ul', { class: 'row-list' },
        rowButton({ avatarNode: avatar(state.session.user.display_name, { small: true }),
          title: state.session.user.display_name, sub: `@${me()}` }),
        rowButton({ iconName: 'logout', title: 'Log out', danger: true, onClick: () => { close(); logout(); } })));
  }, { onClose: () => clearInterval(timer) });
}

function openBenchSheet(preferredKey) {
  openSheet((close) => {
    const body = el('div', {});
    const peerSelect = el('select', { class: 'select' });
    const labelInput = el('input', { placeholder: 'e.g. near router', maxlength: '30' });
    const countInput = el('input', { type: 'number', min: '5', max: '500', value: '50' });
    const start = el('button', { class: 'btn btn-primary', type: 'button', text: 'Start test' });
    const progress = el('div', { class: 'progress', hidden: true }, el('i'));
    const out = el('div', {});

    const online = Object.values(state.users).filter((u) => u.online);
    if (!online.length) {
      body.append(sheetHead('Latency test', close),
        el('p', { class: 'sheet-note', text: 'Nobody else is online. The test needs a second phone that is connected, because it measures the trip to that phone and back.' }));
      return body;
    }
    for (const u of online) {
      peerSelect.append(el('option', { value: `u:${u.username}`, text: u.display_name,
        selected: `u:${u.username}` === preferredKey }));
    }

    start.addEventListener('click', async () => {
      start.disabled = true;
      progress.hidden = false;
      out.replaceChildren();
      const bar = progress.firstChild;
      const result = await runLatencyTest(state.conn, peerSelect.value, {
        count: Math.max(5, Math.min(500, Number(countInput.value) || 50)),
        label: labelInput.value.trim(),
        onProgress: (done, total) => { bar.style.transform = `scaleX(${done / total})`; },
      });
      start.disabled = false;
      start.textContent = 'Run again';
      const tile = (v, k) => el('div', { class: 'result-tile' }, el('div', { class: 'v', text: v }), el('div', { class: 'k', text: k }));
      out.replaceChildren(
        el('div', { class: 'result-grid' },
          tile(`${result.avg_ms} ms`, 'average, one way'),
          tile(`${result.p95_ms} ms`, '95th percentile'),
          tile(`${result.min_ms} ms`, 'fastest'),
          tile(`${result.max_ms} ms`, 'slowest')),
        el('p', { class: 'sheet-note', text: `${result.samples} round trips over ${PROTOCOL_NAME[result.protocol]}, ${result.lost} lost. One way = round trip ÷ 2. Saved to the dashboard.` }));
    });

    body.append(sheetHead('Latency test', close),
      el('p', { class: 'sheet-note', text: `Sends test messages one at a time over ${PROTOCOL_NAME[state.conn.protocol]} and times each round trip. Switch protocol in Settings to compare.` }),
      el('label', { class: 'field' }, el('span', { text: 'Send to' }), peerSelect),
      el('label', { class: 'field' }, el('span', { text: 'Label (where are you?)' }), labelInput),
      el('label', { class: 'field' }, el('span', { text: 'Number of messages' }), countInput),
      progress, start, out);
    return body;
  });
}

boot();
