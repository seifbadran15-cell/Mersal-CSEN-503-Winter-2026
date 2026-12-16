/*
 * ui.js — everything that draws on the screen (no networking here).
 * Owner: Member 4
 *
 * All user text is inserted with textContent (via el()), never innerHTML,
 * so a message like "<script>" is shown as text and can never run.
 */
import { colorSlot, dayKey, el, formatDay, formatListTime, formatTime, icon, initials } from './util.js';

const $ = (id) => document.getElementById(id);
const RUN_GAP_MS = 5 * 60 * 1000;    // same sender within 5 min = one "run" of bubbles

// ================================================================ avatars
export function avatar(name, { group = false, small = false, online } = {}) {
  const node = el('span', { class: `avatar${small ? ' sm' : ''}${group ? ' group' : ''}`, 'data-c': colorSlot(name) });
  if (group) node.innerHTML = icon('group');
  else node.textContent = initials(name);
  if (online !== undefined) node.append(el('span', { class: 'online-dot', 'data-on': String(!!online) }));
  return node;
}

// ================================================================== ticks
const TICK_ICON = { pending: 'clock', sent: 'tick1', delivered: 'tick2', failed: 'alert' };
const TICK_LABEL = { pending: 'Sending', sent: 'Sent', delivered: 'Delivered', failed: 'Not sent' };

export function tick(status) {
  const state = TICK_ICON[status] ? status : 'pending';
  return el('span', { class: 'tick', 'data-state': state, title: TICK_LABEL[state], 'aria-label': TICK_LABEL[state],
    html: `<svg><use href="#i-${TICK_ICON[state]}"></use></svg>` });
}

// ============================================================= chat list
/**
 * Redraw the chat list. `rows` come from store.chatList(), `info(key)` gives
 * {title, online, group} for a chat, `me` is my username.
 */
export function renderChatList(rows, { info, me, activeKey, filter, onOpen }) {
  const list = $('chat-list');
  const q = (filter || '').trim().toLowerCase();
  const shown = rows.filter((r) => !q || info(r.key).title.toLowerCase().includes(q));
  list.replaceChildren(...shown.map((row) => {
    const meta = info(row.key);
    const last = row.last;
    let previewText = '';
    let previewTick = null;
    if (last) {
      if (last.kind === 'system') previewText = last.body;
      else if (last.from === me) { previewText = last.body; previewTick = tick(last.status); }
      else if (row.key.startsWith('g:')) previewText = `${(last.from_name || last.from).split(' ')[0]}: ${last.body}`;
      else previewText = last.body;
    }
    const button = el('button', { class: 'chat-item', type: 'button', 'aria-current': String(row.key === activeKey),
      onclick: () => onOpen(row.key) },
      avatar(meta.title, { group: meta.group, online: meta.group ? undefined : meta.online }),
      el('span', { class: 'name', text: meta.title }),
      el('span', { class: `time${row.unread ? ' unread' : ''}`, text: formatListTime(row.time) }),
      el('span', { class: 'preview' }, previewTick, el('span', { class: 'txt', text: previewText.replace(/\s+/g, ' ') })),
      row.unread ? el('span', { class: 'badge', text: row.unread > 99 ? '99+' : row.unread }) : el('span'));
    return el('li', {}, button);
  }));
  $('empty-list').hidden = rows.length > 0;
}

// ============================================================= chat view
export class ChatView {
  constructor({ me, isGroup }) {
    this.me = me;
    this.isGroup = isGroup;
    this.box = $('messages');
    this.nodes = new Map();   // message id -> element
    this.order = [];          // messages in the order they are drawn
  }

  /** Draw a whole chat (no animations). */
  render(messages) {
    this.nodes.clear();
    this.order = [];
    this.box.replaceChildren();
    for (const m of messages) this.#append(m, false);
    this.scrollToBottom(false);
  }

  /** A new message arrived or was written. Returns true if it was drawn at the bottom. */
  add(message, { animate = true } = {}) {
    if (this.nodes.has(message.id)) return this.update(message);
    const last = this.order[this.order.length - 1];
    const fitsAtEnd = !last || message.seq == null || last.seq == null || last.seq <= message.seq;
    if (!fitsAtEnd) {                       // rare: an older message arrived late -> redraw
      const all = [...this.order, message].sort((a, b) => (a.seq ?? Infinity) - (b.seq ?? Infinity));
      this.render(all);
      return false;
    }
    const nearBottom = this.isNearBottom();
    this.#append(message, animate);
    if (message.from === this.me || nearBottom) this.scrollToBottom(true);
    return nearBottom || message.from === this.me;
  }

