// node studio/app/backup.test.mjs: backup rules (exclusions, manifest diff, pruning by date), the tar written and read
// back, and the usage parser. With STUDIO_BACKUP_REEL=1, also a real small backup + restore on the server, in
// /root/backups/studio-tiktok/essai (removed at the end), compared by checksums.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { join, relative, sep } from 'node:path';
import { PassThrough, Readable } from 'node:stream';

const tmp = mkdtempSync(join(tmpdir(), 'sauvegarde-'));
const REEL = process.env.STUDIO_BACKUP_REEL === '1';
Object.assign(process.env, { STUDIO_DATA: join(tmp, 'data'), STUDIO_PROJECTS: join(tmp, 'projets'), TOWN_STORY_DIR: join(tmp, 'moteur') });
// REEL: give STUDIO_BACKUP_HOST, _USER, _KEY and _DIR (a throwaway studio-tiktok folder: it is deleted at the end)
const b = await import('./backup.mjs');
const u = await import('./usage.mjs');

// exclusions: keys and secrets never leave the PC; caches and frames are rebuilt
for (const p of ['moteur/keys.env', 'projets/.env', 'projets/x/.env.local', 'projets/x/api_token.json', 'projets/x/client_secret.json',
  'projets/x/frames/0001.png', 'projets/node_modules/a.js', 'projets/x/.openfilm/cache/a.bin', 'projets/.apercus/v.mp3', 'projets/x/poster.jpg']) assert.ok(b.excluded(p), p);
for (const p of ['projets/x/export.mp4', 'projets/x/scenes.json', 'projets/x/clips/scene_01.mp4', 'projets/series/s/contexte.md',
  'projets/references/index.json', 'projets/reglages.json', 'moteur/settings.json', 'moteur/avatars_classic/ben.json']) assert.ok(!b.excluded(p), p);

// manifest diff
assert.deepEqual(b.diff({ a: [1, 1], b: [2, 2], c: [3, 3] }, { a: [1, 1], b: [2, 5], d: [4, 4] }), { changed: ['b', 'd'], removed: ['c'] });
assert.deepEqual(b.diff({}, { a: [1, 1] }), { changed: ['a'], removed: [] });

// pruning: older than 14 days goes, the newest always stays, other names are never touched
const now = new Date(2026, 11, 16, 3, 30);
assert.equal(b.snapName(now), '2026-12-16_033000');
assert.deepEqual(b.prune(['2026-11-30_033000', '2026-12-01_033000', '2026-12-02_040000', '2026-12-16_033000', 'autre', '2026-11-01_033000.part'], now),
  ['2026-11-30_033000', '2026-12-01_033000']);
assert.deepEqual(b.prune(['2026-01-01_033000'], now), []);                    // the only (old) snapshot stays

// tar written then read back: same bytes, long and accented names, no path may leave the target
const src = join(tmp, 'src'), out = join(tmp, 'out');
const long = `${'dossier-tres-long/'.repeat(8)}épisode final.json`;
const files = { 'a.txt': 'bonjour', 'é/fiché.txt': 'accents', [long]: 'long', 'vide.bin': '', 'gros.bin': Buffer.alloc(70000, 7) };
for (const [p, d] of Object.entries(files)) { mkdirSync(join(src, ...p.split('/').slice(0, -1)), { recursive: true }); writeFileSync(join(src, ...p.split('/')), d); }
const list = Object.fromEntries(Object.keys(files).map((p) => [p, [statSync(join(src, ...p.split('/'))).size, 1700000000]]));
const pipe = new PassThrough();
Readable.from(b.tarStream(list, (p) => join(src, ...p.split('/')), { '.manifest.json': Buffer.from('{}') })).pipe(pipe);
assert.equal(await b.untar(pipe, out), 6);
for (const [p, d] of Object.entries(files)) assert.deepEqual(readFileSync(join(out, ...p.split('/'))), Buffer.from(d), p);
assert.equal(Math.round(statSync(join(out, 'a.txt')).mtimeMs / 1000), 1700000000);
const evil = new PassThrough();
Readable.from(b.tarStream({ '../dehors.txt': [1, 0] }, () => join(src, 'a.txt'))).pipe(evil);
await assert.rejects(b.untar(evil, join(tmp, 'evil')), /refusé/);

// settings: none = disabled; refused values never reach ssh
const none = join(tmp, 'aucun.env');
assert.throws(() => b.config({}, none), /désactivée/);
const good = { STUDIO_BACKUP_HOST: 'nas.example', STUDIO_BACKUP_USER: 'moi', STUDIO_BACKUP_DIR: '/srv/studio-tiktok/' };
assert.deepEqual(b.config(good, none), { host: 'moi@nas.example', key: '', dir: '/srv/studio-tiktok' });
for (const bad of [{ STUDIO_BACKUP_HOST: '-oProxyCommand=x' }, { STUDIO_BACKUP_USER: '-x' }, { STUDIO_BACKUP_KEY: '-x' }, { STUDIO_BACKUP_DIR: '/srv/photos' },
  { STUDIO_BACKUP_DIR: '/srv/studio-tiktok/..' }, { STUDIO_BACKUP_DIR: "/srv/studio-tiktok/a'b" }]) {
  assert.throws(() => b.config({ ...good, ...bad }, none), Error, JSON.stringify(bad));
}

