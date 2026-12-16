// Where the studio keeps what is not in the repo: the same rules as studio/pipeline/paths.py (read that one for the why).
import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { readKeys } from './publish.mjs';

export const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const HOME = homedir();
const env = process.env;
const BASE = env.STUDIO_DATA || (process.platform === 'win32'
  ? join(env.LOCALAPPDATA || join(HOME, 'AppData', 'Local'), 'StudioTikTok')
  : join(env.XDG_DATA_HOME || join(HOME, '.local', 'share'), 'studio-tiktok'));
// this computer's settings (Connexions page): always at the default place, since it can move the data folder
export const SETTINGS = join(BASE, 'reglages.env');
export const DATA = env.STUDIO_DATA || readKeys(SETTINGS).STUDIO_DATA || BASE;
const place = (name, key) => {
  if (env[key]) return env[key];
  const here = join(DATA, name), old = join(HOME, 'Documents', name);
  return !existsSync(here) && existsSync(old) ? old : here;
};
export const TS = place('town-story-engine', 'TOWN_STORY_DIR');
export const ASSETS = place('assets-libres', 'STUDIO_ASSETS');
export const PROJECTS = resolve(env.STUDIO_PROJECTS || join(REPO, 'projets'));  // resolved: inside() compares paths as text
Object.assign(env, { TOWN_STORY_DIR: TS, STUDIO_ASSETS: ASSETS });  // the pipeline and the engine it starts see the same
