// The waiting list: videos to make one after the other (overnight), kept in projets/file-attente.json so a restart
// loses nothing. Only one video renders at a time; the server's tick starts the next one when the computer is free.
import { existsSync, readFileSync, writeFileSync } from 'node:fs';

export const QUALITES = ['brouillon', 'normal', 'haute'];
const read = (file) => { try { return JSON.parse(readFileSync(file, 'utf8')); } catch { return []; } };
const write = (file, list) => writeFileSync(file, JSON.stringify(list, null, 2));

export function list(file) {
  return existsSync(file) ? read(file) : [];
}

/** Add a video to make; returns the new item */
export function add(file, b) {
  if (!String(b.story || '').trim()) throw new Error("Écris l'histoire d'abord.");
  const item = {
    id: Math.random().toString(36).slice(2, 10), state: 'waiting', added: Date.now(),
    story: String(b.story).trim(), title: String(b.title || '').trim().slice(0, 60),
    mode: ['court', 'moyen', 'long'].includes(b.mode) ? b.mode : 'court',
    cast: Array.isArray(b.cast) ? b.cast.map(String).slice(0, 12) : [], series: b.series ? String(b.series) : null, hook: String(b.hook || '').trim().slice(0, 300), style: ['cartoon', 'ref2'].includes(b.style) || /^perso:[a-z0-9_]+$/.test(String(b.style)) ? b.style : '', inspiration: b.inspiration ? String(b.inspiration) : null, search: b.search !== false,
    qualite: QUALITES.includes(b.qualite) ? b.qualite : 'normal',
  };
  item.nuit = typeof b.nuit === 'boolean' ? b.nuit : item.mode === 'long' || item.qualite === 'haute';  // big jobs wait for the night
  write(file, [...list(file), item]);
  return item;
}

/** The night window: from `start` (an hour, 0-23) until 7 in the morning */
export function isNight(date, start = 1) {
  const h = date.getHours();
  return start < 7 ? h >= start && h < 7 : h >= start || h < 7;
}

/** Remove a waiting (or finished) item, or move a waiting one up/down */
export function change(file, id, action) {
  const items = list(file);
  const i = items.findIndex((x) => x.id === id);
  if (i < 0) throw new Error('Élément introuvable.');
  if (items[i].state === 'running') throw new Error('Cette vidéo est en cours : attends la fin.');
  if (action === 'remove') items.splice(i, 1);
  else if (action === 'up' || action === 'down') {
    const j = action === 'up' ? i - 1 : i + 1;
    if (j >= 0 && j < items.length && items[j].state === 'waiting') [items[i], items[j]] = [items[j], items[i]];
  } else if (action === 'nuit' || action === 'jour') items[i].nuit = action === 'nuit';  // « Lancer cette nuit » or as soon as possible
  else if (action === 'retry') Object.assign(items[i], { state: 'waiting', error: null, job: null });
  else throw new Error('Action inconnue.');
  write(file, items);
  return items;
}

/** The next item to start, marked running (null when something already runs or nothing waits); night items wait for the night */
export function next(file, busy, now = new Date(), startHour = 1) {
  const items = list(file);
  if (busy || items.some((x) => x.state === 'running')) return null;
  const night = isNight(now, startHour);
  const item = items.find((x) => x.state === 'waiting' && (!x.nuit || night));
  if (!item) return null;
  item.state = 'running';
  item.started = Date.now();
  write(file, items);
  return item;
}

export function finish(file, id, patch) {
  const items = list(file);
  const item = items.find((x) => x.id === id);
  if (item) { Object.assign(item, patch, { ended: Date.now() }); write(file, items); }
}

/** After a restart, a video that was running has no process any more: it goes back first in line */
export function recover(file) {
  const items = list(file);
  if (!items.some((x) => x.state === 'running')) return;
  items.forEach((x) => { if (x.state === 'running') Object.assign(x, { state: 'waiting', job: null, note: 'reprise après un redémarrage' }); });
  write(file, items);
}
