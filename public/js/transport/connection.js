/*
 * connection.js — the phone's reliability layer, on top of either transport.
 * Owner: Member 2
 *
 * This file is where "no message loss", "no duplication" and "instant sync"
 * happen on the phone side:
 *
 *  OUTBOX     Every message I write is saved in the outbox (in localStorage,
 *             so it even survives closing the browser) BEFORE it is sent.
 *             It leaves the outbox only when the server's ACK arrives.
 *  RETRY      Every 2 s: anything in the outbox that has waited > 5 s without
 *             an ACK is sent again — with the SAME id, so the server can spot
 *             the copy and answer with the original seq instead of saving twice.
 *  RECONNECT  When the connection drops we try again after 1, 2, 4, 8, 10 s...
 *             and IMMEDIATELY when the screen wakes up or the network returns.
 *  SYNC       Every (re)connect tells the server the biggest seq we have
 *             (lastSeq); the server replays everything after it.
 *  RECEIPTS   For every message I receive I tell the server "delivered",
 *             which turns the sender's ✓ into ✓✓.
 */
import { newMessageId } from '../util.js';
import { HTTPTransport } from './http-client.js';
import { WSTransport } from './ws-client.js';

const RETRY_AFTER_MS = 5000;
const BACKOFF_MS = [1000, 2000, 4000, 8000, 10000];
const SILENCE_LIMIT_MS = 40000;   // server pings every 15 s; 40 s of silence = dead socket

export class ChatConnection {
  /**
   * @param {object} opts
   * @param {string} opts.token     login token
   * @param {Store}  opts.store     local message store (store.js)
   * @param {string} opts.me        my username
   * @param {(event) => void} opts.onEvent   called for every event (after the store is updated)
   * @param {(status) => void} opts.onStatus  'connecting' | 'online' | 'offline'
   */
  constructor({ token, store, me, onEvent, onStatus }) {
    Object.assign(this, { token, store, me, onEvent, onStatus });
    this.protocol = localStorage.getItem('mersal:protocol') === 'http' ? 'http' : 'ws';
    this.status = 'offline';
    this.transport = null;
    this.attempt = 0;
    this.reconnectTimer = null;
    this.receiptQueue = [];
    this.benchWaiters = new Map();   // bench message id -> resolve()
    this.lastHeard = Date.now();
    this.probeDeadline = 0;
    this.rtt = null;
    this.stopped = true;
  }

  // ------------------------------------------------------------ lifecycle
  start() {
    this.stopped = false;
    this.#open();
    this.tick = setInterval(() => this.#everyTwoSeconds(), 2000);
    this.onVisible = () => { if (document.visibilityState === 'visible') this.#wakeUp(); };
    this.onOnline = () => this.#wakeUp();
    this.onOffline = () => {            // the phone itself says "no network": don't wait for timeouts
      if (this.stopped) return;
      this.transport?.close();
      this.#lost();
    };
    document.addEventListener('visibilitychange', this.onVisible);
    window.addEventListener('online', this.onOnline);
    window.addEventListener('offline', this.onOffline);
  }

  stop() {
    this.stopped = true;
    clearInterval(this.tick);
    clearTimeout(this.reconnectTimer);
    document.removeEventListener('visibilitychange', this.onVisible);
    window.removeEventListener('online', this.onOnline);
    window.removeEventListener('offline', this.onOffline);
    this.transport?.close();
    this.#setStatus('offline');
  }

  /** Switch between 'ws' (CHAT/1) and 'http' (HTTP + SSE) — live, without reloading. */
  setProtocol(protocol) {
    if (protocol === this.protocol) return;
    this.protocol = protocol;
    localStorage.setItem('mersal:protocol', protocol);
    this.transport?.close();
    this.attempt = 0;
    this.#open();
  }

  #open() {
    clearTimeout(this.reconnectTimer);
    const Transport = this.protocol === 'http' ? HTTPTransport : WSTransport;
    this.transport = new Transport({
      token: this.token,
      lastSeq: this.store.lastSeq,
      onEvent: (e) => this.#handle(e),
      onClose: () => this.#lost(),
    });
    this.#setStatus('connecting');
    this.transport.connect();
  }

  /** The connection closed. Try again with growing waits (backoff). */
  #lost() {
    if (this.stopped) return;
    this.#setStatus('offline');
    const wait = BACKOFF_MS[Math.min(this.attempt, BACKOFF_MS.length - 1)];
    this.attempt += 1;
    clearTimeout(this.reconnectTimer);
    this.reconnectTimer = setTimeout(() => this.#open(), wait);
    if (this.attempt === 3) this.onEvent({ type: 'check-login' });   // maybe the token expired
  }

  /** Screen woke up / network came back: reconnect NOW instead of waiting. */
  #wakeUp() {
    if (this.stopped) return;
    if (this.status !== 'online') {
      this.attempt = 0;
      this.transport?.close();
      this.#open();
    } else if (this.transport.name === 'ws') {
      // The socket says "open" but the phone may have slept: prove it with a PING.
      this.probeDeadline = Date.now() + 4000;
      this.transport.ping();
    } else {
      this.transport.ping();
    }
  }

