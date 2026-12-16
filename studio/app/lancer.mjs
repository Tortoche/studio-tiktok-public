// The desktop shortcut (lancer.vbs runs this hidden): starts the studio if it is not up, waits until it answers, opens an
// app window on it. Stays alive as long as the studio; on failure writes journaux/erreur.txt, which lancer.vbs shows.
import { spawn, spawnSync } from 'node:child_process';
import { closeSync, existsSync, mkdirSync, openSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { DATA } from './paths.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const port = Number(process.env.STUDIO_PORT || 4850);
const url = `http://127.0.0.1:${port}`;
const logs = join(DATA, 'journaux');
const log = join(logs, 'studio.log');

const up = async () => {
  try { return (await (await fetch(url, { signal: AbortSignal.timeout(2000) })).text()).includes('<title>Studio TikTok</title>'); }
  catch { return false; }
};

function openWindow() {
  if (process.env.STUDIO_NO_BROWSER) return;
  const roots = [process.env['ProgramFiles(x86)'], process.env.ProgramFiles, process.env.LOCALAPPDATA].filter(Boolean);
  const app = ['Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe']
    .flatMap((exe) => roots.map((r) => join(r, exe))).find(existsSync);
  // through "start": the browser must not be a child of ours, or stopping the studio would close it
  spawn('cmd', ['/c', 'start', '', ...(app ? [app, `--app=${url}`] : [url])], { stdio: 'ignore', windowsHide: true });
}

function fail(message) {
  mkdirSync(logs, { recursive: true });
  const tail = existsSync(log) ? readFileSync(log, 'utf8').trim().split('\n').slice(-8).join('\n') : '';
  // UTF-16 with BOM: what VBScript reads with its accents
  writeFileSync(join(logs, 'erreur.txt'), `﻿${message}\n\n${tail}\n\nJournal : ${log}`, 'utf16le');
  process.exitCode = 1;
}

async function main() {
  if (await up()) return openWindow();
  mkdirSync(logs, { recursive: true });
  const fd = openSync(log, 'w');
  const dev = spawn(process.execPath, [join(HERE, 'dev.mjs')], { stdio: ['ignore', fd, fd], windowsHide: true,
    env: { ...process.env, STUDIO_NO_BROWSER: '1' } });
  closeSync(fd);
  let over = false;
  const end = new Promise((done) => dev.on('exit', (code) => { over = true; done(code); }));
  const limit = Date.now() + Number(process.env.STUDIO_START_TIMEOUT || 60000);
  let ready = false;
  while (!(ready = await up()) && !over && Date.now() < limit) await new Promise((r) => setTimeout(r, 500));
  if (!ready) {
    if (!over) spawnSync('taskkill', ['/pid', String(dev.pid), '/T', '/F'], { stdio: 'ignore' });
    return fail("Le Studio TikTok n'a pas démarré.");
  }
  openWindow();
  const code = await end;
  // two clicks at once: ours lost the port, the other one is serving
  if (code && !(await up())) fail(`Le Studio TikTok s'est arrêté (code ${code}).`);
}

await main().catch((e) => fail(`Le Studio TikTok n'a pas démarré : ${e.message}`));
