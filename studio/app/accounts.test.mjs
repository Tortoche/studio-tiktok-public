// node studio/app/accounts.test.mjs: keys.env edits and the Google sign-in, against a fake local token server.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { entry, googleFinish, googleRevoke, googleStart, setKeys } from './accounts.mjs';
import { readKeys } from './publish.mjs';

const file = join(mkdtempSync(join(tmpdir(), 'keys-')), 'keys.env');
writeFileSync(file, '# mine\r\nOPENAI_API_KEY=keep\r\nELEVENLABS_API_KEY=\r\n');
setKeys(file, { ELEVENLABS_API_KEY: 'abc', POSTIZ_URL: 'http://p/api/public/v1' });
assert.equal(readFileSync(file, 'utf8'), '# mine\nOPENAI_API_KEY=keep\nELEVENLABS_API_KEY=abc\nPOSTIZ_URL=http://p/api/public/v1\n');
setKeys(file, { ELEVENLABS_API_KEY: null });
assert.equal(readKeys(file).ELEVENLABS_API_KEY, '');
assert.equal(readKeys(file).OPENAI_API_KEY, 'keep');                 // other lines stay
assert.throws(() => setKeys(file, { OPENAI_API_KEY: 'x' }), /inconnu/);  // only the studio's own lines
assert.throws(() => setKeys(file, { POSTIZ_API_KEY: 'a\nYT_REFRESH_TOKEN=b' }), /invalide/);

// an entry of the Connexions page: typed values over stored ones, only the typed ones written
const stored = { POSTIZ_URL: 'http://p/api', POSTIZ_API_KEY: 'k' };
assert.deepEqual(entry('postiz', {}, stored), { values: { url: 'http://p/api', key: 'k' }, updates: {} });
assert.deepEqual(entry('postiz', { key: ' k2 ' }, stored).updates, { POSTIZ_API_KEY: 'k2' });
assert.throws(() => entry('postiz', { url: 'http://autre/api' }, stored), /aussi la clé/);  // the stored key stays with its address
assert.throws(() => entry('freesound', {}, {}), /Freesound/);
assert.throws(() => entry('constructor', {}, {}), /inconnue/);
assert.throws(() => entry('donnees', { dir: 'relatif' }, {}), /dossier/);
assert.deepEqual(entry('donnees', { dir: tmpdir() }, {}).updates, { STUDIO_DATA: tmpdir() });

// the data folder chosen on the page: read by the studio and by the pipeline alike, from the default place
const home = mkdtempSync(join(tmpdir(), 'data-'));
const env = { ...process.env, LOCALAPPDATA: home, XDG_DATA_HOME: home };
delete env.STUDIO_DATA;
const local = join(home, process.platform === 'win32' ? 'StudioTikTok' : 'studio-tiktok');
setKeys(join(local, 'reglages.env'), { STUDIO_DATA: join(home, 'ailleurs') });
const here = dirname(fileURLToPath(import.meta.url));
const node = spawnSync(process.execPath, ['--input-type=module', '-e', `console.log((await import(${JSON.stringify(pathToFileURL(join(here, 'paths.mjs')).href)})).DATA)`], { env, encoding: 'utf8' });
assert.equal(node.stdout.trim(), join(home, 'ailleurs'), node.stderr);
const py = spawnSync('python', ['-c', 'import paths; print(paths.DATA)'], { env, cwd: join(here, '..', 'pipeline'), encoding: 'utf8' });
assert.equal(py.stdout.trim(), join(home, 'ailleurs'), py.stderr);

const seen = [];
const fake = createServer((req, res) => {
  let s = ''; req.on('data', (d) => { s += d; });
  req.on('end', () => {
    const q = new URLSearchParams(s); seen.push({ url: req.url, q });
    res.setHeader('content-type', 'application/json');
    if (req.url === '/token' && q.get('code') === 'good') return res.end('{"refresh_token":"R1","access_token":"A"}');
    res.statusCode = req.url === '/revoke' ? 200 : 400; res.end('{"error":"invalid_grant"}');
  });
});
await new Promise((ok) => fake.listen(0, '127.0.0.1', ok));
const base = `http://127.0.0.1:${fake.address().port}`;
Object.assign(process.env, { STUDIO_GOOGLE_AUTH_URL: `${base}/auth`, STUDIO_GOOGLE_TOKEN_URL: `${base}/token`, STUDIO_GOOGLE_REVOKE_URL: `${base}/revoke` });

const keys = { YT_CLIENT_ID: 'id.apps.googleusercontent.com', YT_CLIENT_SECRET: 's' };
const redirect = 'http://127.0.0.1:4850/oauth/google';
assert.throws(() => googleStart({}, redirect), /ID client/);
const u = new URL(googleStart(keys, redirect));
assert.equal(u.searchParams.get('redirect_uri'), redirect);
assert.equal(u.searchParams.get('access_type'), 'offline');
const state = u.searchParams.get('state');
await assert.rejects(googleFinish(keys, { code: 'good', state: 'forged' }, redirect), /expirée ou inconnue/);
assert.equal(await googleFinish(keys, { code: 'good', state }, redirect), 'R1');
assert.equal(seen.at(-1).q.get('client_secret'), 's');
await assert.rejects(googleFinish(keys, { code: 'good', state }, redirect), /expirée ou inconnue/);  // a state works once
const s2 = new URL(googleStart(keys, redirect)).searchParams.get('state');
await assert.rejects(googleFinish(keys, { code: 'bad', state: s2 }, redirect), /invalid_grant/);
await googleRevoke('R1');
assert.equal(seen.at(-1).url, '/revoke');
fake.close();
console.log('ok');
