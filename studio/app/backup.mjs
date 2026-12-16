// Nightly backup to your own server over SSH (set on the Connexions page), in dated snapshots kept 14 days.
//   node studio/app/backup.mjs                          back up now
//   node studio/app/backup.mjs list                     the snapshots on the server, with what each one added
//   node studio/app/backup.mjs restore <snapshot> [dossier] [--remplacer]
//   node studio/app/backup.mjs install                  the Windows task, every night at 03:30 (pnpm backup:install)
// Windows has no rsync: each run sends a tar of the files changed since the last snapshot (by its .manifest.json).
// On the server, a snapshot starts as hard links of the previous one (cp -al), so each one is whole but costs only
// what changed. Never sent: keys, *.env, tokens, caches, node_modules, frames.
import { spawn, spawnSync } from 'node:child_process';
import { appendFileSync, closeSync, createReadStream, existsSync, mkdirSync, openSync, readdirSync, readFileSync, statSync, utimesSync, writeFileSync, writeSync } from 'node:fs';
import { dirname, join, resolve, sep } from 'node:path';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';
import { checkBackup, FIELDS } from './accounts.mjs';
import { readKeys } from './publish.mjs';
// the nightly task passes the folders on its command line: it has no environment of its own
for (const [flag, key] of [['--projets', 'STUDIO_PROJECTS'], ['--moteur', 'TOWN_STORY_DIR']]) {
  const i = process.argv.indexOf(flag);
  if (i > 1 && process.argv[i + 1]) process.env[key] = process.argv[i + 1];
}
const { DATA, PROJECTS, SETTINGS, TS } = await import('./paths.mjs');

export const DISABLED = 'Sauvegarde désactivée : règle un serveur et un dossier sur la page Connexions.';
/** The backup settings as they are now (the environment wins); throws when there are none or they are refused */
export function config(env = process.env, file = SETTINGS) {
  const stored = readKeys(file);
  const v = Object.fromEntries(Object.entries(FIELDS.sauvegarde).map(([f, name]) => [f, env[name] || stored[name] || '']));
  if (!v.server || !v.dir) throw new Error(DISABLED);
  checkBackup(v);
  return { host: v.user ? `${v.user}@${v.server}` : v.server, key: v.key, dir: v.dir.replace(/\/+$/, '') };
}
export const STATE = join(DATA, 'sauvegarde', 'etat.json');
export const KEEP_DAYS = 14;
const SNAP = /^\d{4}-\d{2}-\d{2}_\d{6}$/;
const MIN_FREE = 512e6;  // never fill the server's disk: it runs other things

/** What is backed up: projects (videos, series, references, settings), the characters and their pictures, engine settings */
export const sources = () => [['projets', PROJECTS], ['moteur/avatars_classic', join(TS, 'avatars_classic')], ['moteur/avatars', join(TS, 'avatars')],
  ['moteur/assets/avatars_classic', join(TS, 'assets', 'avatars_classic')], ['moteur/assets/generated', join(TS, 'assets', 'generated')],
  ['moteur/settings.json', join(TS, 'settings.json')]];

// ---------------------------------------------------------------- rules (unit-tested)
const SKIP_DIRS = new Set(['node_modules', 'frames', 'cache', '.cache', '__pycache__', '.git', '.apercus', 'media-runs']);
const SKIP_FILE = /(^|\/)([^/]*\.env|\.env\.[^/]*|[^/]*(secret|token|credential|password)[^/]*|poster\.jpg|[^/]*\.(tmp|part|blend1|pyc)|desktop\.ini|thumbs\.db)$/i;
/** True for a path (with /) that must never leave the PC or is cheap to rebuild */
export const excluded = (rel) => rel.split('/').some((s) => SKIP_DIRS.has(s)) || SKIP_FILE.test(rel);