  #everyTwoSeconds() {
    if (this.status !== 'online') return;
    const now = Date.now();
    // Dead-socket detection (WebSocket only; EventSource handles its own).
    if (this.transport.name === 'ws' &&
        (now - this.lastHeard > SILENCE_LIMIT_MS || (this.probeDeadline && now > this.probeDeadline))) {
      this.probeDeadline = 0;
      this.transport.close();
      this.#lost();
      return;
    }
    // RETRY: re-send outbox items that have waited too long for their ACK.
    for (const item of this.store.outbox) {
      if (now - (item.lastTry || 0) > RETRY_AFTER_MS) this.#transmit(item);
    }
  }

  #setStatus(status) {
    if (status === this.status) return;
    this.status = status;
    this.onStatus(status);
  }

  // --------------------------------------------------------------- sending
  /** Write a new message: store it, put it in the outbox, send it if we can. */
  send(to, body) {
    const msg = {
      id: newMessageId(), to, body, kind: 'text', ts: Date.now(),
      from: this.me, status: 'pending', protocol: this.protocol,
    };
    this.store.addOutgoing(msg);
    this.#transmit(msg);
    return msg;
  }

  #transmit(item) {
    item.lastTry = Date.now();
    if (this.status === 'online') this.transport.send(item);
  }

  #flushOutbox() {
    for (const item of this.store.outbox) this.#transmit(item);
  }

  /** Latency test message: not stored, not shown. Resolves when the receipt returns. */
  sendBench(to) {
    const id = newMessageId();
    const done = new Promise((resolve) => this.benchWaiters.set(id, resolve));
    const t0 = performance.now();
    const sent = this.status === 'online' &&
      this.transport.send({ id, to, body: 'latency-test', kind: 'bench', ts: Date.now() });
    if (!sent) this.benchWaiters.delete(id);
    return { id, t0, done: sent ? done : Promise.resolve(null) };
  }

  cancelBench(id) {
    this.benchWaiters.delete(id);
  }

  // -------------------------------------------------------------- receiving
  #handle(e) {
    this.lastHeard = Date.now();
    this.probeDeadline = 0;

    switch (e.type) {
      case 'welcome':
        this.attempt = 0;
        this.#setStatus('online');
        this.#flushOutbox();                  // anything written while offline goes out now
        this.#flushReceipts();
        break;

      case 'ack':                            // the server saved my message
        this.store.markAcked(e.id, e.seq, e.sent);
        break;

      case 'message':
        if (e.kind === 'bench') {
          // Latency test: confirm AT ONCE (no 50 ms batching, which would
          // add to the measured time) and keep it out of the chat history.
          if (e.from !== this.me && this.status === 'online') this.transport.receipt([e.seq]);
          this.store.setLastSeq(e.seq);
          return;
        }
        e.isNew = this.store.addIncoming(e, this.me);   // false = duplicate, ignored
        if (e.from !== this.me && e.kind !== 'system') this.#queueReceipt(e.seq);
        this.store.setLastSeq(e.seq);
        if (!e.isNew) return;
        break;

      case 'receipt': {
        const waiter = this.benchWaiters.get(e.id);
        if (waiter) {
          this.benchWaiters.delete(e.id);
          waiter(performance.now());
          return;
        }
        this.store.markDelivered(e.id, e.delivered, e.total);
        break;
      }

      case 'pong':
        this.rtt = e.rtt;
        break;

      case 'reconnecting':
        this.#setStatus('connecting');
        break;

      case 'error':
        if (e.code === 'unauthorized') {
          this.onEvent({ type: 'unauthorized' });
          this.stop();
          return;
        }
        if (e.ref) this.store.markFailed(e.ref, e.reason);   // that message was rejected
        break;

      default:
        break;
    }
    this.onEvent(e);
  }

  /** Collect receipts for 50 ms, then send them together (fewer packets during sync). */
  #queueReceipt(seq) {
    this.receiptQueue.push(seq);
    if (this.receiptTimer) return;
    this.receiptTimer = setTimeout(() => {
      this.receiptTimer = null;
      this.#flushReceipts();
    }, 50);
  }

  #flushReceipts() {
    if (this.status !== 'online' || !this.receiptQueue.length) return;  // kept for later
    this.transport.receipt(this.receiptQueue.splice(0));
  }
}
