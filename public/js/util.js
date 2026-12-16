/*
 * util.js — small helpers used everywhere in the phone app.
 * Owner: Member 3
 */

/**
 * A random id for a new message, e.g. "9f2c4a1be07d33a8c1d2e4f5".
 * The SAME id is used every time the message is re-sent, which is how the
 * server recognises duplicates.
 * Note: crypto.randomUUID() only exists on HTTPS pages. Our phones load the
 * app over plain http://192.168..., so we use crypto.getRandomValues(),
 * which works everywhere.
 */
export function newMessageId() {
  const bytes = new Uint8Array(12);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

/** Size of a string in UTF-8 bytes ("مرحبا" -> 10). */
export function byteLength(text) {
  return new TextEncoder().encode(text).length;
}

const pad = (n) => String(n).padStart(2, '0');

/** 1764000000123 -> "14:05" */
export function formatTime(ms) {
  const d = new Date(ms);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function sameDay(a, b) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

/** Label for a day separator: "Today", "Yesterday", "Monday", or "24 Nov 2026". */
export function formatDay(ms) {
  const d = new Date(ms);
  const today = new Date();
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  if (sameDay(d, today)) return 'Today';
  if (sameDay(d, yesterday)) return 'Yesterday';
  if (today - d < 6 * 86400000) return d.toLocaleDateString('en-GB', { weekday: 'long' });
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

/** Short time for the chat list: "14:05" today, "Yesterday", or "24/11/26". */
export function formatListTime(ms) {
  if (!ms) return '';
  const d = new Date(ms);
  const label = formatDay(ms);
  if (label === 'Today') return formatTime(ms);
  if (label === 'Yesterday') return label;
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: '2-digit', year: '2-digit' });
}

export function formatLastSeen(ms) {
  if (!ms) return '';
  const day = formatDay(ms);
  return `last seen ${day === 'Today' || day === 'Yesterday' ? day.toLowerCase() : day} at ${formatTime(ms)}`;
}

/** Same day key for two timestamps -> no separator between them. */
export function dayKey(ms) {
  const d = new Date(ms);
  return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
}

/** "Omar Khaled" -> "OK", "seif" -> "S" */
export function initials(name) {
  const parts = String(name || '?').trim().split(/\s+/).slice(0, 2);
  return parts.map((p) => p[0] || '').join('').toUpperCase() || '?';
}

/** Stable colour slot 0-7 for a name, so each person keeps the same avatar colour. */
export function colorSlot(name) {
  let hash = 0;
  for (const ch of String(name)) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
  return hash % 8;
}

/** Run `fn` at most once per `ms` milliseconds (the last call wins). */
export function debounce(fn, ms) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}

/** Build a DOM element: el('div', {class: 'x', text: 'hi'}, child1, child2) */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;      // textContent = safe, never HTML
    else if (key === 'html') node.innerHTML = value;        // only used for our own SVG icons
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** <svg><use href="#i-name"></svg> — icons live in the sprite inside index.html */
export function icon(name, cls = '') {
  return `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
}
