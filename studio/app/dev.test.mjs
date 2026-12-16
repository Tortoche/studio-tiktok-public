// node studio/app/dev.test.mjs : dev.mjs refuses a taken port, and stops the whole process tree when the studio server dies;
// it keeps the server up when OpenFilm is missing or dies.
import assert from 'node:assert';
import { spawnSync } from 'node:child_process';
import { chmodSync, copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { delimiter, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const dev = fileURLToPath(new URL('dev.mjs', import.meta.url));
const tmp = mkdtempSync(join(tmpdir(), 'dev_test_'));
// a throwaway app, so the test does not depend on OpenFilm being installed in this checkout
const app = join(tmp, 'app'), copy = join(app, 'studio', 'app', 'dev.mjs');
mkdirSync(join(app, 'studio', 'app'), { recursive: true });
mkdirSync(join(app, 'openfilm'));
copyFileSync(dev, copy);
writeFileSync(join(app, 'studio', 'app', 'server.mjs'), 'setTimeout(() => process.exit(3), 2000);');
const run = (env) => spawnSync(process.execPath, [copy], { encoding: 'utf8', timeout: 20000, env: { ...process.env, STUDIO_NO_BROWSER: '1', ...env } });

const busy = createServer();
await new Promise((r) => busy.listen(0, '127.0.0.1', r));
const port = String(busy.address().port);
const taken = run({ STUDIO_PORT: port });
assert.equal(taken.status, 1);
assert.match(taken.stderr, new RegExp(`Le port ${port} est déjà utilisé`));
await new Promise((r) => busy.close(r));

const without = run({ STUDIO_PORT: port });
assert.match(without.stderr, /OpenFilm n'est pas installé/);
assert.equal(without.status, 3, 'the server ran on its own until it exited');
mkdirSync(join(app, 'openfilm', 'node_modules'));
writeFileSync(join(app, 'openfilm', 'node_modules', '.modules.yaml'), '');

if (process.platform === 'win32') {
  // fake pnpm starts a grandchild (vite, in real life); server.mjs exits after 2 s
  const posix = (p) => p.replaceAll('\\', '/');
  const pidFile = posix(join(tmp, 'pid'));
  writeFileSync(join(tmp, 'vite.js'), `require('fs').writeFileSync('${pidFile}', String(process.pid)); setInterval(() => {}, 1000);`);
  writeFileSync(join(tmp, 'pnpm.cmd'), `@"${process.execPath}" "${join(tmp, 'vite.js')}"\r\n`);
  chmodSync(join(tmp, 'pnpm.cmd'), 0o755);
  const path = Object.keys(process.env).find((k) => k.toUpperCase() === 'PATH');
  const out = run({ STUDIO_PORT: port, [path]: tmp + delimiter + process.env[path] });
  assert.match(out.stdout, new RegExp(`http://127\\.0\\.0\\.1:${port}`));
  const pid = Number(readFileSync(pidFile, 'utf8'));
  let alive = true;
  try { process.kill(pid, 0); } catch { alive = false; }
  if (alive) process.kill(pid);
  assert.ok(!alive, 'the grandchild survived dev.mjs');

  writeFileSync(join(tmp, 'pnpm.cmd'), '@exit /b 1\r\n');
  const dead = run({ STUDIO_PORT: port, [path]: tmp + delimiter + process.env[path] });
  assert.match(dead.stderr, /OpenFilm s'est arrêté/);
  assert.equal(dead.status, 3, 'OpenFilm dying must not stop the server');
}
rmSync(tmp, { recursive: true, force: true });
console.log('dev ok');