  /** Status changed (ACK, ✓✓, failed): swap just the tick. */
  update(message) {
    const node = this.nodes.get(message.id);
    if (!node) return false;
    const old = node.querySelector('.tick');
    if (old && old.dataset.state !== message.status) {
      const fresh = tick(message.status);
      fresh.classList.add('swap');
      if (message.error) fresh.title = `Not sent: ${message.error}`;
      old.replaceWith(fresh);
    }
    const proto = node.querySelector('.proto');
    if (proto && message.protocol) {
      proto.textContent = message.protocol === 'http' ? 'HTTP' : 'WS';
      node.dataset.proto = message.protocol === 'http' ? 'http' : 'ws';
    }
    return true;
  }

  isNearBottom() {
    return this.box.scrollHeight - this.box.scrollTop - this.box.clientHeight < 120;
  }

  scrollToBottom(smooth) {
    this.box.scrollTo({ top: this.box.scrollHeight, behavior: smooth ? 'smooth' : 'auto' });
  }

  #append(m, animate) {
    const prev = this.order[this.order.length - 1];
    const time = m.sent || m.ts || Date.now();
    const prevTime = prev ? (prev.sent || prev.ts) : 0;

    if (!prev || dayKey(prevTime) !== dayKey(time)) {
      this.box.append(el('div', { class: 'day', text: formatDay(time) }));
    }

    let node;
    if (m.kind === 'system') {
      node = el('div', { class: 'system', text: m.body });
    } else {
      const mine = m.from === this.me;
      const startsRun = !prev || prev.kind === 'system' || prev.from !== m.from ||
        time - prevTime > RUN_GAP_MS || dayKey(prevTime) !== dayKey(time);
      const showSender = this.isGroup && !mine && startsRun;
      const meta = el('span', { class: 'meta' },
        el('span', { class: 'proto', text: m.protocol === 'http' ? 'HTTP' : 'WS' }),
        el('time', { text: formatTime(time) }),
        mine ? tick(m.status) : null);
      node = el('div', { class: `msg ${mine ? 'out' : 'in'}${startsRun ? ' first' : ''}`, 'data-id': m.id,
        'data-proto': m.protocol === 'http' ? 'http' : 'ws' },
        el('div', { class: 'bubble' },
          showSender ? el('span', { class: 'sender', 'data-c': colorSlot(m.from_name || m.from), text: m.from_name || m.from }) : null,
          el('span', { class: 'text', text: m.body }),
          el('span', { class: 'meta-space', 'aria-hidden': 'true' }),
          meta));
      if (m.status === 'failed' && m.error) node.querySelector('.tick').title = `Not sent: ${m.error}`;
    }

    if (animate && node.classList.contains('msg')) {
      // Start state now, then on the next frame let the CSS transition run.
      node.classList.add('enter', 'live');
      requestAnimationFrame(() => requestAnimationFrame(() => node.classList.remove('enter')));
    }
    this.box.append(node);
    this.nodes.set(m.id, node);
    this.order.push(m);
  }
}

// ================================================================= sheets
let sheetCloseHandler = null;

export function openSheet(build, { onClose } = {}) {
  const layer = $('sheet-layer');
  const body = $('sheet-body');
  body.replaceChildren(build(closeSheet));
  sheetCloseHandler = onClose || null;
  layer.hidden = false;
  requestAnimationFrame(() => requestAnimationFrame(() => layer.classList.add('open')));
  layer.querySelector('[data-close]').onclick = closeSheet;
  document.addEventListener('keydown', escToClose);
}

export function closeSheet() {
  const layer = $('sheet-layer');
  if (layer.hidden) return;
  layer.classList.remove('open');
  document.removeEventListener('keydown', escToClose);
  const handler = sheetCloseHandler;
  sheetCloseHandler = null;
  setTimeout(() => { if (!layer.classList.contains('open')) layer.hidden = true; }, 240);
  handler?.();
}

function escToClose(e) {
  if (e.key === 'Escape') closeSheet();
}

export function sheetHead(title, close) {
  return el('div', { class: 'sheet-head' },
    el('h3', { id: 'sheet-title', text: title }),
    el('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Close', html: icon('close'), onclick: close }));
}

// ============================================================== skeletons
/** Placeholder rows shaped like the real list while it loads (no spinners). */
export function skeletonRows(count = 4) {
  return Array.from({ length: count }, (_, i) => el('li', { class: 'skeleton-row', 'aria-hidden': 'true' },
    el('span', { class: 'sk-circle' }),
    el('span', { class: 'sk-lines' },
      el('span', { class: 'sk-line', style: `width:${70 - i * 8}%` }),
      el('span', { class: 'sk-line short' }))));
}

// ================================================================== toast
let toastTimer = null;
export function toast(text) {
  const node = $('toast');
  node.textContent = text;
  node.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove('show'), 2600);
}
