/*
 * http-client.js — Protocol B transport on the phone: HTTP POST + Server-Sent Events.
 * Owner: Member 2
 *
 *   send     -> POST /api/messages   (the JSON response is the ACK)
 *   receipts -> POST /api/receipts
 *   receive  <- GET  /api/stream     via the browser's built-in EventSource
 *   alive?   -> POST /api/ping every 15 s (SSE only goes server -> phone)
 *
 * EventSource reconnects by itself after a drop and sends `Last-Event-ID`,
 * so the server can replay what we missed. Produces the same events as
 * ws-client.js (see the list at the top of that file).
 */

const PING_EVERY_MS = 15000;

export class HTTPTransport {
  constructor({ token, lastSeq, onEvent, onClose }) {
    this.name = 'http';
    this.token = token;
    this.lastSeq = lastSeq;
    this.onEvent = onEvent;
    this.onClose = onClose;
    this.es = null;
    this.connId = null;
    this.lastRtt = null;
    this.open = false;
    this.bytesOut = 0;
  }

  connect() {
    // EventSource cannot send headers, so the token goes in the URL.
    const url = `/api/stream?token=${encodeURIComponent(this.token)}&lastSeq=${this.lastSeq}`;
    const es = new EventSource(url);
    this.es = es;
    const on = (name, handler) => es.addEventListener(name, (e) => handler(JSON.parse(e.data)));

    on('welcome', (d) => {
      this.open = true;
      this.connId = d.conn;
      this.onEvent({ type: 'welcome', ...d });
    });
    on('message', (d) => this.onEvent({ type: 'message', ...d }));
    on('receipt', (d) => this.onEvent({ type: 'receipt', ...d }));
    on('presence', (d) => this.onEvent({ type: 'presence', ...d }));

    es.onerror = () => {
      this.open = false;
      if (es.readyState === EventSource.CLOSED) {
        this.onClose();                       // the browser gave up (e.g. 401) -> we decide
      } else {
        this.onEvent({ type: 'reconnecting' });   // the browser is retrying by itself
      }
    };
    this.pingTimer = setInterval(() => this.ping(), PING_EVERY_MS);
  }

  isOpen() {
    return this.open;
  }

  #headers() {
    const headers = { 'Content-Type': 'application/json', Authorization: `Bearer ${this.token}` };
    if (this.connId) headers['X-Conn-Id'] = String(this.connId);
    return headers;
  }

  async #post(path, payload) {
    const body = JSON.stringify(payload);
    this.bytesOut += body.length;
    return fetch(path, { method: 'POST', headers: this.#headers(), body });
  }

  /** Send a chat message. Returns false if we are not connected (it stays in the outbox). */
  send(msg) {
    if (!this.open) return false;
    this.#post('/api/messages', { id: msg.id, to: msg.to, body: msg.body, kind: msg.kind, ts: msg.ts })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (res.ok) this.onEvent({ type: 'ack', ...data });
        else this.onEvent({ type: 'error', code: data.error || `http-${res.status}`,
          reason: data.reason || data.detail || res.statusText, ref: msg.id });
      })
      .catch(() => { /* network failure: the outbox will retry later */ });
    return true;
  }

  receipt(seqs) {
    this.#post('/api/receipts', { seqs }).catch(() => {});
  }

  async ping() {
    const t0 = performance.now();
    try {
      const res = await this.#post('/api/ping', { rtt_ms: this.lastRtt });
      if (!res.ok) throw new Error(res.statusText);
      this.lastRtt = performance.now() - t0;
      this.onEvent({ type: 'pong', rtt: this.lastRtt });
    } catch {
      this.onEvent({ type: 'ping-failed' });
    }
  }

  close() {
    clearInterval(this.pingTimer);
    if (this.es) {
      this.es.onerror = null;
      this.es.close();
      this.es = null;
    }
    this.open = false;
  }
}
