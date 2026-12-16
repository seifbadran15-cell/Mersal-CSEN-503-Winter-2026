/*
 * store.js — the phone's local copy of chats, kept in localStorage.
 * Owner: Member 3
 *
 * Keeps, per logged-in user:
 *   lastSeq   biggest server seq we have received — sent on every reconnect
 *   chats     { 'u:omar': {messages: [...], lastRead}, 'g:3': {...} }
 *   outbox    my messages that have no ACK yet
 *
 * Duplicate protection on the phone: every message is looked up by its id
 * before it is added. If it is already there, it is merged, never added twice.
 *
 * Message objects look like:
 *   {id, seq, from, from_name, to, body, kind, protocol, ts, sent,
 *    status: 'pending' | 'sent' | 'delivered' | 'failed', delivered, total}
 */
import { debounce } from './util.js';

const MAX_PER_CHAT = 400;   // keep localStorage small

export class Store {
  constructor(username) {
    this.me = username;
    this.key = `mersal:v1:${username}`;
    this.lastSeq = 0;
    this.chats = {};
    this.outbox = [];
    this.where = new Map();          // message id -> chat key (fast duplicate check)
    this.save = debounce(() => this.#saveNow(), 250);
    this.#load();
  }

  #load() {
    try {
      const saved = JSON.parse(localStorage.getItem(this.key) || 'null');
      if (saved) {
        this.lastSeq = saved.lastSeq || 0;
        this.chats = saved.chats || {};
        this.outbox = saved.outbox || [];
      }
    } catch {
      /* corrupted storage -> start empty, the server will sync everything */
    }
    for (const [key, chat] of Object.entries(this.chats)) {
      for (const m of chat.messages) this.where.set(m.id, key);
    }
  }

  #saveNow() {
    try {
      localStorage.setItem(this.key, JSON.stringify({
        lastSeq: this.lastSeq, chats: this.chats, outbox: this.outbox,
      }));
    } catch {
      /* storage full: keep working in memory */
    }
  }

  /** Which chat a message belongs to. */
  chatKeyOf(msg) {
    if (msg.to.startsWith('g:')) return msg.to;
    return msg.from === this.me ? msg.to : `u:${msg.from}`;
  }

  chat(key) {
    if (!this.chats[key]) this.chats[key] = { messages: [], lastRead: 0 };
    return this.chats[key];
  }

  find(id) {
    const key = this.where.get(id);
    if (!key) return null;
    return this.chats[key]?.messages.find((m) => m.id === id) || null;
  }

  // ---------------------------------------------------------------- writes
  /** My new message (before it is sent). */
  addOutgoing(msg) {
    const key = this.chatKeyOf(msg);
    this.chat(key).messages.push(msg);
    this.where.set(msg.id, key);
    this.outbox.push(msg);
    this.save();
  }

  /**
   * A message from the server (live or from sync).
   * Returns true if it was new, false if we already had it (duplicate).
   */
  addIncoming(msg, me) {
    const existing = this.find(msg.id);
    if (existing) {
      // Already have it (e.g. my own message echoed from my other device,
      // or a replay after reconnect): just update what the server knows.
      Object.assign(existing, {
        seq: msg.seq, sent: msg.sent, protocol: msg.protocol ?? existing.protocol,
      });
      if (existing.status === 'pending') existing.status = 'sent';
      this.#applyDelivery(existing, msg.delivered, msg.total);
      this.#removeFromOutbox(msg.id);
      this.save();
      return false;
    }
    const key = this.chatKeyOf(msg);
    const stored = { ...msg };
    delete stored.type;
    delete stored.isNew;
    if (msg.from === me) {
      stored.status = 'sent';
      this.#applyDelivery(stored, msg.delivered, msg.total);
    }
    const list = this.chat(key).messages;
    // Keep messages in seq order (pending ones without seq stay at the end).
    let i = list.length;
    while (i > 0 && (list[i - 1].seq == null || list[i - 1].seq > msg.seq)) i -= 1;
    list.splice(i, 0, stored);
    this.where.set(stored.id, key);
    if (list.length > MAX_PER_CHAT) {
      for (const old of list.splice(0, list.length - MAX_PER_CHAT)) this.where.delete(old.id);
    }
    this.save();
    return true;
  }

  markAcked(id, seq, sent) {
    this.#removeFromOutbox(id);
    const m = this.find(id);
    if (m) {
      m.seq = seq;
      m.sent = sent;
      if (m.status === 'pending' || m.status === 'failed') m.status = 'sent';
    }
    this.save();
    return m;
  }

  markDelivered(id, delivered, total) {
    const m = this.find(id);
    if (m) this.#applyDelivery(m, delivered, total);
    this.save();
    return m;
  }

  markFailed(id, reason) {
    this.#removeFromOutbox(id);
    const m = this.find(id);
    if (m && m.status === 'pending') {
      m.status = 'failed';
      m.error = reason;
    }
    this.save();
    return m;
  }

  setLastSeq(seq) {
    if (seq > this.lastSeq) {
      this.lastSeq = seq;
      this.save();
    }
  }

  markRead(key) {
    const chat = this.chat(key);
    const last = chat.messages.reduce((max, m) => Math.max(max, m.seq || 0), 0);
    if (last > chat.lastRead) {
      chat.lastRead = last;
      this.save();
    }
  }

  #applyDelivery(m, delivered, total) {
    if (delivered == null) return;
    m.delivered = delivered;
    m.total = total;
    if (total > 0 && delivered >= total) m.status = 'delivered';
  }

  #removeFromOutbox(id) {
    const i = this.outbox.findIndex((o) => o.id === id);
    if (i !== -1) this.outbox.splice(i, 1);
  }

  // ----------------------------------------------------------------- reads
  unread(key) {
    const chat = this.chats[key];
    if (!chat) return 0;
    return chat.messages.filter((m) => m.from !== this.me && m.kind !== 'system' && (m.seq || 0) > chat.lastRead).length;
  }

  /** Chats for the list screen, most recent first. */
  chatList() {
    return Object.entries(this.chats)
      .map(([key, chat]) => {
        const last = chat.messages[chat.messages.length - 1];
        return { key, last, time: last ? (last.sent || last.ts) : 0, unread: this.unread(key) };
      })
      .sort((a, b) => b.time - a.time);
  }

  clear() {
    localStorage.removeItem(this.key);
  }
}
