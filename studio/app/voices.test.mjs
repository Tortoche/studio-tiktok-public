// node studio/app/voices.test.mjs: ElevenLabs voice search against a fake local API, and the saved choices.
import assert from 'node:assert/strict';
import { mkdtempSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { choose, loadChoices, searchEleven } from './voices.mjs';

const seen = [];
const fake = createServer((req, res) => {
  seen.push({ url: req.url, key: req.headers['xi-api-key'] });
  res.setHeader('content-type', 'application/json');
  if (req.headers['xi-api-key'] !== 'k') { res.statusCode = 401; return res.end('{}'); }
  const all = [
    { voice_id: 'AAAAAAAAAAAAAAAAAAA1', name: 'Léo', labels: { gender: 'male', age: 'young', accent: 'parisian' }, verified_languages: [{ language: 'fr' }], preview_url: 'https://x/1.mp3' },
    { voice_id: 'AAAAAAAAAAAAAAAAAAA2', name: 'Mia', labels: { gender: 'female', age: 'young' }, preview_url: 'javascript:alert(1)' },
    { voice_id: 'AAAAAAAAAAAAAAAAAAA3', name: 'George', labels: { gender: 'male', age: 'old' }, verified_languages: [{ language: 'en' }] },
    { voice_id: 'AAAAAAAAAAAAAAAAAAA4', name: 'sample_clone', labels: {} },
  ];
  const search = new URL(req.url, 'http://x').searchParams.get('search');
  res.end(JSON.stringify({ voices: search === 'personne' ? [] : all }));
});
await new Promise((ok) => fake.listen(0, '127.0.0.1', ok));
process.env.OPENFILM_ELEVENLABS_URL = `http://127.0.0.1:${fake.address().port}`;

const fr = await searchEleven('k', { language: 'fr' });
assert.deepEqual(fr.voices.map((v) => v.name), ['Léo', 'Mia']);      // George is English only; the clone is left out
assert.equal(fr.voices[0].age, 'jeune');
assert.equal(fr.voices[1].preview, null);                             // only http(s) previews are played
assert.deepEqual((await searchEleven('k', { gender: 'm', age: 'old' })).voices.map((v) => v.name), ['George']);
const none = await searchEleven('k', { q: 'personne' });
assert.ok(none.note && none.voices.length);                           // nothing matched: others are offered
assert.ok(seen.every((s) => s.key === 'k'));
await assert.rejects(searchEleven('bad', {}), /Clé ElevenLabs refusée/);
fake.close();

const file = join(mkdtempSync(join(tmpdir(), 'voix-')), 'voix.json');
choose(file, 'red', { provider: 'elevenlabs', voice: 'AAAAAAAAAAAAAAAAAAA1', label: 'Léo' });
choose(file, 'narrateur', { provider: 'edge', voice: 'fr-FR-HenriNeural', label: 'Henri' });
assert.equal(loadChoices(file).red.voice, 'AAAAAAAAAAAAAAAAAAA1');
assert.throws(() => choose(file, 'mia', { provider: 'edge', voice: 'en-US-Fake' }), /inconnue/);
assert.throws(() => choose(file, '../x', { provider: 'edge', voice: 'fr-FR-HenriNeural' }), /inconnu/);
assert.throws(() => choose(file, 'mia', { provider: 'elevenlabs', voice: 'a/b' }), /invalide/);
choose(file, 'red', null);
assert.deepEqual(Object.keys(loadChoices(file)), ['narrateur']);
console.log('ok');