/** Every file to back up: { 'projets/x/export.mp4': [size, mtime seconds] } */
export function scan(list = sources()) {
  const out = {};
  const walk = (abs, rel) => {
    let st;
    try { st = statSync(abs); } catch { return; }
    if (st.isDirectory()) { for (const d of readdirSync(abs, { withFileTypes: true })) if (!d.isSymbolicLink()) { const r = `${rel}/${d.name}`; if (!excluded(r)) walk(join(abs, d.name), r); } }
    else if (st.isFile() && !excluded(rel)) out[rel] = [st.size, Math.floor(st.mtimeMs / 1000)];
  };
  for (const [name, abs] of list) walk(abs, name);
  return out;
}

/** What changed between two manifests: files to send, files to delete on the server */
export function diff(prev, cur) {
  const changed = Object.keys(cur).filter((p) => !prev[p] || prev[p][0] !== cur[p][0] || prev[p][1] !== cur[p][1]);
  const removed = Object.keys(prev).filter((p) => !cur[p]);
  return { changed, removed };
}

const parseName = (n) => { const m = n.match(/^(\d{4})-(\d{2})-(\d{2})_(\d{2})(\d{2})(\d{2})$/); return m ? new Date(m[1], m[2] - 1, m[3], m[4], m[5], m[6]) : null; };
export const snapName = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}_${[d.getHours(), d.getMinutes(), d.getSeconds()].map((x) => String(x).padStart(2, '0')).join('')}`;

/** The snapshots to delete: older than `days`, but never the newest one */
export function prune(names, now = new Date(), days = KEEP_DAYS) {
  const snaps = names.filter((n) => SNAP.test(n)).sort();
  return snaps.slice(0, -1).filter((n) => now - parseName(n) > days * 864e5);
}

// ---------------------------------------------------------------- tar (ustar + pax for long names), written and read here
const octal = (n, len) => `${n.toString(8).padStart(len - 1, '0')}\0`;
function header(name, size, mtime, type = '0') {
  const h = Buffer.alloc(512);
  h.write(name, 0, 100, 'utf8');
  h.write(octal(type === '5' ? 0o755 : 0o644, 8), 100); h.write(octal(0, 8), 108); h.write(octal(0, 8), 116);
  h.write(octal(size, 12), 124); h.write(octal(mtime, 12), 136); h.write('        ', 148); h.write(type, 156);
  h.write('ustar\0', 257); h.write('00', 263);
  h.write(`${octal(h.reduce((a, b) => a + b, 0), 7)} `, 148);
  return h;
}
const pad = (n) => Buffer.alloc((512 - (n % 512)) % 512);
function* entryHead(name, size, mtime) {
  if (size >= 8 ** 11) throw new Error(`Fichier trop gros pour la sauvegarde : ${name}`);
  if (Buffer.byteLength(name) > 100) {
    const body = ` path=${name}\n`;
    let n = Buffer.byteLength(body) + 1;
    while (String(n).length + Buffer.byteLength(body) !== n) n += 1;
    const rec = Buffer.from(`${n}${body}`);
    yield header('PaxHeader', rec.length, mtime, 'x'); yield rec; yield pad(rec.length);
  }
  yield header(name, size, mtime);
}

/** A tar stream of `files` ({ rel: [size, mtime] } read from `where(rel)`) and extra { name: Buffer } entries */
export async function* tarStream(files, where, extra = {}) {
  for (const [rel, [size, mtime]] of Object.entries(files)) {
    yield* entryHead(rel, size, mtime);
    let n = 0;
    try {
      for await (const chunk of createReadStream(where(rel))) {  // a file that grew meanwhile is cut at its listed size
        const part = chunk.subarray(0, Math.max(0, size - n)); n += part.length;
        if (part.length) yield part;
        if (n >= size) break;
      }
    } catch { /* vanished since the scan: zeros, the next run fixes it */ }
    if (n < size) yield Buffer.alloc(size - n);
    yield pad(size);
  }
  const now = Math.floor(Date.now() / 1000);
  for (const [name, buf] of Object.entries(extra)) { yield* entryHead(name, buf.length, now); yield buf; yield pad(buf.length); }
  yield Buffer.alloc(1024);
}

/** Extract a tar stream into `target`; no path may leave it. Returns the number of files */
export async function untar(stream, target) {
  const root = resolve(target);
  let buf = Buffer.alloc(0), cur = null, longName = null, files = 0;
  for await (const chunk of stream) {
    buf = buf.length ? Buffer.concat([buf, chunk]) : chunk;
    for (;;) {
      if (cur) {
        const take = Math.min(cur.left, buf.length), useful = Math.min(take, Math.max(0, cur.left - cur.pad));
        if (useful) cur.write(buf.subarray(0, useful));
        cur.left -= take; buf = buf.subarray(take);
        if (cur.left) break;
        cur.end(); cur = null;
        continue;
      }
      if (buf.length < 512) break;
      const h = buf.subarray(0, 512); buf = buf.subarray(512);
      if (h.every((b) => b === 0)) continue;
      const str = (o, l) => h.subarray(o, o + l).toString('utf8').replace(/\0[\s\S]*$/, '');
      const size = parseInt(str(124, 12).trim() || '0', 8), type = str(156, 1) || '0', mtime = parseInt(str(136, 12).trim() || '0', 8);
      const skip = (size + pad(size).length);
      if (type === 'x' || type === 'L') {
        const parts = [];
        cur = { left: skip, pad: skip - size, write: (d) => parts.push(Buffer.from(d)), end: () => {
          const t = Buffer.concat(parts).toString('utf8');
          longName = type === 'L' ? t.replace(/\0+$/, '') : (t.match(/\d+ path=([^\n]*)\n/) || [])[1] ?? null;
        } };
        continue;
      }
      const name = (longName ?? `${str(345, 155) ? `${str(345, 155)}/` : ''}${str(0, 100)}`).replace(/^(\.\/)+/, '').replace(/\/$/, '');
      longName = null;
      const dest = name ? resolve(root, name) : root;
      if (dest !== root && !dest.startsWith(root + sep)) throw new Error(`Chemin refusé dans la sauvegarde : ${name}`);
      if (type === '5') { mkdirSync(dest, { recursive: true }); continue; }
      if (type !== '0' && type !== '7') { cur = { left: skip, pad: skip - size, write() {}, end() {} }; continue; }  // links, globals: skipped
      mkdirSync(dirname(dest), { recursive: true });
      const fd = openSync(dest, 'w');
      cur = { left: skip, pad: skip - size, write: (d) => writeSync(fd, d), end: () => { closeSync(fd); utimesSync(dest, mtime, mtime); files += 1; } };
    }
  }
  if (cur) throw new Error('Sauvegarde coupée en route.');
  return files;
}

// ---------------------------------------------------------------- ssh
const q = (s) => `'${String(s).replace(/'/g, `'\\''`)}'`;
const sshArgs = (c, cmd) => [...(c.key ? ['-i', c.key, '-o', 'IdentitiesOnly=yes'] : []), '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', c.host, cmd];
const sshSpawn = (c, cmd) => spawn('ssh', sshArgs(c, cmd), { windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
const done = (child) => new Promise((ok, ko) => {
  let out = '', err = '';
  child.stdout.on('data', (d) => { out += d; });
  child.stderr.on('data', (d) => { err += d; });
  child.on('error', (e) => ko(new Error(`ssh introuvable : ${e.message}`)));
  child.on('close', (code) => (code ? ko(new Error(`serveur : ${err.trim().split('\n').pop() || `code ${code}`}`)) : ok(out)));
});
const sshText = (c, cmd) => { const child = sshSpawn(c, cmd); child.stdin.end(); return done(child); };

/** The page's test: signs in and looks at the folder, writes nothing */
export async function probe({ server, user, key, dir }) {
  const c = { host: user ? `${user}@${server}` : server, key };
  const out = await sshText(c, `if test -d ${q(dir)}; then echo oui; else echo non; fi`);
  return out.trim() === 'oui' ? 'Connexion réussie, le dossier existe.' : 'Connexion réussie ; le dossier sera créé à la première sauvegarde.';
}

/** The snapshots on the server, oldest first, each with the bytes it added (hard links counted once) */
export async function list() {
  const c = config(), DIR = c.dir;
  const out = await sshText(c, `mkdir -p ${q(DIR)} && cd ${q(DIR)} && for d in $(ls -1 | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}$' | sort); do echo "$d"; done | xargs -r du -sb`);
  return out.trim().split('\n').filter(Boolean).map((l) => { const [bytes, name] = l.split('\t'); return { name: name.trim(), bytes: Number(bytes) }; });
}

const saveState = (s) => { mkdirSync(dirname(STATE), { recursive: true }); writeFileSync(STATE, JSON.stringify(s, null, 1)); };
export const state = () => { try { return JSON.parse(readFileSync(STATE, 'utf8')); } catch { return null; } };

/** One run: send what changed as a new snapshot, then prune the old ones */
export async function backup(log = console.log) {
  const c = config(), DIR = c.dir;
  const before = state() || {};
  try {
    const head = await sshText(c, `mkdir -p ${q(DIR)} && cd ${q(DIR)} && df -Pk . | tail -1 && ls -1`);
    const [dfLine, ...names] = head.trim().split('\n');
    const free = Number(dfLine.trim().split(/\s+/)[3]) * 1024;
    const prev = names.filter((n) => SNAP.test(n)).sort().at(-1) || null;
    let base = {};
    if (prev) { try { base = JSON.parse(await sshText(c, `cat ${q(`${DIR}/${prev}/.manifest.json`)}`)); } catch { base = {}; } }
    const cur = scan();
    const { changed, removed } = diff(base, cur);
    const send = Object.fromEntries(changed.map((p) => [p, cur[p]]));
    const sendBytes = changed.reduce((a, p) => a + cur[p][0], 0);
    if (free - sendBytes < MIN_FREE) throw new Error(`plus assez de place sur le serveur (${Math.round(free / 1e6)} Mo libres, ${Math.round(sendBytes / 1e6)} Mo à envoyer)`);
    const name = snapName();
    log(`${changed.length} fichiers à envoyer (${Math.round(sendBytes / 1e6)} Mo), ${removed.length} supprimés, depuis ${prev || 'rien'}`);
    const where = (rel) => { const [top, abs] = sources().find(([n]) => rel === n || rel.startsWith(`${n}/`)); return abs + rel.slice(top.length).split('/').join(sep); };
    const extra = { '.manifest.json': Buffer.from(JSON.stringify(cur)), '.supprimes': Buffer.from(removed.filter((p) => !p.split('/').includes('..')).map((p) => `${p}\0`).join('')) };
    const part = `${name}.part`;
    const child = sshSpawn(c, `set -e; cd ${q(DIR)}; find . -maxdepth 1 -type d -name '*.part' -exec rm -rf {} +; mkdir ${q(part)}; `
      + `${prev ? `cp -al ${q(`${prev}/.`)} ${q(`${part}/`)}; ` : ''}cd ${q(part)}; tar -x -U -f -; `
      + `xargs -0 -r rm -f -- < .supprimes; rm -f .supprimes; find . -mindepth 1 -type d -empty -delete; cd ..; mv ${q(part)} ${q(name)}`);
    const finished = done(child);
    await Promise.all([pipeline(tarStream(send, where, extra), child.stdin), finished]);
    const old = prune([...names, name]);
    if (old.length) { await sshText(c, `cd ${q(DIR)} && rm -rf -- ${old.map(q).join(' ')}`); log(`supprimées (plus de ${KEEP_DAYS} jours) : ${old.join(', ')}`); }
    const total = Object.values(cur).reduce((a, [s]) => a + s, 0);
    const s = { at: Date.now(), ok: true, snapshot: name, files: Object.keys(cur).length, bytes: total, sent: changed.length, sentBytes: sendBytes };
    saveState({ ...s, lastOk: s });
    log(`sauvegarde ${name} : ${s.files} fichiers, ${Math.round(total / 1e6)} Mo`);
    return s;
  } catch (err) {
    saveState({ ...before, at: Date.now(), ok: false, error: err.message, lastOk: before.lastOk || null });
    throw err;
  }
}

/** Restore a snapshot into a new (empty) folder; into the live projects only with `replace` */
export async function restore(snapshot, target, { replace = false } = {}) {
  if (!SNAP.test(snapshot || '')) throw new Error('Sauvegarde inconnue.');
  const dest = resolve(target || join(dirname(PROJECTS), `restauration-${snapshot}`));
  const live = dest === PROJECTS;
  if (live && !replace) throw new Error('Remplacer les projets en cours demande une confirmation.');
  if (!live && existsSync(dest) && readdirSync(dest).length) throw new Error(`Le dossier ${dest} n'est pas vide : choisis-en un autre.`);
  const c = config(), DIR = c.dir;
  mkdirSync(dest, { recursive: true });
  const from = live ? `${DIR}/${snapshot}/projets` : `${DIR}/${snapshot}`;
  const child = sshSpawn(c, `cd ${q(from)} && tar --format=pax --exclude=./.manifest.json -cf - .`);
  child.stdin.end();
  const [files] = await Promise.all([untar(child.stdout, dest), done(child)]);
  return { target: dest, files };
}

// ---------------------------------------------------------------- Windows task: every night at 03:30, when the PC is on
export function install() {
  if (process.platform !== 'win32') throw new Error('Tâche planifiée : Windows seulement (ailleurs, une ligne cron suffit).');
  // the folders as they are now, so the task backs up the same ones as the studio
  const tr = `"${process.execPath}" "${fileURLToPath(import.meta.url)}" --projets "${PROJECTS}" --moteur "${TS}"`;
  if (tr.length > 261) throw new Error(`Chemins trop longs pour une tâche planifiée (${tr.length} caractères, 261 au plus).`);
  const r = spawnSync('schtasks', ['/Create', '/F', '/SC', 'DAILY', '/ST', '03:30', '/TN', 'Studio TikTok - Sauvegarde', '/TR', tr], { encoding: 'utf8' });
  if (r.status !== 0) throw new Error(`schtasks : ${(r.stderr || r.stdout).trim()}`);
  return { task: 'Studio TikTok - Sauvegarde', tr };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [what, ...rest] = process.argv.slice(2).filter((a, i, all) => !['--projets', '--moteur'].includes(a) && !['--projets', '--moteur'].includes(all[i - 1]));
  const journal = join(DATA, 'sauvegarde', 'journal.txt');
  const log = (m) => { console.log(m); try { mkdirSync(dirname(journal), { recursive: true }); appendFileSync(journal, `${new Date().toISOString()} ${m}\n`); } catch { /* the console is enough */ } };
  const run = what === 'list' ? list().then((l) => l.forEach((s) => console.log(`${s.name}  ${(s.bytes / 1e6).toFixed(1)} Mo ajoutés`)))
    : what === 'restore' ? restore(rest[0], rest.find((a, i) => i > 0 && !a.startsWith('--')), { replace: rest.includes('--remplacer') }).then((r) => log(`restauré : ${r.files} fichiers dans ${r.target}`))
      : what === 'install' ? Promise.resolve(install()).then((r) => console.log(`tâche « ${r.task} » : chaque nuit à 03:30\n${r.tr}`))
        : backup(log).then(() => {});
  run.catch((err) => { log(`échec : ${err.message}`); process.exit(1); });
}