// usage: the Claude limit in the CLI's words
assert.deepEqual(u.parseLimit('Error: 5-hour limit reached ∙ resets 3pm'), { label: 'limite de 5 h', resets: '15:00' });
assert.deepEqual(u.parseLimit("You've hit your limit · resets 11:30pm (Europe/Paris)"), { label: 'limite atteinte', resets: '23:30' });
assert.deepEqual(u.parseLimit('5-hour limit · resets 14:45'), { label: 'limite de 5 h', resets: '14:45' });
assert.equal(u.parseLimit('Claude AI usage limit reached|1734567890').label, 'limite atteinte');
assert.deepEqual(u.parseLimit('Weekly limit reached'), { label: 'limite atteinte', resets: null });
assert.equal(u.parseLimit('segment 3 ok'), null);
const uf = join(tmp, 'usage.jsonl');
u.record(uf, { kind: 'video', seconds: 600 }); u.record(uf, { kind: 'retouche', seconds: 60, limit: { label: 'limite de 5 h', resets: '15:00' } }); u.record(uf, { kind: 'sauvegarde', seconds: 30 });
const s = u.summary(uf, Date.now());
assert.equal(s.today, 660); assert.equal(s.pauses, 1); assert.equal(s.limit.resets, '15:00');
assert.equal(u.summary(uf, Date.now() + 6 * 36e5).limit, null);              // an old limit is over

if (REEL) {
  // a small real project, a key that must stay on the PC, a cache that is not sent
  const P = process.env.STUDIO_PROJECTS, T = process.env.TOWN_STORY_DIR;
  const put = (p, d) => { mkdirSync(join(p, '..'), { recursive: true }); writeFileSync(p, d); };
  put(join(P, 'essai', 'export.mp4'), Buffer.alloc(200000, 1)); put(join(P, 'essai', 'scenes.json'), '{"name":"essai"}');
  put(join(P, 'essai', 'frames', '0001.png'), 'x'); put(join(P, 'series', 'la_ville', 'contexte.md'), '# La ville\n');
  put(join(P, 'a_supprimer.txt'), 'bientôt parti'); put(join(P, 'épisode', 'é.txt'), 'accent'); put(join(P, long), 'long');
  put(join(T, 'keys.env'), 'NE_PAS_ENVOYER=1'); put(join(T, 'settings.json'), '{}'); put(join(T, 'avatars_classic', 'ben.json'), '{}');
  const c = b.config();
  const first = await b.backup();
  assert.equal(first.files, 8);
  await new Promise((r) => setTimeout(r, 1100));
  writeFileSync(join(P, 'essai', 'scenes.json'), '{"name":"essai 2"}'); rmSync(join(P, 'a_supprimer.txt'));
  const second = await b.backup();
  assert.equal(second.sent, 1);                                                // only the changed file travels
  const snaps = await b.list();
  console.log('instantanés :', snaps.map((x) => `${x.name} ${(x.bytes / 1e3).toFixed(0)} Ko`).join(', '));
  const back = await b.restore(second.snapshot, join(tmp, 'restauration'));
  const sums = (root) => Object.fromEntries(readdirSync(root, { recursive: true }).filter((f) => statSync(join(root, f)).isFile())
    .map((f) => [f.split(sep).join('/'), createHash('sha256').update(readFileSync(join(root, f))).digest('hex')]));
  const want = { ...Object.fromEntries(Object.entries(sums(P)).filter(([f]) => !b.excluded(`projets/${f}`)).map(([f, h]) => [`projets/${f}`, h])),
    ...Object.fromEntries(Object.entries(sums(T)).filter(([f]) => !b.excluded(`moteur/${f}`)).map(([f, h]) => [`moteur/${f}`, h])) };
  assert.deepEqual(sums(back.target), want);
  assert.ok(!Object.keys(sums(back.target)).some((f) => f.endsWith('keys.env') || f.includes('frames')));
  await assert.rejects(b.restore(second.snapshot, P), /confirmation/);           // live projects: never without confirm
  const wipe = spawnSync('ssh', [...(c.key ? ['-i', c.key] : []), '-o', 'BatchMode=yes', c.host, `rm -rf -- '${c.dir}'`]);
  assert.equal(wipe.status, 0);
  console.log(`restauration identique : ${back.files} fichiers, sommes SHA-256 égales (${relative(tmp, back.target)})`);
}
rmSync(tmp, { recursive: true, force: true });
console.log('ok');
