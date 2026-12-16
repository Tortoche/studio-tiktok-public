// Studio TikTok home: a local page (127.0.0.1 only) over the pipeline, the library and the cast.
//   node studio/app/server.mjs            http://127.0.0.1:4850
// No dependency. Jobs (videos, characters) are child processes; their state is kept in memory.
import { execFile, spawn, spawnSync } from 'node:child_process';
import { createReadStream, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, unlinkSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, extname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as postiz from './publish.mjs';
import * as social from './social.mjs';
import { retouches } from './retention.mjs';
import * as voices from './voices.mjs';
import * as accounts from './accounts.mjs';
import { SETTINGS, DATA, PROJECTS, TS } from './paths.mjs';
import * as backup from './backup.mjs';
import * as usage from './usage.mjs';
import * as queue from './queue.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '..', '..');
const PORT = Number(process.env.STUDIO_PORT || 4850);
const WIN = process.platform === 'win32';
const PY = join(TS, '.venv', WIN ? 'Scripts' : 'bin', WIN ? 'python.exe' : 'python');
const CLIPS = join(TS, 'bounce', 'clips');
const OPENFILM = join(REPO, 'openfilm', 'packages', 'openfilm');
const MODES = { court: '61 à 90 s', moyen: '91 s à 3 min', long: '3 à 8 min' };
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json',
  '.jpg': 'image/jpeg', '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon', '.mp4': 'video/mp4', '.wav': 'audio/wav', '.mp3': 'audio/mpeg',
  '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif', '.m4a': 'audio/mp4', '.ogg': 'audio/ogg', '.webm': 'video/webm', '.mov': 'video/quicktime' };

const slug = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 40);
const readJson = (p, d = null) => { try { return JSON.parse(readFileSync(p, 'utf8')); } catch { return d; } };
const readText = (p) => (existsSync(p) ? readFileSync(p, 'utf8') : '');
const dirs = (p) => (existsSync(p) ? readdirSync(p, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name) : []);
/** `child` resolved inside `root`, or null (no path leaves its root) */
const inside = (root, child) => { const p = resolve(root, child); return p === root || p.startsWith(root + sep) ? p : null; };

// ---------------------------------------------------------------- library
const stamp = (folder) => Math.max(...['miniature.jpg', 'export.mp4'].map((f) => (existsSync(join(folder, f)) ? statSync(join(folder, f)).mtimeMs : 0)));
function video(folder, series = null) {
  const s = readJson(join(folder, 'scenes.json'), {});
  const st = readJson(join(folder, 'stats.json'), {});
  const rel = relative(PROJECTS, folder).split(sep).join('/');
  return { id: rel, name: s.name || folder.split(sep).pop(), series, duration: s.duration || 0, scenes: (s.scenes || []).length,
    hook: (s.script || '').split(/(?<=[.!?])\s/)[0], render_s: st.render_s, mode: st.mode, changed: statSync(folder).mtimeMs,
    poster: `/api/poster?p=${encodeURIComponent(rel)}&v=${Math.round(stamp(folder))}`, scenesList: s.scenes || [],
    thumb: readJson(join(folder, 'miniature.json')), refs: s.refs || [], notes: s.notes || [], qc: readJson(join(folder, 'qc.json')), qcBlock: postiz.qcBlock(folder), score: readJson(join(folder, 'score.json')), scoreLog: readText(join(folder, 'score_log.md')),
    published: readJson(join(folder, 'publications.json'), []), video: `/files/${rel}/export.mp4`, versions: versions(folder, rel) };
}

/** The other versions beside export.mp4 (studio.py traduire / format): languages first, then formats */
const VERSIONS = { en: 'Anglais', es: 'Espagnol', '16x9': 'YouTube 16:9', '1x1': 'Carré 1:1' };
function versions(folder, rel) {
  return Object.entries(VERSIONS).filter(([k]) => existsSync(join(folder, `export.${k}.mp4`))).map(([id, label]) => ({
    id, label, kind: id.includes('x') ? 'format' : 'langue', video: `/files/${rel}/export.${id}.mp4`,
    captions: existsSync(join(folder, `captions.${id}.vtt`)) ? `/files/${rel}/captions.${id}.vtt` : null }));
}

