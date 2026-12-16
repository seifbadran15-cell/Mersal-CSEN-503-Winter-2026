/*
 * chat1.js — Protocol A on the phone: encode/decode CHAT/1 frames.
 * Owner: Member 1
 *
 * This is the JavaScript twin of server/protocols/chat1_codec.py.
 * Both sides MUST follow the same rules (see docs/PROTOCOL.md):
 *
 *   CHAT/1 SEND           <- start line
 *   id: 9f2c4a1b          <- headers "key: value"
 *   to: u:omar
 *   len: 11               <- body size in UTF-8 BYTES
 *                         <- empty line
 *   hello omar!           <- body
 */
import { byteLength } from './util.js';

export const VERSION = 'CHAT/1';

/** Build wire text. `len` is computed here, never passed in. */
export function encode(type, headers = {}, body = '') {
  const lines = [`${VERSION} ${type}`];
  for (const [key, value] of Object.entries(headers)) {
    if (value === undefined || value === null || key === 'len') continue;
    const v = String(value);
    if (/[\r\n]/.test(v)) throw new Error(`header ${key} contains a line break`);
    lines.push(`${key}: ${v}`);
  }
  if (body) lines.push(`len: ${byteLength(body)}`);
  return `${lines.join('\n')}\n\n${body}`;
}

/** Parse wire text into {type, headers, body}. Throws if the frame breaks the rules. */
export function decode(text) {
  const cut = text.indexOf('\n\n');
  const head = cut === -1 ? text.replace(/\n+$/, '') : text.slice(0, cut);
  const body = cut === -1 ? '' : text.slice(cut + 2);

  const lines = head.split('\n');
  const [version, type, ...rest] = lines[0].trim().split(' ');
  if (version !== VERSION || !type || rest.length) throw new Error('bad start line');

  const headers = {};
  for (const line of lines.slice(1)) {
    const colon = line.indexOf(':');
    if (colon <= 0) throw new Error(`bad header line: ${line}`);
    headers[line.slice(0, colon).trim().toLowerCase()] = line.slice(colon + 1).trim();
  }

  if (body || headers.len !== undefined) {
    const declared = Number(headers.len);
    const actual = byteLength(body);
    if (!Number.isInteger(declared) || declared !== actual) {
      throw new Error(`len says ${headers.len} bytes but body has ${actual}`);
    }
  }
  delete headers.len;
  return { type: type.toUpperCase(), headers, body };
}
