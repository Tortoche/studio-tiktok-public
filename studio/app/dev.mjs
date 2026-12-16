// pnpm dev: the Studio TikTok home (http://127.0.0.1:4850, or STUDIO_PORT) and OpenFilm Studio behind it (the editing tool, :4848).
// Ctrl+C stops both. OpenFilm is optional at start: without it the home page still runs.
import { spawn, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { createServer } from 'node:net';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const WIN = process.platform === 'win32';
const port = Number(process.env.STUDIO_PORT || 4850);
const url = `http://127.0.0.1:${port}`;

// checked before anything starts: a server.mjs dying on EADDRINUSE would leave OpenFilm half up
const free = await new Promise((done) => {
  const probe = createServer().once('error', () => done(false));
  probe.listen(port, '127.0.0.1', () => probe.close(() => done(true)));
});
if (!free) {
  console.error(`Le port ${port} est déjà utilisé : le studio tourne peut-être déjà (${url}).\nFerme-le, ou choisis un autre port avec la variable STUDIO_PORT.`);
  process.exit(1);
}

// same test as install.ps1: a failed pnpm install leaves node_modules without this file
const openfilm = existsSync(join(REPO, 'openfilm', 'node_modules', '.modules.yaml'))
  ? spawn(WIN ? 'pnpm.cmd' : 'pnpm', ['--dir', 'openfilm', 'dev'], { cwd: REPO, stdio: 'inherit', shell: WIN, env: { ...process.env, OPENFILM_NO_BROWSER: '1' } })
  : null;
if (!openfilm) console.error("OpenFilm n'est pas installé : l'éditeur est indisponible (page Connexions, ou « compléter l'installation »).");
const server = spawn(process.execPath, [join(REPO, 'studio', 'app', 'server.mjs')], { cwd: REPO, stdio: 'inherit' });
const kids = [openfilm, server].filter(Boolean);
// Windows: kill() only reaches cmd.exe or the direct child, taskkill /T takes what it started (vite, OpenFilm Studio)
const kill = (k) => {
  if (k.exitCode !== null || k.signalCode !== null) return;
  if (WIN) spawnSync('taskkill', ['/pid', String(k.pid), '/T', '/F'], { stdio: 'ignore' });
  else k.kill();
};
const stop = () => { kids.forEach(kill); process.exit(); };  // process.exit() keeps process.exitCode
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
server.on('exit', (code) => { if (code) console.error(`le studio s'est arrêté (code ${code})`); process.exitCode = code ?? 1; stop(); });
openfilm?.on('exit', (code) => { if (code) console.error(`OpenFilm s'est arrêté (code ${code}) : l'éditeur est indisponible`); });

console.log(`Studio TikTok : ${url}`);
if (!process.env.STUDIO_NO_BROWSER) {
  setTimeout(() => spawn(WIN ? 'cmd' : process.platform === 'darwin' ? 'open' : 'xdg-open', WIN ? ['/c', 'start', '', url] : [url], { stdio: 'ignore', detached: true }).unref(), 1500);
}
