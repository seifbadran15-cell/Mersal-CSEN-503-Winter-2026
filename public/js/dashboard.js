/*
 * dashboard.js — polls GET /api/metrics every second and draws the numbers.
 * Owner: Member 1
 */
import { el, formatTime } from './util.js';

const $ = (id) => document.getElementById(id);
const nf = new Intl.NumberFormat('en-US');

function bytes(n) {
  if (n == null) return '–';
  if (n < 1024) return `${Math.round(n)} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

function duration(s) {
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

const ms = (v) => (v == null ? '–' : `${Number(v).toFixed(v < 10 ? 1 : 0)}`);

// ------------------------------------------------------------ sparkline
/** A 60-point line with a hover crosshair + tooltip. `format` prints a value. */
function sparkline(container, values, format) {
  const w = container.clientWidth || 300;
  const h = container.clientHeight || 56;
  const max = Math.max(...values, 1);
  const x = (i) => (i / (values.length - 1)) * w;
  const y = (v) => h - 2 - (v / max) * (h - 8);
  const pts = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  container.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img">
      <polygon class="area" points="0,${h} ${pts} ${w},${h}"></polygon>
      <line class="base" x1="0" y1="${h - 0.5}" x2="${w}" y2="${h - 0.5}"></line>
      <polyline class="line" points="${pts}"></polyline>
    </svg>`;
  container.dataset.values = JSON.stringify(values);
  container.format = format;
  if (container.hoverIndex != null) drawHover(container, container.hoverIndex);
}

function drawHover(container, i) {
  const values = JSON.parse(container.dataset.values || '[]');
  if (!values.length) return;
  const svg = container.querySelector('svg');
  const w = container.clientWidth;
  const h = container.clientHeight;
  const max = Math.max(...values, 1);
  const xx = (i / (values.length - 1)) * w;
  const yy = h - 2 - (values[i] / max) * (h - 8);
  svg.querySelectorAll('.cross, .pt').forEach((n) => n.remove());
  svg.insertAdjacentHTML('beforeend',
    `<line class="cross" x1="${xx}" y1="0" x2="${xx}" y2="${h}"></line><circle class="pt" cx="${xx}" cy="${yy}" r="4"></circle>`);
  let tip = container.querySelector('.spark-tip');
  if (!tip) { tip = el('div', { class: 'spark-tip' }); container.append(tip); }
  tip.style.left = `${Math.min(Math.max(xx, 40), w - 40)}px`;
  tip.textContent = `${container.format(values[i])} · ${values.length - 1 - i}s ago`;
}

function enableHover(container) {
  container.addEventListener('pointermove', (e) => {
    const rect = container.getBoundingClientRect();
    const values = JSON.parse(container.dataset.values || '[]');
    const i = Math.round(((e.clientX - rect.left) / rect.width) * (values.length - 1));
    container.hoverIndex = Math.max(0, Math.min(values.length - 1, i));
    drawHover(container, container.hoverIndex);
  });
  container.addEventListener('pointerleave', () => {
    container.hoverIndex = null;
    container.querySelector('.spark-tip')?.remove();
    container.querySelectorAll('.cross, .pt').forEach((n) => n.remove());
  });
}

// --------------------------------------------------------------- render
function render(m) {
  $('dash-sub').textContent = `Mersal · ${location.host} · up ${duration(m.uptime_s)}`;
  $('t-conn').textContent = m.connections.total;
  $('t-conn-split').textContent = `${m.connections.ws} WebSocket · ${m.connections.http} HTTP + SSE`;
  $('t-users').textContent = m.users_online;
  $('t-users-sub').textContent = [...new Set(m.clients.map((c) => c.user))].join(', ') || ' ';
  $('t-rate').innerHTML = `${m.rates.msgs_in.toFixed(1)}<small>msg/s</small>`;
  $('t-bytes').textContent = `${bytes(m.rates.bytes_in + m.rates.bytes_out)}/s`;
  $('t-rtt').innerHTML = m.avg_ws_rtt_ms == null ? '–' : `${ms(m.avg_ws_rtt_ms)}<small>ms</small>`;
  $('t-proc').innerHTML = m.avg_processing_ms == null ? '–' : `${ms(m.avg_processing_ms)}<small>ms</small>`;

  sparkline($('spark-msgs'), m.history.msgs_in, (v) => `${v} msg/s`);
  sparkline($('spark-bytes'), m.history.bytes, (v) => `${bytes(v)}/s`);

  const t = m.totals;
  $('n-msgs').textContent = nf.format(t.messages_in);
  $('n-out').textContent = nf.format(t.deliveries_out);
  $('n-receipts').textContent = nf.format(t.receipts);
  $('n-dups').textContent = nf.format(t.duplicates_blocked);
  $('n-sync').textContent = nf.format(t.synced_after_reconnect);
  $('n-auth').textContent = nf.format(t.logins_and_reconnects);
  $('n-err').textContent = nf.format(t.errors);

  const tag = (p) => el('span', { class: `ptag ${p}`, text: p === 'ws' ? 'WS' : 'HTTP' });
  const num = (v) => el('td', { class: 'num', text: v });

  $('conn-rows').replaceChildren(...(m.clients.length ? m.clients.map((c) => el('tr', {},
    el('td', { text: c.user }), el('td', {}, tag(c.protocol)), el('td', { text: c.address }),
    num(duration(c.connected_for_s)), num(c.rtt_ms == null ? '–' : `${ms(c.rtt_ms)} ms`), num(c.queued))) :
    [el('tr', {}, el('td', { colspan: 6, class: 'muted', text: 'No phones connected yet.' }))]));

  $('proto-rows').replaceChildren(...['ws', 'http'].map((p) => {
    const s = m.per_protocol[p];
    return el('tr', {}, el('td', {}, tag(p), p === 'ws' ? '  CHAT/1 over WebSocket' : '  HTTP + Server-Sent Events'),
      num(s.active), num(s.opened), num(nf.format(s.messages_in)), num(bytes(s.bytes_in)), num(bytes(s.bytes_out)),
      num(s.avg_bytes_per_frame_in == null ? '–' : `${s.avg_bytes_per_frame_in} B`));
  }));

  if (m.bench.length) {
    $('bench-rows').replaceChildren(...m.bench.map((b) => el('tr', {},
      el('td', { text: formatTime(b.at) }), el('td', { text: b.user }), el('td', {}, tag(b.protocol)),
      el('td', { text: b.label || '–' }), num(b.samples), num(`${b.avg_ms} ms`), num(`${b.p95_ms} ms`),
      num(`${b.min_ms} ms`), num(`${b.max_ms} ms`), num(b.lost))));
  }
}

// ----------------------------------------------------------------- loop
async function poll() {
  try {
    const res = await fetch('/api/metrics', { cache: 'no-store' });
    render(await res.json());
    $('live').dataset.ok = 'true';
    $('live-text').textContent = 'Live';
  } catch {
    $('live').dataset.ok = 'false';
    $('live-text').textContent = 'Server unreachable';
  }
  setTimeout(poll, 1000);
}

enableHover($('spark-msgs'));
enableHover($('spark-bytes'));
poll();
