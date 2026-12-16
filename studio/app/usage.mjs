// Usage counter: the Claude limit read from the CLI's messages (« 5-hour limit · resets 3pm »), the pauses it caused,
// and the render time per day, from a line per finished job in <data>/usage.jsonl.
import { appendFileSync, existsSync, mkdirSync, readFileSync } from 'node:fs';
import { dirname } from 'node:path';

/** « 3pm », « 3:30 pm », « 15:30 » -> « 15:00 », « 15:30 » */
const clock = (s) => {
  const m = String(s).trim().toLowerCase().match(/^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$/);
  if (!m) return String(s).trim();
  const h = (Number(m[1]) % 12) + (m[3] === 'pm' ? 12 : m[3] === 'am' ? 0 : Number(m[1]) >= 12 ? 12 : 0);
  return `${String(h).padStart(2, '0')}:${m[2] || '00'}`;
};

/** The Claude limit a CLI message speaks of, or null: { label, resets } (resets « HH:MM » or null) */
export function parseLimit(text) {
  const t = String(text || '');
  const epoch = t.match(/usage limit reached\|(\d{10})/i);
  if (epoch) { const d = new Date(Number(epoch[1]) * 1000); return { label: 'limite atteinte', resets: `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }; }
  const m = t.match(/(?:(\d+)-hour|(weekly)|session|usage|your)?\s*limit\b[^\n]{0,40}?\bresets?\s+(?:at\s+)?(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)/i);
  if (m) return { label: m[1] ? `limite de ${m[1]} h` : m[2] ? 'limite de la semaine' : 'limite atteinte', resets: clock(m[3]) };
  if (/usage limit|rate limit|limit reached|hit your limit|limit exceeded/i.test(t)) return { label: 'limite atteinte', resets: null };
  return null;
}

/** One finished job: { kind, name, seconds, ok, limit } */
export function record(file, entry) {
  mkdirSync(dirname(file), { recursive: true });
  appendFileSync(file, `${JSON.stringify({ at: Date.now(), ...entry })}\n`);
}

const day = (t) => { const d = new Date(t); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const RENDERS = new Set(['video', 'retouche', 'score', 'miniature']);

/** The last 7 days: render minutes per day, Claude pauses met, and the last limit seen (if under 5 h old) */
export function summary(file, now = Date.now()) {
  const rows = existsSync(file) ? readFileSync(file, 'utf8').split('\n').filter(Boolean).map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean) : [];
  const recent = rows.filter((r) => now - r.at < 7 * 864e5);
  const days = {};
  for (const r of recent) if (RENDERS.has(r.kind)) days[day(r.at)] = (days[day(r.at)] || 0) + (r.seconds || 0);
  const limits = recent.filter((r) => r.limit);
  const last = limits.at(-1);
  return { days: Object.entries(days).sort().map(([d, s]) => ({ day: d, seconds: s })), today: days[day(now)] || 0,
    pauses: limits.length, pausesToday: limits.filter((r) => day(r.at) === day(now)).length,
    limit: last && now - last.at < 5 * 36e5 ? { ...last.limit, at: last.at } : null };
}
