// node studio/app/lancer.test.mjs : the launcher starts a studio and ends with it, reuses a running one, and reports a failure.
import assert from 'node:assert';
import { spawn } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const tmp = mkdtempSync(join(tmpdir(), 'lancer_test_'));
const app = join(tmp, 'studio', 'app');
mkdirSync(app, { recursive: true });
for (const f of ['lancer.mjs', 'paths.mjs', 'publish.mjs']) copyFileSync(new URL(f, import.meta.url), join(app, f));
const errors = join(tmp, 'data', 'journaux', 'erreur.txt');
const fake = (body) => writeFileSync(join(app, 'dev.mjs'), body);
const run = (port) => new Promise((done) => spawn(process.execPath, [join(app, 'lancer.mjs')], { stdio: 'inherit',
  env: { ...process.env, STUDIO_PORT: String(port), STUDIO_DATA: join(tmp, 'data'), STUDIO_NO_BROWSER: '1' } }).on('exit', done));
const listen = createServer((q, r) => r.end('<title>Studio TikTok</title>'));
await new Promise((r) => listen.listen(0, '127.0.0.1', r));
const { port } = listen.address();

fake('process.exit(9);');  // must not be started: the studio already answers
assert.equal(await run(port), 0);
await new Promise((r) => { listen.close(r); listen.closeAllConnections(); });

fake("console.error('panne simulée'); process.exit(1);");
assert.equal(await run(port), 1);
const text = readFileSync(errors, 'utf16le');
assert.match(text, /n'a pas démarré/);
assert.match(text, /panne simulée/);
assert.match(text, /studio\.log/);

rmSync(errors);
fake(`import { createServer } from 'node:http';
createServer((q, r) => r.end('<title>Studio TikTok</title>')).listen(${port}, '127.0.0.1');
setTimeout(() => process.exit(0), 3000);`);
assert.equal(await run(port), 0);
assert.ok(!existsSync(errors));
rmSync(tmp, { recursive: true, force: true });
console.log('lancer ok');
