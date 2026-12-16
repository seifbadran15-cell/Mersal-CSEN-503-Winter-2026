/*
 * ws-client.js — Protocol A transport on the phone: CHAT/1 over a WebSocket.
 * Owner: Member 2
 *
 * A "transport" only moves events. It turns CHAT/1 frames into the same plain
 * event objects that http-client.js produces, so connection.js does not care
 * which protocol is in use:
 *
 *   {type:'welcome', user, conn, sync}       login accepted, N missed messages follow
 *   {type:'ack', id, seq, sent, duplicate}   the server saved my message
 *   {type:'message', seq, id, from, to, body, ...}
 *   {type:'receipt', seq, id, by, delivered, total}
 *   {type:'presence', user, online, last_seen}
 *   {type:'pong', rtt}                       heartbeat answer (round-trip time)
 *   {type:'heartbeat'}                       the server pinged us (it is alive)
 *   {type:'error', code, reason, ref}
 */
import { decode, encode } from '../chat1.js';

const num = (v) => (v === undefined || v === '' ? null : Number(v));

export class WSTransport {
  constructor({ token, lastSeq, onEvent, onClose }) {
    this.name = 'ws';
    this.token = token;
    this.lastSeq = lastSeq;
    this.onEvent = onEvent;
    this.onClose = onClose;
    this.ws = null;
    this.bytesOut = 0;
  }

  connect() {
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${scheme}://${location.host}/ws`);
    this.ws = ws;
    // Step 1 of CHAT/1: the first frame is AUTH, with the last seq we have.
    ws.onopen = () => this.#write(encode('AUTH', { token: this.token, 'last-seq': this.lastSeq }));
    ws.onmessage = (e) => this.#onFrame(e.data);
    ws.onclose = () => this.onClose();
    ws.onerror = () => {};           // onclose always follows; it handles everything
  }

  isOpen() {
    return this.ws && this.ws.readyState === WebSocket.OPEN;
  }

  /** Send a chat message. Returns false if the socket is not open (it stays in the outbox). */
  send(msg) {
    if (!this.isOpen()) return false;
    this.#write(encode('SEND', { id: msg.id, to: msg.to, kind: msg.kind, ts: msg.ts }, msg.body));
    return true;
  }

  receipt(seqs) {
    if (this.isOpen()) this.#write(encode('RECEIPT', { seq: seqs.join(',') }));
  }

  ping() {
    if (this.isOpen()) this.#write(encode('PING', { t: performance.now().toFixed(1) }));
  }

  close() {
    if (!this.ws) return;
    this.ws.onclose = this.ws.onmessage = this.ws.onopen = null;   // no reconnect for a deliberate close
    this.ws.close();
    this.ws = null;
  }

  #write(text) {
    this.ws.send(text);
    this.bytesOut += new TextEncoder().encode(text).length;
  }

  #onFrame(text) {
    let f;
    try {
      f = decode(text);
    } catch (err) {
      console.warn('ignored a bad CHAT/1 frame from the server:', err.message);
      return;
    }
    const h = f.headers;
    switch (f.type) {
      case 'WELCOME':
        return this.onEvent({ type: 'welcome', user: h.user, conn: num(h.conn), sync: num(h.sync) });
      case 'ACK':
        return this.onEvent({ type: 'ack', id: h.id, seq: num(h.seq), sent: num(h.sent), duplicate: h.dup === '1' });
      case 'DELIVER':
        return this.onEvent({
          type: 'message', seq: num(h.seq), id: h.id, from: h.from, from_name: h['from-name'],
          to: h.to, kind: h.kind || 'text', protocol: h.protocol, ts: num(h.ts), sent: num(h.sent),
          body: f.body, delivered: num(h.delivered), total: num(h.total),
        });
      case 'RECEIPT':
        return this.onEvent({ type: 'receipt', seq: num(h.seq), id: h.id, by: h.by,
          delivered: num(h.delivered), total: num(h.total) });
      case 'PRESENCE':
        return this.onEvent({ type: 'presence', user: h.user, online: h.online === '1', last_seen: num(h['last-seen']) });
      case 'PING':   // the server checks we are alive -> answer immediately
        this.#write(encode('PONG', { t: h.t }));
        return this.onEvent({ type: 'heartbeat' });
      case 'PONG':
        return this.onEvent({ type: 'pong', rtt: performance.now() - Number(h.t) });
      case 'ERR':
        return this.onEvent({ type: 'error', code: h.code, reason: f.body, ref: h.ref });
      default:
        console.warn('unknown frame type', f.type);
    }
  }
}
