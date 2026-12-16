// pnpm doctor: checks everything the studio needs on this computer and says, in French, what to do about each problem.
// It only looks; nothing is installed or changed (Installer.cmd / pnpm setup do that).
import { spawnSync } from 'node:child_process';
import { existsSync, readdirSync, statfsSync } from 'node:fs';
import { join } from 'node:path';
import { ASSETS, DATA, PROJECTS, REPO, TS } from '../app/paths.mjs';
import { readKeys } from '../app/publish.mjs';

const WIN = process.platform === 'win32';
const PY = join(TS, '.venv', WIN ? 'Scripts' : 'bin', WIN ? 'python.exe' : 'python');
const run = (cmd, args, opts = {}) => {
  const r = spawnSync(cmd, args, { encoding: 'utf8', timeout: 30000, shell: WIN && !cmd.includes('\\'), windowsHide: true, ...opts });
  return r.status === 0 ? (r.stdout || '').trim() : null;
};
let bad = 0;
const ok = (what, detail = '') => console.log(`  OK        ${what}${detail ? ` : ${detail}` : ''}`);
const no = (what, fix) => { bad += 1; console.log(`  MANQUE    ${what}\n            → ${fix}`); };
const opt = (what, fix) => console.log(`  facultatif ${what}\n            → ${fix}`);
const head = (t) => console.log(`\n${t}`);

head('Outils');
const nodeMajor = Number(process.versions.node.split('.')[0]);
nodeMajor >= 22 ? ok('Node', process.versions.node) : no(`Node ${process.versions.node} trop ancien (22 ou plus)`, 'Relance Installer.cmd, ou : winget install OpenJS.NodeJS.LTS');
const pnpm = run('pnpm', ['--version']);
pnpm ? ok('pnpm', pnpm) : no('pnpm', 'npm install -g pnpm');
const git = run('git', ['--version']);
git ? ok('Git', git.replace('git version ', '')) : no('Git', 'winget install Git.Git');
const py = run(WIN ? 'python' : 'python3', ['--version']);
py ? ok('Python', py.replace('Python ', '')) : no('Python 3.10 ou plus', 'winget install Python.Python.3.12');
const ff = run('ffmpeg', ['-version']);
ff ? ok('FFmpeg', ff.split('\n')[0].split(' ')[2]) : no('FFmpeg', 'winget install Gyan.FFmpeg (puis rouvre le terminal)');

head('Moteur 3D (Town Story Engine)');
if (!existsSync(TS)) no(`Moteur absent (${TS})`, 'pnpm setup');
else {
  ok('Dossier', TS);
  existsSync(PY) ? ok('Environnement Python du moteur') : no('Environnement Python du moteur', 'pnpm setup');
  const done = (run(WIN ? 'python' : 'python3', [join(REPO, 'engine', 'patching.py')], { timeout: 60000, shell: false }) || '').split(/\r?\n/);
  for (const name of existsSync(join(REPO, 'engine', 'patches')) ? readdirSync(join(REPO, 'engine', 'patches')).sort() : []) {
    done.includes(name) ? ok(`Correctif ${name}`) : no(`Correctif ${name} pas appliqué`, 'pnpm setup');
  }
  const blender = existsSync(PY) && run(PY, ['-c', 'import settings;print(settings.blender_exe(required=False) or "")'], { cwd: TS });
  if (!blender) no('Blender 4.2 ou plus', 'python engine/setup.py --fix  (ou installe Blender depuis blender.org)');
  else ok('Blender', `${(run(blender, ['--version'], { timeout: 60000 }) || '').split('\n')[0].replace('Blender ', '') || '?'} (${blender})`);
}

head('Carte graphique (rendu)');
const gpus = WIN ? (run('powershell', ['-NoProfile', '-Command', '(Get-CimInstance Win32_VideoController).Name']) || '').split(/\r?\n/)
  : (run('sh', ['-c', 'lspci 2>/dev/null | grep -iE "vga|3d"']) || '').split('\n');
const real = gpus.map((g) => g.trim()).filter((g) => g && !/virtual|parsec|remote|basic display|idd|meta/i.test(g));
const strong = real.find((g) => /nvidia|geforce|rtx|radeon rx|radeon pro|arc a|arc b/i.test(g));
if (strong) ok('Carte', `${strong} : le rendu EEVEE de Blender l'utilise d'office`);
else if (real.length) opt(`Seulement ${real.join(', ')}`, 'le rendu marchera mais sera lent (comptez plusieurs fois plus long)');
else no('Aucune carte graphique détectée', 'le rendu EEVEE de Blender a besoin d\'une carte graphique (OpenGL 4.3)');

head('Composants facultatifs (page Connexions)');
if (WIN) {
  const etats = run('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', join(REPO, 'studio', 'setup', 'install.ps1'), '-Etat'], { shell: false, timeout: 120000 });
  for (const c of JSON.parse(etats || '[]').filter((c) => c.niveau !== 'obligatoire')) {
    c.installe ? ok(c.nom) : opt(`${c.nom} absent`, 'Studio › Connexions › Composants › Installer');
  }
}

head('Claude (écrit les scripts et la mise en scène)');
const st = run('claude', ['auth', 'status']);
if (st === null && !run('claude', ['--version'])) no('Claude Code', 'npm install -g @anthropic-ai/claude-code');
else {
  let logged = false;
  try { logged = JSON.parse(st || '{}').loggedIn; } catch { /* older versions print text */ logged = /logged in/i.test(st || ''); }
  logged ? ok('Claude', 'connecté') : no('Claude pas connecté', 'Studio › Connexions › Claude › Se connecter');
}

head('Connexions (page Connexions du studio)');
const k = existsSync(join(TS, 'keys.env')) ? readKeys(join(TS, 'keys.env')) : null;
if (!k) no('keys.env absent', 'pnpm setup');
else {
  k.POSTIZ_URL && k.POSTIZ_API_KEY ? ok('Postiz (publication, stats)') : opt('Postiz pas connecté', 'Connexions › Postiz');
  k.ELEVENLABS_API_KEY ? ok('ElevenLabs (vraies voix)') : opt('ElevenLabs pas connecté', 'voix gratuites utilisées ; Connexions › ElevenLabs');
  k.YT_REFRESH_TOKEN ? ok('YouTube (commentaires, rétention)') : opt('YouTube pas connecté', 'Connexions › YouTube');
  k.IG_ACCESS_TOKEN ? ok('Instagram (commentaires)') : opt('Instagram pas connecté', 'Connexions › Instagram');
}

head('Dossiers');
existsSync(join(REPO, 'openfilm', 'node_modules')) ? ok('OpenFilm installé') : no('OpenFilm pas installé', 'pnpm setup');
existsSync(join(ASSETS, 'catalogue.json')) ? ok('Banques gratuites', ASSETS) : opt('Banques gratuites absentes', 'python studio/assets/fetch_polyhaven.py (décors avec fenêtres du style ref2)');
ok('Vidéos', PROJECTS);
ok('Données', DATA);
try {
  const fs = statfsSync(existsSync(PROJECTS) ? PROJECTS : REPO);
  const free = (fs.bavail * fs.bsize) / 1e9;
  free > 10 ? ok('Espace disque', `${free.toFixed(0)} Go libres`) : no(`${free.toFixed(1)} Go libres`, 'il faut au moins 10 Go (rendus)');
} catch { /* statfs not available: skip */ }

console.log(bad ? `\n${bad} problème(s) à régler, voir les flèches ci-dessus.` : '\nTout est prêt. Lance « Studio TikTok.cmd » ou : pnpm dev');
process.exit(bad ? 1 : 0);
