// The Connexions page: every setting of the studio. Service keys go to Town Story Engine's keys.env, this computer's
// own settings (backup, data folder) to reglages.env (paths.mjs), one KEY=value line each, both outside the repo;
// nothing here ever sends a stored value back to the page or prints it.
import { randomBytes } from 'node:crypto';
import { accessSync, constants, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, isAbsolute } from 'node:path';

/** Each entry of the page: form field -> the line it is stored in */
export const FIELDS = {
  elevenlabs: { key: 'ELEVENLABS_API_KEY' },
  postiz: { url: 'POSTIZ_URL', key: 'POSTIZ_API_KEY' },
  youtube: { clientId: 'YT_CLIENT_ID', clientSecret: 'YT_CLIENT_SECRET' },
  instagram: { userId: 'IG_USER_ID', token: 'IG_ACCESS_TOKEN' },
  freesound: { key: 'FREESOUND_API_KEY' },
  sauvegarde: { server: 'STUDIO_BACKUP_HOST', user: 'STUDIO_BACKUP_USER', key: 'STUDIO_BACKUP_KEY', dir: 'STUDIO_BACKUP_DIR' },
  donnees: { dir: 'STUDIO_DATA' },
};
/** The only lines the studio writes */
export const NAMES = [...Object.values(FIELDS).flatMap((f) => Object.values(f)), 'YT_REFRESH_TOKEN'];

/** Refuses backup settings ssh or the remote shell could read as something else; the studio only writes and deletes
    inside a folder of its own (a `studio-tiktok…` part in the path) */
export function checkBackup({ server, user, key, dir }) {
  if (!server || !dir) throw new Error('Il faut au moins le serveur et le dossier distant.');
  if (!/^[A-Za-z0-9][\w.:-]*$/.test(server)) throw new Error('Serveur : un nom ou une adresse, sans « utilisateur@ ».');
  if (user && !/^[A-Za-z_][\w.-]*$/.test(user)) throw new Error('Utilisateur invalide.');
  if (key && key.startsWith('-')) throw new Error('Chemin de clé SSH invalide.');
  const parts = dir.split('/').filter(Boolean);
  if (!/^\/[\w./-]+$/.test(dir) || parts.some((p) => p === '.' || p === '..') || !parts.some((p) => p.startsWith('studio-tiktok'))) {
    throw new Error('Dossier distant refusé : chemin absolu, sans espace, avec un dossier « studio-tiktok » (ex. /srv/sauvegardes/studio-tiktok).');
  }
}

const CHECKS = {
  elevenlabs: (v) => { if (!v.key) throw new Error('Colle ta clé ElevenLabs.'); },
  postiz: (v) => { if (!/^https?:\/\/\S+$/.test(v.url) || !v.key) throw new Error('Colle l\'adresse de l\'API (…/api/public/v1) et la clé.'); },
  youtube: (v) => { if (!/^[\w.-]+\.apps\.googleusercontent\.com$/.test(v.clientId) || !v.clientSecret) throw new Error('ID client (…apps.googleusercontent.com) et code secret attendus.'); },
  instagram: (v) => { if (!/^\d{5,30}$/.test(v.userId) || !v.token) throw new Error('Identifiant du compte (chiffres) et jeton attendus.'); },
  freesound: (v) => { if (!/^\S+$/.test(v.key)) throw new Error('Colle ta clé Freesound.'); },
  sauvegarde: checkBackup,
  donnees: (v) => {
    try { if (!isAbsolute(v.dir) || !statSync(v.dir).isDirectory()) throw new Error(); accessSync(v.dir, constants.W_OK); }
    catch { throw new Error('Donne le chemin complet d\'un dossier qui existe et où l\'on peut écrire.'); }
  },
};

