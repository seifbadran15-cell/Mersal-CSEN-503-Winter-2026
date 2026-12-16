/*
 * bench.js — the latency test used for the performance section of the report.
 * Owner: Member 3
 *
 * Phone clocks are not synchronised, so we never subtract a time taken on
 * phone A from a time taken on phone B. Everything is measured on THIS phone:
 *
 *   t0 = now -> message goes  A -> server -> B
 *               receipt comes B -> server -> A  -> t1 = now
 *   round trip = t1 - t0        one-way ≈ round trip / 2
 *
 * Messages are sent one after another (never two in flight), kind = 'bench',
 * so they are not shown in either chat.
 */
import { api } from './api.js';

const TIMEOUT_MS = 5000;

function percentile(sorted, p) {
  if (!sorted.length) return 0;
  const index = Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1);
  return sorted[Math.max(index, 0)];
}

/**
 * Run `count` round trips to the user `peerKey` ('u:omar').
 * onProgress(done, count) is called after each one.
 */
export async function runLatencyTest(connection, peerKey, { count = 50, label = '', onProgress } = {}) {
  const rtts = [];
  let lost = 0;
  for (let i = 0; i < count; i += 1) {
    const { id, t0, done } = connection.sendBench(peerKey);
    const timeout = new Promise((resolve) => setTimeout(() => resolve(null), TIMEOUT_MS));
    const t1 = await Promise.race([done, timeout]);
    if (t1 === null) {
      lost += 1;
      connection.cancelBench(id);
    } else {
      rtts.push(t1 - t0);
    }
    onProgress?.(i + 1, count);
  }

  const sorted = [...rtts].sort((a, b) => a - b);
  const avg = rtts.reduce((s, v) => s + v, 0) / (rtts.length || 1);
  const round = (v) => Math.round(v * 10) / 10;
  const result = {
    protocol: connection.protocol,
    samples: rtts.length,
    lost,
    // one-way latency estimate = round trip / 2
    avg_ms: round(avg / 2),
    p95_ms: round(percentile(sorted, 95) / 2),
    min_ms: round((sorted[0] || 0) / 2),
    max_ms: round((sorted[sorted.length - 1] || 0) / 2),
    label,
  };
  api.reportBench(result).catch(() => {});   // shows up on the dashboard
  return result;
}
