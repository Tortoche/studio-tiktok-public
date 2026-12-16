// A voice for each character: ElevenLabs voices searched with the person's key (keys.env), or free French voices.
// The search is OpenFilm's own (openfilm/plugins/elevenlabs/elevenlabs.mjs, voices()): same endpoint GET /v2/voices,
// same 30-term limit, sample clones left out; adapted to also give accent, age and the preview to listen to, and to
// filter by them. The choices go to projets/voix.json: { <avatar or "narrateur">: { provider, voice, label } }.
import { readFileSync, writeFileSync } from 'node:fs';

const BASE = () => (process.env.OPENFILM_ELEVENLABS_URL || 'https://api.elevenlabs.io').replace(/\/+$/, '');
const SEARCH_TERMS = 30;
const AGES = { young: 'jeune', middle_aged: 'adulte', middle: 'adulte', old: 'âgé' };
const text = (v) => (typeof v === 'string' ? v.trim() : '');
const isSampleVoice = (name) => /^sample[ _-]/i.test(name);  // OpenFilm's mark for a recording's clone

/** The free French voices (Microsoft Edge), what a character speaks with until one is chosen */
export const FREE = [
  { voice: 'fr-FR-RemyMultilingualNeural', label: 'Rémy', gender: 'm', note: 'narrateur' },
  { voice: 'fr-FR-HenriNeural', label: 'Henri', gender: 'm' },
  { voice: 'fr-FR-DeniseNeural', label: 'Denise', gender: 'f' },
  { voice: 'fr-FR-EloiseNeural', label: 'Éloïse', gender: 'f', note: 'jeune' },
  { voice: 'fr-FR-VivienneMultilingualNeural', label: 'Vivienne', gender: 'f' },
  { voice: 'fr-CA-AntoineNeural', label: 'Antoine', gender: 'm', note: 'québécois' },
  { voice: 'fr-CA-SylvieNeural', label: 'Sylvie', gender: 'f', note: 'québécoise' },
  { voice: 'fr-CA-JeanNeural', label: 'Jean', gender: 'm', note: 'québécois' },
  { voice: 'fr-BE-GerardNeural', label: 'Gérard', gender: 'm', note: 'belge' },
  { voice: 'fr-BE-CharlineNeural', label: 'Charline', gender: 'f', note: 'belge' },
  { voice: 'fr-CH-ArianeNeural', label: 'Ariane', gender: 'f', note: 'suisse' },
];

export const loadChoices = (file) => { try { return JSON.parse(readFileSync(file, 'utf8')); } catch { return {}; } };

export function choose(file, who, v) {
  if (!/^[a-z0-9_]{1,40}$/.test(who)) throw new Error('Personnage inconnu.');
  const all = loadChoices(file);
  if (!v) delete all[who];
  else {
    if (!['edge', 'elevenlabs'].includes(v.provider)) throw new Error('Fournisseur inconnu.');
    if (v.provider === 'edge' && !FREE.some((f) => f.voice === v.voice)) throw new Error('Voix gratuite inconnue.');
    if (v.provider === 'elevenlabs' && !/^[A-Za-z0-9]{8,40}$/.test(String(v.voice))) throw new Error('Voix ElevenLabs invalide.');
    all[who] = { provider: v.provider, voice: String(v.voice), label: String(v.label || v.voice).slice(0, 80) };
  }
  writeFileSync(file, JSON.stringify(all, null, 1));
  return all;
}

/**
 * ElevenLabs voices: the account's own and the library's premade ones, searched by words (name, accent, style…),
 * then filtered by gender, age and language. Each: { voiceId, name, gender, age, accent, languages, description, preview }.
 */
export async function searchEleven(key, { q = '', gender = '', age = '', language = '' } = {}) {
  const terms = text(q).split(/[\s\p{P}\p{S}]+/u).filter(Boolean).slice(0, SEARCH_TERMS).join(' ');
  const page = async (search) => {
    const r = await fetch(`${BASE()}/v2/voices?${new URLSearchParams({ page_size: '100', ...(search ? { search } : {}) })}`,
      { headers: { 'xi-api-key': key }, redirect: 'error' });
    if (r.status === 401) throw new Error('Clé ElevenLabs refusée : vérifie ELEVENLABS_API_KEY dans keys.env.');
    if (!r.ok) throw new Error(`ElevenLabs : erreur ${r.status}`);
    const body = await r.json();
    return (Array.isArray(body?.voices) ? body.voices : []).filter((v) => !isSampleVoice(text(v?.name)));
  };
  let found = await page(terms);
  const none = Boolean(terms) && !found.length;
  if (none) found = await page('');
  const g = text(gender).toLowerCase().slice(0, 1), a = text(age).toLowerCase(), l = text(language).toLowerCase();
  const list = found.map((v) => {
    const labels = v.labels && typeof v.labels === 'object' ? v.labels : {};
    const languages = [...new Set([...(Array.isArray(v.verified_languages) ? v.verified_languages.map((x) => text(x?.language)) : []), text(labels.language)].filter(Boolean))];
    const sex = text(labels.gender).toLowerCase();
    const preview = text(v.preview_url);
    return {
      voiceId: text(v.voice_id), rawAge: text(labels.age), name: text(v.name), gender: sex === 'male' ? 'm' : sex === 'female' ? 'f' : null,
      age: AGES[text(labels.age)] || text(labels.age).replace(/_/g, ' ') || null, accent: text(labels.accent) || null, languages,
      description: text(v.description) || [labels.description, labels.use_case].map(text).filter(Boolean).join(', ') || null,
      preview: /^https:\/\//.test(preview) || /^http:\/\/127\.0\.0\.1[:/]/.test(preview) ? preview : null,
    };
  }).filter((v) => v.voiceId
    && (!g || v.gender === g)
    && (!a || text(v.rawAge).toLowerCase().includes(a))
    /* a voice that says nothing of its languages speaks them all (the multilingual model) */
    && (!l || !v.languages.length || v.languages.some((x) => x.toLowerCase().startsWith(l))));
  return { voices: list.slice(0, 60), note: none ? `Aucune voix ne correspond à « ${terms} » : en voici d'autres.` : null };
}

/** Python run with Town Story's venv to make a free voice's sample: argv = voice, text, out.mp3 */
export const FREE_SAMPLE = 'import asyncio,sys,edge_tts\nasyncio.run(edge_tts.Communicate(sys.argv[2], sys.argv[1], rate="+10%").save(sys.argv[3]))';
