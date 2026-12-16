// node studio/app/dev.test.mjs : dev.mjs refuses a taken port, and stops the whole process tree when a service dies.
import assert from 'node:assert';
import { spawnSync } from 'node:child_process';
import { chmodSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { delimiter, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const dev = fileURLToPath(new URL('dev.mjs', import.meta.url));
const tmp = mkdtempSync(join(tmpdir(), 'dev_test_'));
const run = (env) => spawnSync(process.execPath, [dev], { encoding: 'utf8', timeout: 20000, env: { ...process.env, STUDIO_NO_BROWSER: '1', ...env } });

const busy = createServer();
await new Promise((r) => busy.listen(0, '127.0.0.1', r));
const port = String(busy.address().port);
const taken = run({ STUDIO_PORT: port });
assert.equal(taken.status, 1);
assert.match(taken.stderr, new RegExp(`Le port ${port} est déjà utilisé`));
await new Promise((r) => busy.close(r));

if (process.platform === 'win32') {
  // fake pnpm starts a grandchild (vite, in real life); server.mjs is replaced by a crash after 2 s
  const posix = (p) => p.replaceAll('\\', '/');
  const pidFile = posix(join(tmp, 'pid'));
  writeFileSync(join(tmp, 'vite.js'), `require('fs').writeFileSync('${pidFile}', String(process.pid)); setInterval(() => {}, 1000);`);
  writeFileSync(join(tmp, 'pnpm.cmd'), `@"${process.execPath}" "${join(tmp, 'vite.js')}"\r\n`);
  chmodSync(join(tmp, 'pnpm.cmd'), 0o755);
  writeFileSync(join(tmp, 'crash.cjs'), `if (/server\\.mjs$/.test(process.argv[1])) { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 2000); process.exit(1); }`);
  const path = Object.keys(process.env).find((k) => k.toUpperCase() === 'PATH');
  const out = run({ STUDIO_PORT: port, [path]: tmp + delimiter + process.env[path], NODE_OPTIONS: `--require "${posix(join(tmp, 'crash.cjs'))}"` });
  assert.match(out.stdout, new RegExp(`http://127\\.0\\.0\\.1:${port}`));
  const pid = Number(readFileSync(pidFile, 'utf8'));
  let alive = true;
  try { process.kill(pid, 0); } catch { alive = false; }
  if (alive) process.kill(pid);
  assert.ok(!alive, 'the grandchild survived dev.mjs');
}
rmSync(tmp, { recursive: true, force: true });
console.log('dev ok');