function library() {
  const videos = dirs(PROJECTS).filter((n) => existsSync(join(PROJECTS, n, 'film.html'))).map((n) => video(join(PROJECTS, n)));
  const series = dirs(join(PROJECTS, 'series')).map((s) => {
    const dir = join(PROJECTS, 'series', s);
    const ctx = readText(join(dir, 'contexte.md'));
    const episodes = dirs(dir).filter((n) => existsSync(join(dir, n, 'film.html'))).map((n) => video(join(dir, n), s));
    return { id: s, title: (ctx.match(/^# (.+)$/m) || [, s])[1], rule: (ctx.match(/^Règle du monde : (.+)$/m) || [, ''])[1],
      context: ctx, episodes: episodes.sort((a, b) => a.changed - b.changed) };
  });
  return { videos: videos.sort((a, b) => b.changed - a.changed), series };
}

const CONTEXT = (title, rule, people) => `# ${title}
Règle du monde : ${rule}
Personnages : ${people}
Lieux récurrents :

## Épisodes

## Où on en est
Rien encore : le premier épisode pose la règle et les personnages.

## Ce que disent les commentaires
`;

function newSeries({ title, rule, cast }) {
  if (!title?.trim() || !rule?.trim()) throw new Error('Il faut un titre et la règle du monde.');
  const id = slug(title);
  const dir = join(PROJECTS, 'series', id);
  if (existsSync(dir)) throw new Error('Une série porte déjà ce nom.');
  mkdirSync(dir, { recursive: true });
  writeFileSync(join(dir, 'contexte.md'), CONTEXT(title.trim(), rule.trim(), (cast || []).join(', ')));
  return { id };
}

function saveContext(id, text) {
  const dir = inside(join(PROJECTS, 'series'), id);
  if (!dir || !existsSync(dir)) throw new Error('Série inconnue.');
  writeFileSync(join(dir, 'contexte.md'), text);
}

function poster(rel) {
  const dir = inside(PROJECTS, rel);
  if (!dir) return null;
  if (existsSync(join(dir, 'miniature.jpg'))) return join(dir, 'miniature.jpg');  // the Blender thumbnail, once made
  const jpg = join(dir, 'poster.jpg');
  if (!existsSync(jpg) && existsSync(join(dir, 'export.mp4'))) {
    spawnSync('ffmpeg', ['-v', 'error', '-y', '-ss', '1.2', '-i', join(dir, 'export.mp4'), '-frames:v', '1', '-vf', 'scale=360:-2', jpg]);
  }
  return existsSync(jpg) ? jpg : null;
}

// ---------------------------------------------------------------- cast
function cast() {
  const names = dirs(join(TS, 'assets', 'avatars_classic')).filter((n) => existsSync(join(TS, 'assets', 'avatars_classic', n, 'avatar.json'))).sort();
  const lineup = existsSync(join(TS, 'cast_lineup.png')) ? '/ts/cast_lineup.png' : '/ts/assets/cast_lineup.jpg';
  return { lineup, people: names.map((n, i) => ({ name: n, role: readJson(join(TS, 'avatars_classic', `${n}.json`), {}).role || '', index: i })) };
}

// ---------------------------------------------------------------- jobs
const jobs = new Map();
const STEPS = {
  composant: [['installation', 'Installation']],
  video: [['script', 'Script'], ['voix', 'Voix'], ['scene', 'Mise en scène'], ['rythme', 'Rythme'], ['score', 'Score et auto-correction'], ['rendu', 'Rendu Blender 1080×1920'], ['montage', 'Projet de montage']],
  character: [['design', 'Conception'], ['build', 'Fabrication du personnage'], ['picture', 'Aperçu']],
  retouche: [['retouche', 'Retouche de la scène'], ['rendu', 'Rendu de cette scène seulement'], ['montage', 'Projet de montage']],
  miniature: [['pose', 'Personnage posé (Blender)'], ['compo', 'Titre et composition']],
  refs: [['refs', 'Recherche des références'], ['montage', 'Projet de montage']],
  score: [['score', 'Score et auto-correction'], ['rendu', 'Rendu de la meilleure version'], ['montage', 'Projet de montage']],
  style: [['sources', 'Récupération des vidéos'], ['analyse', 'Analyse'], ['fiche', 'Fiche du style']],
  traduire: [['traduction', 'Traduction du script'], ['voix', 'Voix (mêmes voix)'], ['images', 'Images recalées (sans nouveau rendu)'], ['export', 'Export']],
  format: [['cadrage', 'Cadrage qui suit les personnages'], ['export', 'Export']],
  qc: [['controle', 'Contrôle qualité de la vidéo']],
  sauvegarde: [['envoi', 'Envoi vers le serveur']],
  restauration: [['retour', 'Récupération depuis le serveur']],
};
const REPORTS = ['retouche', 'miniature', 'refs', 'score', 'style', 'traduire', 'format', 'qc'];  // jobs that print "1/3 …" and end on a project
const USAGE = join(DATA, 'usage.jsonl');
// Connexions › Composants: the installer's own script and fixed list, nothing else can be installed
const SETUP = join(REPO, 'studio', 'setup', 'install.ps1');
const COMPOSANTS = JSON.parse(readFileSync(join(REPO, 'studio', 'setup', 'composants.json'), 'utf8'));
const PS = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', SETUP];
const composants = (maj) => new Promise((done, fail) => {
  if (!WIN) return done([]);
  execFile(PS[0], [...PS.slice(1), '-Etat', ...(maj ? ['-Maj'] : [])], { windowsHide: true, timeout: 180000 },
    (e, out) => { try { done(JSON.parse(out)); } catch { fail(e || new Error('état des composants illisible')); } });
});
function installComposant(b) {
  const c = COMPOSANTS.find((x) => x.id === b.id);
  if (!c) throw new Error('composant inconnu');
  if ([...jobs.values()].some((j) => j.kind === 'composant' && j.state === 'running')) throw new Error('une installation est déjà en cours');
  return startJob('composant', [...PS, '-Oui', '-Composants', c.id, ...(b.maj === true ? ['-Forcer'] : [])], { name: c.nom });
}
const SIDE = new Set(['character', 'style', 'sauvegarde', 'restauration', 'composant']);  // jobs that do not hold the GPU: the queue goes on

function startJob(kind, args, meta) {
  const id = Math.random().toString(36).slice(2, 10);
  const job = { id, kind, ...meta, state: 'running', step: 0, log: [], started: Date.now(), error: null, render: { done: 0 } };
  jobs.set(id, job);
  const child = spawn(args[0], args.slice(1), { cwd: kind === 'character' ? TS : REPO, env: { ...process.env, PYTHONIOENCODING: 'utf-8',
    PATH: join(TS, '.venv', WIN ? 'Scripts' : 'bin') + (WIN ? ';' : ':') + process.env.PATH }, windowsHide: true });
  const onLine = (line) => {
    job.log.push(line); if (job.log.length > 200) job.log.shift();
    const n = REPORTS.includes(kind) && line.match(/^(\d)\/\d /);
    if (n) job.step = Math.max(job.step, Number(n[1]) - 1);
    const mark = kind !== 'video' ? kind === 'character' ? [[/^STEP build/, 1], [/^STEP picture/, 2]] : []
      : [[/^2\/4/, 1], [/^3\/4/, 2], [/^rythme/, 3], [/^score/, 4], [/^4\/4/, 5], [/^scène \d/, 6], [/^projet ->/, 6]]
    for (const [re, step] of mark) if (re.test(line)) job.step = Math.max(job.step, step);
    if (/^segment \d+ .* ok/.test(line)) job.render.done += 1;
    const m = line.match(/^projet -> (.+)$/);
    if (m) job.project = relative(PROJECTS, m[1].trim()).split(sep).join('/');
  };
  let buf = '';
  const feed = (d) => { buf += d; const lines = buf.split(/\r?\n/); buf = lines.pop(); lines.forEach((l) => l.trim() && onLine(l.trim())); };
  child.stdout.on('data', feed);
  child.stderr.on('data', feed);
  child.on('error', (err) => { job.state = 'failed'; job.error = `impossible de lancer ${args[0]} : ${err.message} (pnpm doctor)`; });
  child.on('close', (code) => {
    usage.record(USAGE, { kind, name: job.name || null, seconds: Math.round((Date.now() - job.started) / 1000), ok: code === 0, limit: usage.parseLimit(job.log.join('\n')) });
    job.state = code === 0 ? 'done' : 'failed';
    if (code === 0) job.step = STEPS[kind].length;
    else job.error = job.error || job.log.slice(-6).join('\n');
  });
  return job;
}

function startVideo(b) {
  if (!b.story?.trim()) throw new Error("Écris l'histoire d'abord.");
  const mode = MODES[b.mode] ? b.mode : 'court';
  const name = slug(b.title || b.story.split(/[.!?]/)[0]) || 'video';
  const unique = existsSync(join(CLIPS, name)) ? `${name}_${Date.now().toString(36).slice(-4)}` : name;
  const args = [PY, join(REPO, 'studio', 'pipeline', 'studio.py'), 'make', unique, '--story', b.story.trim(), '--mode', mode];
  if (b.cast?.length) args.push('--cast', b.cast.join(', '));
  if (b.series) args.push('--series', b.series);
  if (String(b.hook || '').trim()) args.push('--hook', String(b.hook).trim().slice(0, 300));
  if (b.style === 'cartoon' || b.style === 'ref2') args.push('--style', b.style);
  else if (String(b.style || '').startsWith('perso:')) {
    const id = slug(String(b.style).slice(6));
    if (!existsSync(join(STYLES, id, 'style.json'))) throw new Error('Style introuvable : copie-le à nouveau.');
    args.push('--style', `perso:${id}`);
  }
  if (b.search === false) args.push('--no-search');
  if (b.inspiration) {
    if (!existsSync(join(INSP, slug(String(b.inspiration))))) throw new Error('Inspiration introuvable : dépose-la à nouveau.');
    args.push('--inspiration', slug(String(b.inspiration)));
  }
  if (queue.QUALITES.includes(b.qualite)) args.push('--qualite', b.qualite);
  return startJob('video', args, { name: unique, mode, series: b.series || null, story: b.story.trim() });
}

// ---------------------------------------------------------------- References: files the person adds (songs, meme sounds, pictures)
const REFS = join(PROJECTS, 'references');
const REFS_INDEX = join(REFS, 'index.json');
const REF_EXT = /^\.(mp3|wav|m4a|ogg|flac|aac|png|jpe?g|webp|gif)$/i;
const refsList = () => readJson(REFS_INDEX, []);
/** A request's raw bytes (a dropped file), up to `max` bytes */
const rawBody = (req, max = 60e6) => new Promise((ok, ko) => {
  const chunks = []; let n = 0;
  req.on('data', (d) => { n += d.length; if (n > max) { ko(new Error(`Fichier trop gros (${max / 1e6} Mo max).`)); req.destroy(); } else chunks.push(d); });
  req.on('end', () => (n ? ok(Buffer.concat(chunks)) : ko(new Error('Fichier vide.'))));
  req.on('error', ko);
});
async function refAdd(req, url) {
  const name = String(url.searchParams.get('name') || '').trim().slice(0, 80);
  const ext = extname(String(url.searchParams.get('file') || '')).toLowerCase();
  if (!name) throw new Error('Donne un nom (ex. « Ziak – Akimbo » ou « vine boom »).');
  if (!REF_EXT.test(ext)) throw new Error('Fichier audio (mp3, wav, m4a…) ou image (png, jpg, webp) seulement.');
  const tags = String(url.searchParams.get('tags') || '').split(',').map((t) => t.trim()).filter(Boolean).slice(0, 12);
  mkdirSync(REFS, { recursive: true });
  const id = `${slug(name).slice(0, 40) || 'ref'}_${Date.now().toString(36)}`;
  writeFileSync(join(REFS, id + ext), await rawBody(req));
  const item = { id, file: id + ext, kind: /png|jpe?g|webp|gif/.test(ext) ? 'image' : 'audio', name, tags, added: Date.now(), source: 'ton fichier' };
  writeFileSync(REFS_INDEX, JSON.stringify([...refsList(), item], null, 1));
  return item;
}
function refRemove(id) {
  const list = refsList(), item = list.find((x) => x.id === id);
  if (!item) throw new Error('Référence introuvable.');
  const f = inside(REFS, item.file); if (f && existsSync(f)) unlinkSync(f);
  writeFileSync(REFS_INDEX, JSON.stringify(list.filter((x) => x.id !== id), null, 1));
  return refsList();
}

function startRefs(b) {
  const { name } = projectName(b.project);
  return startJob('refs', [PY, join(REPO, 'studio', 'pipeline', 'studio.py'), 'refs', name], { name, project: b.project });
}

// ---------------------------------------------------------------- Inspiration: a video, sound or picture liked, measured (never in a video)
const INSP = join(PROJECTS, 'inspiration');
const INSP_EXT = /^\.(mp4|mov|webm|mkv|m4v|mp3|wav|m4a|ogg|png|jpe?g|webp)$/i;
const ytdlp = () => existsSync(join(TS, '.venv', WIN ? 'Scripts' : 'bin', WIN ? 'yt-dlp.exe' : 'yt-dlp'))
  || spawnSync(WIN ? 'where' : 'which', ['yt-dlp'], { encoding: 'utf8' }).status === 0;
const inspView = (id) => {
  const dir = join(INSP, id);
  const fiche = readJson(join(dir, 'fiche.json'));
  return { id, url: readJson(join(dir, 'link.json'), {}).url || null, fiche, text: fiche?.text || null, error: fiche?.error || null, ytdlp: ytdlp(),
    running: Boolean(inspRuns.get(id)) };
};
const inspRuns = new Map();
/** measure an inspiration folder (python + ffmpeg; downloads a link with yt-dlp only if installed) */
const inspAnalyse = (id) => new Promise((ok) => {
  inspRuns.set(id, true);
  const c = spawn(PY, [join(REPO, 'studio', 'pipeline', 'inspiration.py'), join(INSP, id)], { cwd: REPO, windowsHide: true,
    env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
  let err = '';
  c.stderr.on('data', (d) => { err += d; });
  c.on('close', (code) => { inspRuns.delete(id); if (code) console.error('inspiration', id, err.slice(-600)); ok(inspView(id)); });
});
const inspNew = () => { const id = `insp_${Date.now().toString(36)}`; mkdirSync(join(INSP, id), { recursive: true }); return id; };
async function inspUpload(req, url) {
  const ext = extname(String(url.searchParams.get('file') || '')).toLowerCase();
  if (!INSP_EXT.test(ext)) throw new Error('Fichier vidéo (mp4, mov, webm), audio (mp3, wav, m4a) ou image (png, jpg, webp) seulement.');
  const data = await rawBody(req, 500e6);
  const id = inspNew();
  writeFileSync(join(INSP, id, 'source' + ext), data);
  return inspAnalyse(id);
}
function inspLink(link) {
  let u;
  try { u = new URL(String(link || '').trim()); } catch { throw new Error('Colle un lien complet (https://…).'); }
  if (!/^https?:$/.test(u.protocol)) throw new Error('Colle un lien complet (https://…).');
  const id = inspNew();
  writeFileSync(join(INSP, id, 'link.json'), JSON.stringify({ url: u.href, added: Date.now() }));
  if (ytdlp()) inspAnalyse(id);  // in the background: the page asks again until the sheet is there
  return inspView(id);
}

// ---------------------------------------------------------------- Copied styles: 1-5 videos of one creator -> numbers (copier_style.py)
const STYLES = join(PROJECTS, 'styles');
const styleView = (id) => {
  const st = readJson(join(STYLES, id, 'style.json'));
  return st && { id, nom: st.nom || id, cree: st.cree, sources: st.sources, fiche: readText(join(STYLES, id, 'fiche.md')) };
};
const stylesList = () => dirs(STYLES).map(styleView).filter(Boolean).sort((a, b) => String(b.cree).localeCompare(String(a.cree)));
const STYLE_EXT = /^\.(mp4|mov|webm|mkv|m4v)$/i;
/** a dropped video, kept in styles/<id>/_sources until the analysis (which deletes it) */
async function styleUpload(req, url) {
  const id = slug(String(url.searchParams.get('nom') || ''));
  const ext = extname(String(url.searchParams.get('file') || '')).toLowerCase();
  if (!id) throw new Error('Donne un nom au style.');
  if (!STYLE_EXT.test(ext)) throw new Error('Vidéo seulement (mp4, mov, webm, mkv).');
  const dir = join(STYLES, id, '_sources');
  mkdirSync(dir, { recursive: true });
  const n = readdirSync(dir).length;
  if (n >= 5) throw new Error('5 vidéos au plus.');
  writeFileSync(join(dir, `depot_${n}${ext}`), await rawBody(req, 500e6));
  return { ok: true, files: n + 1 };
}
function startStyle(b) {
  const nom = String(b.nom || '').trim().slice(0, 60), id = slug(nom);
  if (!id) throw new Error('Donne un nom au style.');
  const links = (Array.isArray(b.links) ? b.links : []).map((l) => String(l).trim()).filter(Boolean);
  for (const l of links) { let u; try { u = new URL(l); } catch { u = null; } if (!u || !/^https?:$/.test(u.protocol)) throw new Error(`Lien incomplet : ${l}`); }
  const dir = join(STYLES, id, '_sources');
  const files = existsSync(dir) ? readdirSync(dir).map((f) => join(dir, f)) : [];
  const all = [...files, ...links];
  if (all.length < 1 || all.length > 5) { rmSync(dir, { recursive: true, force: true }); throw new Error('Donne de 1 à 5 vidéos du même créateur.'); }
  return startJob('style', [PY, join(REPO, 'studio', 'pipeline', 'copier_style.py'), nom, ...all], { name: nom, style: id });
}
function styleRename(b) {
  const id = slug(String(b.id || '')), nom = String(b.nom || '').trim().slice(0, 60), p = join(STYLES, id, 'style.json');
  const st = readJson(p);
  if (!st) throw new Error('Style introuvable.');
  if (!nom) throw new Error('Donne un nom.');
  writeFileSync(p, JSON.stringify({ ...st, nom }, null, 1));
  const f = join(STYLES, id, 'fiche.md');  // the id (perso:<id>) stays: videos made with it still find it
  if (existsSync(f)) writeFileSync(f, readText(f).split(`« ${st.nom} »`).join(`« ${nom} »`));
  return stylesList();
}
function styleRemove(id) {
  id = slug(String(id || ''));
  if (!id || !existsSync(join(STYLES, id))) throw new Error('Style introuvable.');
  rmSync(join(STYLES, id), { recursive: true, force: true });
  return stylesList();
}

// ---------------------------------------------------------------- waiting list: one video after the other
const QUEUE = join(PROJECTS, 'file-attente.json');
mkdirSync(PROJECTS, { recursive: true });
queue.recover(QUEUE);
function queueTick() {
  for (const item of queue.list(QUEUE).filter((x) => x.state === 'running' && x.job)) {
    const job = jobs.get(item.job);
    if (!job) queue.finish(QUEUE, item.id, { state: 'failed', error: 'tâche perdue' });
    else if (job.state !== 'running') queue.finish(QUEUE, item.id, { state: job.state, error: job.error, project: job.project || null, name: job.name });
  }
  const busy = [...jobs.values()].some((j) => j.state === 'running' && !SIDE.has(j.kind));
  if (busy || !queue.list(QUEUE).some((x) => x.state === 'waiting') || queuePaused()) return;
  const item = queue.next(QUEUE, busy, new Date(), reglages().nuitDebut);
  if (!item) return;
  try { queue.finish(QUEUE, item.id, { state: 'running', job: startVideo(item).id, ended: undefined }); }
  catch (err) { queue.finish(QUEUE, item.id, { state: 'failed', error: err.message }); }
}
setInterval(queueTick, 5000).unref();
// a night of videos must not all fail at once: wait while the engine or Claude is missing (checked at most once a minute)
let pausedAt = 0, paused = null;
function queuePaused() {
  if (Date.now() - pausedAt > 60000) { pausedAt = Date.now(); paused = !existsSync(PY) ? 'le moteur 3D est absent (lance pnpm doctor)' : !claudeReady() ? 'Claude n\'est pas connecté (page Connexions)' : null; }
  return paused;
}
// settings kept with the projects (so they are backed up): the hour big jobs may start, 01:00 by default
const REGLAGES = join(PROJECTS, 'reglages.json');
const reglages = () => ({ nuitDebut: 1, ...readJson(REGLAGES, {}) });
function setReglages(b) {
  const h = Number(b.nuitDebut);
  if (!Number.isInteger(h) || h < 0 || h > 23) throw new Error('Heure de début : un nombre entre 0 et 23.');
  writeFileSync(REGLAGES, JSON.stringify({ ...reglages(), nuitDebut: h }, null, 1));
  return reglages();
}
const queueView = () => ({ nuitDebut: reglages().nuitDebut, paused: queue.list(QUEUE).some((x) => x.state === 'waiting') ? queuePaused() : null,
  items: queue.list(QUEUE).map((x) => ({ ...x, progress: x.state === 'running' && jobs.get(x.job) ? jobView(jobs.get(x.job)) : null })) });
// ---------------------------------------------------------------- hook A/B: three opening lines, scored before rendering
const HOOKS = join(REPO, 'studio', 'pipeline', 'hooks.py');
function hooks(b) {
  const story = String(b.story || '').trim();
  if (!story) throw new Error("Écris l'histoire d'abord.");
  const args = b.only ? [HOOKS, '--score', story.split(/(?<=[.!?])\s/)[0]] : [HOOKS, story.slice(0, 4000)];
  return new Promise((ok, ko) => {
    const child = spawn(existsSync(PY) ? PY : 'python', args, { env: { ...process.env, PYTHONIOENCODING: 'utf-8' }, windowsHide: true });
    let out = '', err = '';
    child.stdout.on('data', (d) => { out += d; });
    child.stderr.on('data', (d) => { err += d; });
    child.on('error', ko);
    child.on('close', (code) => {
      if (code) return ko(new Error(err.trim().split('\n').pop() || 'échec'));
      try { ok(JSON.parse(out)); } catch { ko(new Error('réponse illisible')); }
    });
  });
}

const projectName = (rel) => {
  const dir = inside(PROJECTS, rel || '');
  if (!dir || !existsSync(join(dir, 'film.html'))) throw new Error('Projet introuvable.');
  return { dir, name: dir.split(sep).pop() };
};

function startRetouch(b) {
  const { name } = projectName(b.project);
  if (!b.prompt?.trim()) throw new Error('Dis ce qu\'il faut changer dans cette scène.');
  return startJob('retouche', [PY, join(REPO, 'studio', 'pipeline', 'studio.py'), 'retouche', name, String(Number(b.scene)), '--prompt', b.prompt.trim()],
    { name, project: b.project, scene: Number(b.scene) });
}

function startScore(b) {
  const { name } = projectName(b.project);
  return startJob('score', [PY, join(REPO, 'studio', 'pipeline', 'studio.py'), 'score', name, '--rendu'], { name, project: b.project });
}

function startQc(b) {
  const { name } = projectName(b.project);
  return startJob('qc', [PY, join(REPO, 'studio', 'pipeline', 'studio.py'), 'qc', name], { name, project: b.project });
}

function startThumb(b) {
  const { name } = projectName(b.project);
  const args = [PY, join(REPO, 'studio', 'pipeline', 'studio.py'), 'miniature', name];
  if (b.prompt?.trim()) args.push('--prompt', b.prompt.trim());
  if (b.titre?.trim()) args.push('--titre', b.titre.trim().toUpperCase());
  return startJob('miniature', args, { name, project: b.project });
}

/** A translated version (b.langue: en, es) or another format (b.format: 16:9, 1:1) of a finished video */
function startVersion(b) {
  const { name } = projectName(b.project);
  const args = [PY, join(REPO, 'studio', 'pipeline', 'studio.py')];
  if (['en', 'es'].includes(b.langue)) args.push('traduire', name, '--langue', b.langue);
  else if (['16:9', '1:1'].includes(b.format)) args.push('format', name, '--format', b.format);
  else throw new Error('Langue (en, es) ou format (16:9, 1:1) inconnu.');
  return startJob(args[2], args, { name, project: b.project });
}

function startCharacter(b) {
  if (!b.description?.trim()) throw new Error('Décris le personnage.');
  const prompt = `Crée un nouveau personnage Roblox avec le skill new-character, sans poser de question : ${b.description.trim()}
Utilise les pièces fournies (assets) et des vêtements générés si rien ne convient. Choisis un nom court en minuscules.
Avant chaque étape, écris sur une ligne seule : "STEP build" quand tu commences à le fabriquer.
Quand il est fait, lance python tools/cast_picture.py, puis écris sur une ligne seule : "STEP picture" et "NAME <nom>".`;
  const claude = WIN ? 'claude.cmd' : 'claude';
  return startJob('character', [claude, '-p', prompt, '--permission-mode', 'acceptEdits', '--allowedTools', 'Read', 'Write', 'Edit', 'Glob', 'Grep',
    'Bash(python new_character.py:*)', 'Bash(python tools/cast_picture.py:*)'], { description: b.description.trim() });
}

/** What the generation screen shows: each step's result as soon as it exists */
function jobView(job) {
  const steps = STEPS[job.kind].map(([id, label], i) => ({ id, label, state: i < job.step ? 'done' : i === job.step ? job.state === 'failed' ? 'failed' : job.state === 'done' ? 'done' : 'running' : 'waiting' }));
  const out = { id: job.id, kind: job.kind, name: job.name, state: job.state, steps, error: job.error, elapsed: Math.round((Date.now() - job.started) / 1000) };
  if (SIDE.has(job.kind) && job.kind !== 'character') { out.log = job.log.slice(-8); return out; }
  if (job.kind === 'character') {
    out.character = (job.log.join('\n').match(/NAME (\w+)/) || [])[1] || null;
    return out;
  }
  if (job.kind === 'style') {
    out.style = job.state === 'done' ? styleView(job.style) : null;
    if (job.state === 'failed') out.error = job.log.filter((l) => !/^\d\/\d |^vidéo|^ +/.test(l)).slice(-2).join('\n') || job.error;
    return out;
  }
  if (REPORTS.includes(job.kind)) {
    if (job.state === 'done') out.project = video(join(PROJECTS, job.project));
    out.scene = job.scene;
    return out;
  }
  const clip = join(CLIPS, job.name);
  const script = readText(join(clip, 'script.txt'));
  if (script) out.script = script;
  if (existsSync(join(clip, 'audio', 'vo.wav'))) out.voice = `/clip/${job.name}/audio/vo.wav`;
  const plan = readJson(join(clip, 'plan.json'));
  if (job.step >= 3 && plan?.beats?.length) {
    out.cast = plan.cast;
    out.scenes = plan.beats.reduce((acc, b) => {
      const last = acc[acc.length - 1];
      if (last && last.place === b.set) last.lines.push(b.text); else acc.push({ place: b.set, lines: [b.text] });
      return acc;
    }, []);
    out.render = { done: job.render.done, total: plan.beats.length };
  }
  const r = job.log.find((l) => /^\d+ plans, max/.test(l)); if (r) out.rhythm = r;
  if (job.project) out.project = video(join(PROJECTS, job.project), job.series);
  return out;
}

// ---------------------------------------------------------------- publish (Postiz)
const KEYS = join(TS, 'keys.env');  // the one keys file, beside the voice keys (README)

/** Caption, hashtags and title for a video: Claude writes them from the script; without Claude, the hook */
function proposeText(rel) {
  const { dir, name } = projectName(rel);
  const s = readJson(join(dir, 'scenes.json'), {});
  const fallback = () => {
    const hook = (s.script || '').split(/(?<=[.!?])\s/)[0] || name;
    return { text: `${hook} 😳\n\nTu ferais quoi à sa place ? Dis-le en commentaire 👇\n\n#danscetteville #roblox #histoire #fyp`,
      title: (readJson(join(dir, 'miniature.json'), {}).titre || hook).slice(0, 90), by: 'modèle' };
  };
  const prompt = `Script d'une vidéo TikTok « Dans cette ville » (style Roblox) :\n${s.script || name}\n\nRéponds UNIQUEMENT par un JSON
{"text": "...", "title": "..."} : text = légende en français (1 phrase d'accroche qui donne envie sans tout dévoiler, 1 question pour
les commentaires, puis 4 à 6 hashtags pertinents dont #danscetteville), title = titre court (60 caractères max, sans hashtag).`;
  if (!claudeReady()) return fallback();
  const r = spawnSync(WIN ? 'claude.cmd' : 'claude', ['-p', prompt], { encoding: 'utf8', shell: WIN, timeout: 120000, input: '' });
  const m = (r.stdout || '').match(/\{[\s\S]*\}/);
  try { const j = JSON.parse(m[0]); if (j.text && j.title) return { text: j.text, title: j.title.slice(0, 90), by: 'Claude' }; } catch { /* below */ }
  return fallback();
}

async function publishVideo(b) {
  if (b.confirm !== true) throw new Error('Confirme la publication d\'abord.');
  const keys = postiz.readKeys(KEYS);
  if (!postiz.configured(keys)) throw new Error('Ajoute ta clé Postiz sur la page Connexions.');
  const { dir } = projectName(b.project);
  const why = b.force !== true && postiz.qcBlock(dir);
  if (why) throw new Error(`${why} « Publier quand même » passe outre.`);
  const when = b.when ? new Date(b.when).toISOString() : null;
  const file = b.version ? `export.${b.version}.mp4` : 'export.mp4';
  if (b.version && (!VERSIONS[b.version] || !existsSync(join(dir, file)))) throw new Error('Cette version n\'existe pas encore.');
  const r = await postiz.publish(keys, { dir, file, accountIds: b.accountIds || [], text: String(b.text || ''), title: String(b.title || ''), when });
  const log = join(dir, 'publications.json');
  writeFileSync(log, JSON.stringify([...readJson(log, []), { at: new Date().toISOString(), ...r, version: b.version || null, text: b.text, title: b.title }], null, 1));
  return r;
}

/** Every published post of every video, with its numbers from Postiz (one row per platform) */
async function stats() {
  const keys = postiz.readKeys(KEYS);
  if (!postiz.configured(keys)) return { configured: false, rows: [] };
  const lib = library();
  const vids = [...lib.videos, ...lib.series.flatMap((x) => x.episodes)].filter((v) => v.published.length);
  const names = Object.fromEntries((await postiz.accounts(keys).catch(() => [])).map((a) => [a.id, a.platform]));
  const rows = await Promise.all(vids.flatMap((v) => v.published.flatMap((p) => (p.posts || []).map(async (post) => {
    const row = { video: v.id, name: v.name, poster: v.poster, platform: names[post.integration] || '?', at: p.when || p.at };
    try { row.metrics = await postiz.postStats(keys, post.postId); } catch (err) { row.error = err.message; }
    return row;
  }))));
  return { configured: true, rows: rows.sort((a, b) => b.at.localeCompare(a.at)) };
}

// ---------------------------------------------------------------- comments and retention (YouTube, Instagram)
// shortcut: SOCIAL_TEST_BASE points every platform at one fake local API, for tests only
const TB = process.env.SOCIAL_TEST_BASE;
const SOCIAL = TB ? { oauth: `${TB}/token`, youtube: `${TB}/yt`, analytics: `${TB}/an`, graph: `${TB}/ig` } : social.BASES;
const TIKTOK_NOTE = 'Les commentaires TikTok demandent un compte Business et l\'API TikTok for Business : pas branché pour l\'instant.';

async function socialFor(rel) {
  const { dir } = projectName(rel);
  const keys = postiz.readKeys(KEYS);
  const pubs = readJson(join(dir, 'publications.json'), []);
  const last = pubs.at(-1) || {};
  const s = readJson(join(dir, 'scenes.json'), {});
  const idsFile = join(dir, 'social.json');
  const ids = readJson(idsFile, {});
  const one = async (name, has, read, arg) => {
    if (!has(keys)) return { setup: true };
    try { const r = await read(keys, { ...arg, id: ids[name] }, SOCIAL); if (r.found) ids[name] = r.id; return r; }
    catch (err) { return { error: err.message }; }
  };
  const out = {
    published: pubs.length > 0, options: social.options(s.script), tiktok: { note: TIKTOK_NOTE },
    youtube: await one('youtube', social.hasYouTube, social.youtube, { title: last.title || readJson(join(dir, 'miniature.json'), {}).titre || s.name, since: last.at }),
    instagram: await one('instagram', social.hasInstagram, social.instagram, { text: last.text || '' }),
  };
  writeFileSync(idsFile, JSON.stringify(ids));
  if (out.youtube.retention?.length) {
    out.youtube.drops = retouches(out.youtube.retention, { duration: s.duration, scenes: s.scenes, script: s.script, vtt: readText(join(dir, 'captions.vtt')) });
  }
  out.scenes = s.scenes || [];
  out.duration = s.duration || 0;
  return out;
}

async function socialReply(b) {
  if (b.confirm !== true) throw new Error('Confirme la réponse d\'abord.');
  const text = String(b.text || '').trim();
  if (!text) throw new Error('Écris ta réponse.');
  const keys = postiz.readKeys(KEYS);
  if (b.platform === 'youtube' && social.hasYouTube(keys)) return social.youtubeReply(keys, String(b.commentId), text, SOCIAL);
  if (b.platform === 'instagram' && social.hasInstagram(keys)) return social.instagramReply(keys, String(b.commentId), text, SOCIAL);
  throw new Error('Plateforme non connectée.');
}

/** The audience's choices under the series' latest published episode */
async function seriesVotes(id) {
  const s = library().series.find((x) => x.id === id);
  if (!s) throw new Error('Série inconnue.');
  const ep = s.episodes.filter((e) => e.published.length).at(-1);
  if (!ep) return { episode: null };
  const r = await socialFor(ep.id);
  const comments = [...(r.youtube.comments || []), ...(r.instagram.comments || [])];
  const t = social.tally(comments, r.options);
  const why = (x) => (x.setup ? 'non connecté' : x.error || (x.found === false ? 'vidéo introuvable' : null));
  return { episode: ep.name, options: r.options, ...t, line: social.contextLine(ep.name, t),
    problems: { YouTube: why(r.youtube), Instagram: why(r.instagram) } };
}

function addVotes(id, line) {
  const dir = inside(join(PROJECTS, 'series'), id || '');
  if (!dir || !existsSync(join(dir, 'contexte.md'))) throw new Error('Série inconnue.');
  const one = String(line || '').replace(/\s+/g, ' ').trim().slice(0, 400);
  if (!one) throw new Error('Rien à ajouter.');
  let ctx = readText(join(dir, 'contexte.md')).replace(/\s*$/, '\n');
  if (!/^## Ce que disent les commentaires/m.test(ctx)) ctx += '\n## Ce que disent les commentaires\n';
  writeFileSync(join(dir, 'contexte.md'), `${ctx}${one}\n`);
  return { context: readText(join(dir, 'contexte.md')) };
}

/** The next episode on its own: the majority vote goes into contexte.md, then Claude proposes the story from the whole context */
async function seriesAuto(id) {
  const dir = inside(join(PROJECTS, 'series'), id || '');
  if (!dir || !existsSync(join(dir, 'contexte.md'))) throw new Error('Série inconnue.');
  const v = await seriesVotes(id);
  let context = readText(join(dir, 'contexte.md'));
  const added = v.episode && v.choices.length && !context.includes(v.line) ? `${v.line} → choix majoritaire : ${v.choices[0].choice}` : null;
  if (added) context = addVotes(id, added).context;
  if (!claudeReady()) throw new Error("Claude n'est pas connecté sur ce PC : il ne peut pas proposer l'histoire.");
  const prompt = `Contexte d'une série TikTok « Dans cette ville » (style Roblox) :\n${context}\n\nPropose l'histoire de l'épisode suivant.
Suis le choix majoritaire des commentaires s'il y en a un (section « Ce que disent les commentaires »). Réponds UNIQUEMENT par un JSON
{"title": "...", "story": "..."} : story = 5 à 8 phrases simples en français (résous le cliffhanger précédent tout de suite, garde la
règle du monde et les personnages, finis par un nouveau choix à écrire en commentaire), title = titre court (40 caractères max).`;
  const r = spawnSync(WIN ? 'claude.cmd' : 'claude', ['-p'], { input: prompt, encoding: 'utf8', shell: WIN, timeout: 180000 });
  let j = null;
  try { j = JSON.parse((r.stdout || '').match(/\{[\s\S]*\}/)[0]); } catch { /* below */ }
  if (!j?.story?.trim()) throw new Error(`Claude n'a pas proposé d'histoire${r.stderr ? ` : ${r.stderr.trim().slice(-200)}` : '.'}`);
  return { title: String(j.title || '').slice(0, 60), story: j.story.trim(), votes: added, episode: v.episode, problems: v.problems, context };
}

// ---------------------------------------------------------------- a voice per character
const VOICES = join(PROJECTS, 'voix.json');
const elevenKey = () => postiz.readKeys(KEYS).ELEVENLABS_API_KEY || '';
const SAMPLE = 'Salut ! Dans cette ville, personne ne ment… enfin, presque personne.';

/** A free voice's sample, made once (Town Story's edge-tts) and kept in projets/.apercus */
function freeSample(voice) {
  if (!voices.FREE.some((f) => f.voice === voice)) throw new Error('Voix gratuite inconnue.');
  const dir = join(PROJECTS, '.apercus');
  const mp3 = join(dir, `${voice}.mp3`);
  if (!existsSync(mp3)) {
    mkdirSync(dir, { recursive: true });
    const r = spawnSync(PY, ['-c', voices.FREE_SAMPLE, voice, SAMPLE, mp3], { encoding: 'utf8', timeout: 60000 });
    if (r.status !== 0 || !existsSync(mp3)) throw new Error('Impossible de faire l\'extrait (internet ?).');
  }
  return mp3;
}

// ---------------------------------------------------------------- Connexions: every setting, one entry each
const keysNow = () => postiz.readKeys(KEYS);
const save = (u) => accounts.setKeys(KEYS, u);
const LOCAL = new Set(['sauvegarde', 'donnees']);  // this computer's settings, not service keys
const REDIRECT = `http://127.0.0.1:${PORT}/oauth/google`;
const FREESOUND = process.env.STUDIO_REFS_TEST_BASE ? `${process.env.STUDIO_REFS_TEST_BASE}/freesound` : 'https://freesound.org/apiv2';
let login = null;  // the running `claude auth login`: { child, out }

function claudeLogin() {
  if (!login || login.child.exitCode !== null) {
    const child = spawn(WIN ? 'claude.cmd' : 'claude', ['auth', 'login'], { shell: WIN, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
    login = { child, out: '' };
    const add = (d) => { login.out = (login.out + d).slice(-4000); };
    child.stdout.on('data', add); child.stderr.on('data', add);
  }
  return claudeLoginView();
}
function claudeLoginView() {
  if (!login) return { running: false };
  const url = (login.out.match(/https:\/\/\S+/) || [])[0] || null;
  return { running: login.child.exitCode === null, url, asksCode: /paste code/i.test(login.out), failed: login.child.exitCode > 0 };
}

/** Which lines are filled in, never their values */
function accountsStatus() {
  const k = keysNow(), local = postiz.readKeys(SETTINGS);
  const out = Object.fromEntries(Object.entries(accounts.FIELDS).map(([s, fields]) => {
    const stored = LOCAL.has(s) ? local : k;
    return [s, { set: Object.fromEntries(Object.entries(fields).map(([f, name]) => [f, Boolean(stored[name])])) }];
  }));
  out.claude = { connected: claudeReady(), login: claudeLoginView() };
  out.elevenlabs.connected = Boolean(k.ELEVENLABS_API_KEY);
  out.postiz.connected = postiz.configured(k);
  Object.assign(out.youtube, { connected: social.hasYouTube(k), redirect: REDIRECT });
  out.instagram.connected = social.hasInstagram(k);
  out.freesound.connected = Boolean(k.FREESOUND_API_KEY);
  out.sauvegarde.connected = Boolean(local.STUDIO_BACKUP_HOST && local.STUDIO_BACKUP_DIR);
  out.donnees.connected = Boolean(local.STUDIO_DATA);
  return out;
}

const TESTS = {
  elevenlabs: async (v) => ({ found: `${(await voices.searchEleven(v.key, {})).voices.length} voix disponibles` }),
  postiz: async (v) => ({ accounts: (await postiz.accounts({ POSTIZ_URL: v.url, POSTIZ_API_KEY: v.key }))
    .map((a) => ({ platform: a.platform, name: a.name, reconnect: a.reconnect })) }),
  youtube: async () => {
    const k = keysNow();
    if (!social.hasYouTube(k)) return { found: 'Format correct. « Se connecter avec Google » vérifie l\'ID client.' };
    return { found: `Chaîne : ${await social.youtubeChannel(k, SOCIAL) || 'aucune'}` };
  },
  instagram: async (v) => ({ found: `Compte : @${await social.instagramAccount({ IG_USER_ID: v.userId, IG_ACCESS_TOKEN: v.token }, SOCIAL) || '?'}` }),
  freesound: async (v) => {
    const r = await fetch(`${FREESOUND}/search/text/?query=pop&page_size=1`, { headers: { authorization: `Token ${v.key}` } });
    if (!r.ok) throw new Error(r.status === 401 ? 'Clé Freesound refusée.' : `Freesound a répondu ${r.status}.`);
    return { found: 'Clé acceptée par Freesound.' };
  },
  sauvegarde: async (v) => ({ found: await backup.probe(v) }),
  donnees: async (v) => ({ found: existsSync(join(v.dir, 'town-story-engine'))
    ? 'Dossier utilisable, le moteur 3D y est.' : 'Dossier utilisable. Le moteur 3D n\'y est pas encore (pnpm setup, après redémarrage).' }),
};

const str = (v) => String(v ?? '').trim();
async function accountsAction(service, action, b) {
  if (service === 'claude') {
    if (action === 'test') {
      if (!claudeReady()) throw new Error('Claude n\'est pas connecté sur ce PC.');
      return { found: 'Claude est connecté.' };
    }
    if (action === 'login') return claudeLogin();
    if (action === 'code') {  // the code the person copied from the browser, typed by them on the page
      if (!login || login.child.exitCode !== null) throw new Error('Relance la connexion.');
      login.child.stdin.write(`${str(b.code)}\n`); return claudeLoginView();
    }
    if (action === 'logout') { spawnSync(WIN ? 'claude.cmd' : 'claude', ['auth', 'logout'], { shell: WIN, timeout: 30000 }); return {}; }
    throw new Error('Action inconnue.');
  }
  if (!Object.hasOwn(accounts.FIELDS, service)) throw new Error('Action inconnue.');
  const file = LOCAL.has(service) ? SETTINGS : KEYS;
  const k = postiz.readKeys(file);
  if (service === 'youtube' && action === 'start') return { url: accounts.googleStart(k, REDIRECT) };
  if (action === 'logout') {
    const names = Object.values(accounts.FIELDS[service]);
    if (service === 'youtube') { await accounts.googleRevoke(k.YT_REFRESH_TOKEN); names.push('YT_REFRESH_TOKEN'); }
    accounts.setKeys(file, Object.fromEntries(names.map((n) => [n, null])));
    return {};
  }
  if (action !== 'save' && action !== 'test') throw new Error('Action inconnue.');
  const { values, updates } = accounts.entry(service, b, k);
  if (action === 'test') return TESTS[service](values);
  accounts.setKeys(file, updates);
  return { saved: service === 'donnees' ? 'Enregistré. Pris en compte au prochain démarrage du studio.' : 'Enregistré.' };
}

async function googleCallback(url) {
  const page = (msg, ok) => `<!doctype html><meta charset="utf-8"><title>YouTube</title><body style="font:16px system-ui;padding:40px">
    <h2 style="color:${ok ? '#0a7a3d' : '#b3261e'}">${ok ? 'YouTube est connecté.' : 'La connexion a échoué.'}</h2><p>${msg}</p>
    <p>Tu peux fermer cette fenêtre et revenir au studio.</p>${ok ? '<script>setTimeout(()=>window.close(),1500)</script>' : ''}</body>`;
  const esc = (t) => String(t).replace(/[<>&"]/g, (c) => `&#${c.charCodeAt(0)};`);
  if (url.searchParams.get('error')) return page(esc(url.searchParams.get('error')), false);
  try {
    const token = await accounts.googleFinish(keysNow(), { code: url.searchParams.get('code') || '', state: url.searchParams.get('state') || '' }, REDIRECT);
    save({ YT_REFRESH_TOKEN: token });
    return page('Les commentaires et la rétention de ta chaîne apparaîtront sur la page de chaque vidéo publiée.', true);
  } catch (err) { return page(esc(err.message), false); }
}

// ---------------------------------------------------------------- open in OpenFilm
function openInEditor(rel) {
  const dir = inside(PROJECTS, rel);
  if (!dir || !existsSync(join(dir, 'film.html'))) throw new Error('Projet introuvable.');
  if (!existsSync(join(REPO, 'openfilm', 'node_modules', '.modules.yaml'))) throw new Error("OpenFilm n'est pas installé : installe-le depuis la page Connexions, puis relance le studio.");
  const dev = join(OPENFILM, '.dev', 'bin', WIN ? 'openfilm.cmd' : 'openfilm');
  // the page opens the address itself: OpenFilm must not open a second browser
  const opts = { encoding: 'utf8', timeout: 60000, env: { ...process.env, OPENFILM_NO_BROWSER: '1' } };
  const r = existsSync(dev)
    ? spawnSync(dev, ['open', WIN ? `"${dir}"` : dir], { ...opts, shell: WIN })
    : spawnSync(process.execPath, [join(OPENFILM, 'bin', 'openfilm.mjs'), 'open', dir], opts);
  const text = `${r.stdout || ''}${r.stderr || ''}`;
  const url = (text.match(/https?:\/\/127\.0\.0\.1:\d+\S*/) || [])[0];
  if (r.status !== 0 && !url) throw new Error(`OpenFilm n'a pas pu ouvrir le projet : ${text.trim().slice(-300)}`);
  return { url: url || 'http://127.0.0.1:4848' };
}

function claudeReady() {
  const r = spawnSync(WIN ? 'claude.cmd' : 'claude', ['auth', 'status'], { encoding: 'utf8', shell: WIN, timeout: 15000 });
  return /"loggedIn":\s*true/.test(r.stdout || '');
}

// ---------------------------------------------------------------- backup to the home server, usage counter
const BACKUP = join(HERE, 'backup.mjs');
const sideJob = (kind) => [...jobs.values()].find((j) => j.kind === kind && j.state === 'running');
function startBackup() {
  if (sideJob('sauvegarde') || sideJob('restauration')) throw new Error('Une sauvegarde ou une restauration est déjà en cours.');
  backup.config();
  return startJob('sauvegarde', [process.execPath, BACKUP], { name: 'Sauvegarde' });
}
function startRestore(b) {
  if (sideJob('sauvegarde') || sideJob('restauration')) throw new Error('Une sauvegarde ou une restauration est déjà en cours.');
  backup.config();
  const target = String(b.target || '').trim();
  const live = target && resolve(target) === PROJECTS;
  if (live && b.confirm !== true) throw new Error('Confirme le remplacement des projets en cours.');
  const args = [process.execPath, BACKUP, 'restore', String(b.snapshot || '')];
  if (target) args.push(resolve(target));
  if (live) args.push('--remplacer');
  return startJob('restauration', args, { name: 'Restauration' });
}
function backupView() {
  const run = sideJob('sauvegarde') || sideJob('restauration');
  const last = [...jobs.values()].filter((j) => j.kind === 'sauvegarde' || j.kind === 'restauration').at(-1);
  let off = null;
  try { backup.config(); } catch (err) { off = err.message; }
  return { state: backup.state(), off, running: run ? jobView(run) : null, projects: PROJECTS,
    last: last && !run ? { kind: last.kind, ok: last.state === 'done', text: last.state === 'done' ? last.log.at(-1) : last.error } : null };
}
function usageView() {
  const lib = library();
  const vids = [...lib.videos, ...lib.series.flatMap((x) => x.episodes)].filter((v) => v.render_s).sort((a, b) => b.changed - a.changed).slice(0, 5);
  return { ...usage.summary(USAGE), videos: vids.map((v) => ({ name: v.name, render_s: v.render_s, mode: v.mode })), nuitDebut: reglages().nuitDebut };
}

// ---------------------------------------------------------------- http
function send(res, code, body, type = 'application/json') {
  res.writeHead(code, { 'content-type': type, 'cache-control': 'no-store' });
  res.end(type === 'application/json' ? JSON.stringify(body) : body);
}

function sendFile(req, res, p) {
  if (!p || !existsSync(p) || statSync(p).isDirectory()) return send(res, 404, { error: 'introuvable' });
  const size = statSync(p).size;
  const type = TYPES[extname(p).toLowerCase()] || 'application/octet-stream';
  const range = /bytes=(\d*)-(\d*)/.exec(req.headers.range || '');
  if (range) {  // video and audio seek by ranges
    const start = range[1] ? Number(range[1]) : 0;
    const end = range[2] ? Math.min(Number(range[2]), size - 1) : size - 1;
    res.writeHead(206, { 'content-type': type, 'content-range': `bytes ${start}-${end}/${size}`, 'accept-ranges': 'bytes', 'content-length': end - start + 1 });
    return createReadStream(p, { start, end }).pipe(res);
  }
  res.writeHead(200, { 'content-type': type, 'content-length': size, 'accept-ranges': 'bytes' });
  createReadStream(p).pipe(res);
}

const body = (req) => new Promise((ok, ko) => {
  let s = '';
  req.on('data', (d) => { s += d; if (s.length > 1e6) ko(new Error('trop long')); });
  req.on('end', () => { try { ok(s ? JSON.parse(s) : {}); } catch (e) { ko(e); } });
});

export const localHost = (h) => /^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/i.test(h || '');

const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x');
  const p = decodeURIComponent(url.pathname);
  try {
    // only this PC by name: blocks DNS rebinding, where a web page points its own domain at 127.0.0.1
    if (!localHost(req.headers.host)) return send(res, 403, { error: 'Accès refusé.' });
    if (req.method === 'GET') {
      if (p === '/api/library') return send(res, 200, library());
      if (p === '/api/cast') return send(res, 200, cast());
      if (p === '/api/health') return send(res, 200, { claude: claudeReady(), engine: existsSync(PY), modes: MODES });
      if (p === '/api/social') return send(res, 200, await socialFor(url.searchParams.get('project')));
      if (p === '/api/series/votes') return send(res, 200, await seriesVotes(url.searchParams.get('series')));
      if (p === '/api/voices') return send(res, 200, { eleven: Boolean(elevenKey()), free: voices.FREE, choices: voices.loadChoices(VOICES) });
      if (p === '/api/voices/search') {
        const key = elevenKey();
        if (!key) return send(res, 200, { voices: [], note: 'Ajoute ta clé ElevenLabs sur la page Connexions pour chercher les voix ElevenLabs.' });
        return send(res, 200, await voices.searchEleven(key, Object.fromEntries(url.searchParams)));
      }
      if (p === '/api/voices/sample') return sendFile(req, res, freeSample(url.searchParams.get('voice') || ''));
      if (p === '/api/queue') return send(res, 200, queueView());
      if (p === '/api/backup') return send(res, 200, backupView());
      if (p === '/api/backup/snapshots') return send(res, 200, await backup.list());
      if (p === '/api/usage') return send(res, 200, usageView());
      if (p === '/api/calendar') {
        const keys = keysNow();
        if (!postiz.configured(keys)) return send(res, 200, { configured: false, posts: [] });
        return send(res, 200, { configured: true, posts: await postiz.scheduled(keys, url.searchParams.get('from'), url.searchParams.get('to')) });
      }
      if (p === '/api/refs') return send(res, 200, refsList());
      if (p === '/api/styles') return send(res, 200, stylesList());
      if (p.startsWith('/refs/')) return sendFile(req, res, inside(REFS, p.slice(6)));
      if (p === '/api/inspiration') { const id = slug(url.searchParams.get('id') || ''); return id && existsSync(join(INSP, id)) ? send(res, 200, inspView(id)) : send(res, 404, { error: 'Inspiration introuvable.' }); }
      if (p === '/api/accounts') return send(res, 200, await accountsStatus());
      if (p === '/api/composants') return send(res, 200, await composants(url.searchParams.get('maj') === '1'));
      if (p === '/oauth/google') { res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); return res.end(await googleCallback(url)); }
      if (p === '/api/stats') return send(res, 200, await stats());
      if (p === '/api/publish/status') return send(res, 200, { configured: postiz.configured(postiz.readKeys(KEYS)) });
      if (p === '/api/publish/accounts') {
        const keys = postiz.readKeys(KEYS);
        if (!postiz.configured(keys)) return send(res, 200, { configured: false, accounts: [] });
        return send(res, 200, { configured: true, accounts: await postiz.accounts(keys) });
      }
      if (p === '/api/jobs') return send(res, 200, [...jobs.values()].map(jobView).reverse());
      if (p.startsWith('/api/jobs/')) { const j = jobs.get(p.slice(10)); return j ? send(res, 200, jobView(j)) : send(res, 404, { error: 'tâche inconnue' }); }
      if (p === '/api/poster') return sendFile(req, res, poster(url.searchParams.get('p') || ''));
      if (p.startsWith('/files/')) return sendFile(req, res, inside(PROJECTS, p.slice(7)));
      if (p.startsWith('/clip/')) return sendFile(req, res, inside(CLIPS, p.slice(6)));
      if (p === '/ts/cast_lineup.png' || p === '/ts/assets/cast_lineup.jpg') return sendFile(req, res, join(TS, p.slice(4)));
      return sendFile(req, res, inside(join(HERE, 'public'), p === '/' || !extname(p) ? 'index.html' : p.slice(1)));
    }
    if (req.method === 'POST') {
      // JSON only: a page from another site cannot send that without asking first, so it cannot change keys or start jobs
      // a file for the References library: raw bytes, with a header another site cannot send without asking first
      if (p === '/api/refs/upload' && req.headers['x-studio'] === '1') return send(res, 200, await refAdd(req, url));
      if (p === '/api/inspiration/upload' && req.headers['x-studio'] === '1') return send(res, 200, await inspUpload(req, url));
      if (p === '/api/styles/upload' && req.headers['x-studio'] === '1') return send(res, 200, await styleUpload(req, url));
      if (!/^application\/json/.test(req.headers['content-type'] || '')) return send(res, 415, { error: 'JSON attendu' });
      const b = await body(req);
      if (p === '/api/queue') { queue.add(QUEUE, b); queueTick(); return send(res, 200, queueView()); }
      if (p === '/api/queue/change') { queue.change(QUEUE, String(b.id || ''), String(b.action || '')); return send(res, 200, queueView()); }
      if (p === '/api/backup') return send(res, 200, jobView(startBackup()));
      if (p === '/api/composants') return send(res, 200, jobView(installComposant(b)));
      if (p === '/api/backup/restore') return send(res, 200, jobView(startRestore(b)));
      if (p === '/api/reglages') return send(res, 200, setReglages(b));
      if (p === '/api/hooks') return send(res, 200, await hooks(b));
      if (p === '/api/refs/remove') return send(res, 200, refRemove(String(b.id || '')));
      if (p === '/api/refs/redo') return send(res, 200, jobView(startRefs(b)));
      if (p === '/api/inspiration/link') return send(res, 200, inspLink(b.url));
      if (p === '/api/styles') return send(res, 200, jobView(startStyle(b)));
      if (p === '/api/styles/rename') return send(res, 200, styleRename(b));
      if (p === '/api/styles/remove') return send(res, 200, styleRemove(b.id));
      if (p === '/api/videos') return send(res, 200, jobView(startVideo(b)));
      if (p === '/api/characters') return send(res, 200, jobView(startCharacter(b)));
      if (p === '/api/series') return send(res, 200, newSeries(b));
      if (p === '/api/context') { saveContext(b.series, String(b.text || '')); return send(res, 200, { ok: true }); }
      if (p === '/api/voices') return send(res, 200, { choices: voices.choose(VOICES, String(b.who || ''), b.clear ? null : b) });
      { const m = p.match(/^\/api\/accounts\/(\w+)\/(\w+)$/); if (m) return send(res, 200, await accountsAction(m[1], m[2], b)); }
      if (p === '/api/social/reply') return send(res, 200, await socialReply(b));
      if (p === '/api/series/votes') return send(res, 200, addVotes(b.series, b.line));
      if (p === '/api/series/auto') return send(res, 200, await seriesAuto(b.series));
      if (p === '/api/publish/text') return send(res, 200, proposeText(b.project));
      if (p === '/api/publish') return send(res, 200, await publishVideo(b));
      if (p === '/api/retouche') return send(res, 200, jobView(startRetouch(b)));
      if (p === '/api/miniature') return send(res, 200, jobView(startThumb(b)));
      if (p === '/api/qc') return send(res, 200, jobView(startQc(b)));
      if (p === '/api/score') return send(res, 200, jobView(startScore(b)));
      if (p === '/api/version') return send(res, 200, jobView(startVersion(b)));
      if (p === '/api/open') return send(res, 200, openInEditor(b.project || ''));
    }
    send(res, 404, { error: 'introuvable' });
  } catch (e) {
    send(res, 400, { error: e.message });
  }
});

server.listen(PORT, '127.0.0.1', () => console.log(`Studio TikTok · http://127.0.0.1:${PORT}`));