/** What an entry's form means: `values` = what was typed over what is stored (checked), `updates` = the typed lines */
export function entry(service, body, stored) {
  if (!Object.hasOwn(FIELDS, service)) throw new Error('Action inconnue.');
  const values = {}, updates = {};
  for (const [f, name] of Object.entries(FIELDS[service])) {
    const typed = String(body[f] ?? '').trim();
    if (typed) updates[name] = typed;
    values[f] = typed || stored[name] || '';
  }
  // a stored key must never be sent to an address it was not given for
  if (service === 'postiz' && updates.POSTIZ_URL && updates.POSTIZ_URL !== stored.POSTIZ_URL && !updates.POSTIZ_API_KEY) {
    throw new Error('Nouvelle adresse : colle aussi la clé.');
  }
  CHECKS[service](values);
  return { values, updates };
}

/** Set (or empty, with null) some lines of keys.env, keeping every other line and comment as it was */
export function setKeys(file, updates) {
  for (const [k, v] of Object.entries(updates)) {
    if (!NAMES.includes(k)) throw new Error(`Nom de clé inconnu : ${k}`);
    if (v != null && (typeof v !== 'string' || /[\r\n]/.test(v) || v.length > 2000)) throw new Error('Valeur invalide.');
  }
  const lines = existsSync(file) ? readFileSync(file, 'utf8').split(/\r?\n/) : ['# Your private keys. This file stays on your computer.'];
  const left = new Set(Object.keys(updates));
  const out = lines.map((line) => {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=/);
    if (!m || !left.has(m[1])) return line;
    left.delete(m[1]);
    return `${m[1]}=${(updates[m[1]] ?? '').trim()}`;
  });
  while (out.length && out.at(-1) === '') out.pop();
  for (const k of left) out.push(`${k}=${(updates[k] ?? '').trim()}`);
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, `${out.join('\n')}\n`);
}

// ---------------------------------------------------------------- Google (YouTube) sign-in, on this computer
export const GOOGLE = {
  auth: () => process.env.STUDIO_GOOGLE_AUTH_URL || 'https://accounts.google.com/o/oauth2/v2/auth',
  token: () => process.env.STUDIO_GOOGLE_TOKEN_URL || 'https://oauth2.googleapis.com/token',
  revoke: () => process.env.STUDIO_GOOGLE_REVOKE_URL || 'https://oauth2.googleapis.com/revoke',
  scope: 'https://www.googleapis.com/auth/youtube.force-ssl https://www.googleapis.com/auth/yt-analytics.readonly',
};
const states = new Map();  // state -> expiry: a sign-in answer must come from a sign-in this studio started

export function googleStart(keys, redirect) {
  if (!keys.YT_CLIENT_ID || !keys.YT_CLIENT_SECRET) throw new Error('Colle d\'abord l\'ID client et le code secret.');
  const state = randomBytes(16).toString('hex');
  states.set(state, Date.now() + 10 * 60e3);
  const q = new URLSearchParams({ client_id: keys.YT_CLIENT_ID, redirect_uri: redirect, response_type: 'code', scope: GOOGLE.scope,
    access_type: 'offline', prompt: 'consent', state });
  return `${GOOGLE.auth()}?${q}`;
}

/** The refresh token for the code Google sent back (the state must be one we made, used once) */
export async function googleFinish(keys, { code, state }, redirect) {
  const until = states.get(state);
  states.delete(state);
  if (!until || until < Date.now()) throw new Error('Connexion expirée ou inconnue : recommence depuis la page Connexions.');
  const r = await fetch(GOOGLE.token(), { method: 'POST', body: new URLSearchParams({ code, client_id: keys.YT_CLIENT_ID,
    client_secret: keys.YT_CLIENT_SECRET, redirect_uri: redirect, grant_type: 'authorization_code' }) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok || !j.refresh_token) throw new Error(`Google a refusé (${j.error_description || j.error || r.status}).`);
  return j.refresh_token;
}

export async function googleRevoke(token) {
  if (!token) return;
  await fetch(GOOGLE.revoke(), { method: 'POST', body: new URLSearchParams({ token }) }).catch(() => {});
}
