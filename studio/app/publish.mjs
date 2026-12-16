// Publishing a finished video through Postiz's public API (docs.postiz.com/public-api).
// The server's address and key live only in Town Story Engine's keys.env (git-ignored), with the other keys:
//   POSTIZ_URL=https://<your postiz>/api/public/v1     (Postiz cloud: https://api.postiz.com/public/v1)
//   POSTIZ_API_KEY=<the key from Postiz › Settings › Public API>
// Nothing is sent anywhere unless both are set and the person confirmed the post in the page.
import { existsSync, readFileSync, statSync } from 'node:fs';
import { basename, join } from 'node:path';

/** KEY=value lines of keys.env (comments and blanks skipped); the environment wins */
export function readKeys(file) {
  const keys = {};
  if (existsSync(file)) {
    for (const line of readFileSync(file, 'utf8').split(/\r?\n/)) {
      const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
      if (m && !line.trim().startsWith('#')) keys[m[1]] = m[2].replace(/^["']|["']$/g, '');
    }
  }
  for (const k of Object.keys(process.env)) if (/^(POSTIZ|YT|IG|ELEVENLABS|FREESOUND)_/.test(k)) keys[k] = process.env[k];
  return keys;
}

export const configured = (keys) => Boolean(keys.POSTIZ_URL && keys.POSTIZ_API_KEY);

/** The platforms the studio publishes to, by Postiz's integration identifier */
export const PLATFORMS = { tiktok: 'TikTok', instagram: 'Instagram', 'instagram-standalone': 'Instagram', youtube: 'YouTube' };

/** Each platform's settings, as Postiz's providers want them */
export function settingsFor(identifier, { title }) {
  if (identifier === 'tiktok') {
    return { __type: 'tiktok', title: title.slice(0, 90), privacy_level: 'PUBLIC_TO_EVERYONE', duet: true, stitch: true, comment: true,
      autoAddMusic: 'no', brand_content_toggle: false, brand_organic_toggle: false, content_posting_method: 'DIRECT_POST', video_made_with_ai: true };
  }
  if (identifier === 'instagram' || identifier === 'instagram-standalone') {
    return { __type: identifier, post_type: 'post', is_trial_reel: false, collaborators: [], made_with_ai: true };
  }
  if (identifier === 'youtube') {
    return { __type: 'youtube', title: title.slice(0, 100).padEnd(2, '.'), type: 'public', selfDeclaredMadeForKids: 'no', tags: [], made_with_ai: true };
  }
  throw new Error(`Plateforme non prise en charge : ${identifier}`);
}

/**
 * The body of POST /posts: one post per chosen account, the video on each, the thumbnail as YouTube's.
 * when: null = now, else an ISO date. media: { video: {id, path}, thumb: {id, path} | null }
 */
export function postBody({ accounts, text, title, when, media }) {
  if (!accounts.length) throw new Error('Choisis au moins une plateforme.');
  if (!text.trim()) throw new Error('Écris le texte de la publication.');
  if (!title.trim()) throw new Error('Écris un titre.');
  if (when && Number.isNaN(Date.parse(when))) throw new Error('Date invalide.');
  if (when && Date.parse(when) < Date.now() - 60_000) throw new Error('Cette date est déjà passée.');
  return {
    type: when ? 'schedule' : 'now',
    date: new Date(when || Date.now()).toISOString(),
    shortLink: false,
    tags: [],
    posts: accounts.map((a) => {
      const settings = settingsFor(a.identifier, { title: title.trim() });
      if (a.identifier === 'youtube' && media.thumb) settings.thumbnail = media.thumb;
      const video = { id: media.video.id, path: media.video.path };
      if (a.identifier !== 'youtube') video.thumbnailTimestamp = 1000;  // the cover: 1 s in, where the hook already moves
      return { integration: { id: a.id }, value: [{ content: text.trim(), image: [video] }], settings };
    }),
  };
}

async function call(keys, path, init = {}) {
  const r = await fetch(keys.POSTIZ_URL.replace(/\/+$/, '') + path, { ...init, headers: { Authorization: keys.POSTIZ_API_KEY, ...(init.headers || {}) } });
  const text = await r.text();
  if (!r.ok) {
    const why = { 401: 'clé Postiz refusée', 403: 'accès refusé', 413: 'fichier trop gros', 429: 'trop de publications cette heure-ci (limite Postiz)' }[r.status];
    throw new Error(`Postiz : ${why || `erreur ${r.status}`}${text ? ` (${text.slice(0, 200)})` : ''}`);
  }
  return text ? JSON.parse(text) : null;
}

/** The accounts connected in Postiz that the studio can publish to */
export async function accounts(keys) {
  const list = await call(keys, '/integrations');
  return list.filter((i) => PLATFORMS[i.identifier] && !i.disabled)
    .map((i) => ({ id: i.id, identifier: i.identifier, platform: PLATFORMS[i.identifier], name: i.name, picture: i.picture, reconnect: Boolean(i.reconnectSuggested) }));
}

async function upload(keys, file, type) {
  const form = new FormData();
  form.append('file', new Blob([readFileSync(file)], { type }), basename(file));
  const r = await call(keys, '/upload', { method: 'POST', body: form });
  return { id: r.id, path: r.path };
}

/** Upload the video (file: export.mp4 or a version such as export.en.mp4) and the thumbnail when YouTube is chosen, then create the post(s). */
/** Why publishing this project should wait (quality control red or out of date), or null. No qc.json: a video made
 * before the control, not blocked. */
export function qcBlock(dir) {
  const report = join(dir, 'qc.json'), mp4 = join(dir, 'export.mp4');
  if (!existsSync(report)) return null;
  if (existsSync(mp4) && statSync(mp4).mtimeMs > statSync(report).mtimeMs) return 'La vidéo a changé depuis le contrôle qualité : relance-le.';
  let qc = {};
  try { qc = JSON.parse(readFileSync(report, 'utf8')); } catch { /* unreadable: blocked below */ }
  return qc.ok === true ? null : `Contrôle qualité : ${qc.rouges || 'des'} point(s) rouge(s).`;
}

export async function publish(keys, { dir, file = 'export.mp4', accountIds, text, title, when }) {
  const all = await accounts(keys);
  const chosen = all.filter((a) => accountIds.includes(a.id));
  if (!chosen.length || chosen.length !== accountIds.length) throw new Error('Un compte choisi n\'est plus connecté dans Postiz.');
  postBody({ accounts: chosen, text, title, when, media: { video: { id: '', path: '' } } });  // check everything before uploading
  const video = await upload(keys, join(dir, file), 'video/mp4');
  const thumbFile = join(dir, 'miniature.jpg');
  const thumb = chosen.some((a) => a.identifier === 'youtube') && existsSync(thumbFile) ? await upload(keys, thumbFile, 'image/jpeg') : null;
  const created = await call(keys, '/posts', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify(postBody({ accounts: chosen, text, title, when, media: { video, thumb } })) });
  return { posts: created, when: when || null, platforms: chosen.map((a) => a.platform) };
}

/** One number per metric ("Likes", "Comments", …) for a published post over the last `days` days */
/** Posts planned or published between two dates (ISO), for the calendar: date, network, account, state, text start */
export async function scheduled(keys, from, to) {
  const ok = (d) => !Number.isNaN(Date.parse(d));
  if (!ok(from) || !ok(to)) throw new Error('Dates invalides.');
  const q = new URLSearchParams({ startDate: new Date(from).toISOString(), endDate: new Date(to).toISOString() });
  const r = await call(keys, `/posts?${q}`);
  const list = Array.isArray(r) ? r : r.posts || [];
  return list.filter((x) => !x.deletedAt).map((x) => ({
    id: x.id, at: x.publishDate, state: x.state || x.status || null, url: x.releaseURL || null,
    platform: PLATFORMS[x.integration?.providerIdentifier] || x.integration?.providerIdentifier || '?',
    account: x.integration?.name || '', text: String(x.content || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 90),
  })).sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
}

export async function postStats(keys, postId, days = 30) {
  const list = await call(keys, `/analytics/post/${encodeURIComponent(postId)}?date=${days}`);
  const out = {};
  for (const m of list || []) {
    const pts = (m.data || []).map((d) => Number(d.total) || 0);
    out[m.label] = m.total != null ? Number(m.total) : m.aggregation === 'sum' ? pts.reduce((a, b) => a + b, 0) : pts.at(-1) ?? 0;
  }
  return out;
}
