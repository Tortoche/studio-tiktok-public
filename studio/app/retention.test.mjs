// node studio/app/retention.test.mjs: drops in a fake retention curve, tied to their scene and sentence, and the retouch text.
import assert from 'node:assert/strict';
import { advice, drops, phraseAt, retouches, sceneAt, vttWords } from './retention.mjs';

// a gentle slope (1.0 to 0.7 over the video) with one cliff between 30 % and 35 % of a 20 s video
const curve = Array.from({ length: 21 }, (_, i) => { const x = i / 20; return [x, +(1 - 0.15 * x - (x >= 0.35 ? 0.15 : 0)).toFixed(4)]; });
const d = drops(curve, 20);
assert.equal(d.length, 1);
assert.equal(d[0].kind, 'chute');
assert.equal(d[0].at, 6);
assert.equal(d[0].until, 7);
assert.ok(d[0].fall > 0.15 && d[0].fall < 0.17);

// a smooth decline has no drop; under the floor it shows once, as « seuil »
assert.deepEqual(drops(Array.from({ length: 11 }, (_, i) => [i / 10, 1 - 0.05 * i]), 10), []);
const low = drops(Array.from({ length: 11 }, (_, i) => [i / 10, 1 - 0.07 * i]), 10);
assert.deepEqual(low.map((x) => [x.kind, x.at]), [['seuil', 8]]);
assert.deepEqual(drops([], 10), []);
assert.deepEqual(drops(curve, 0), []);

// scenes and sentences
const scenes = [{ n: 1, place: 'school_front', at: 0, length: 3 }, { n: 2, place: 'cafeteria', at: 3, length: 4.5 }, { n: 3, place: 'bedroom', at: 7.5, length: 2 }];
assert.equal(sceneAt(scenes, 0).n, 1);
assert.equal(sceneAt(scenes, 6).n, 2);
assert.equal(sceneAt(scenes, 7.5).n, 3);
assert.equal(sceneAt(scenes, 99).n, 3);
assert.equal(sceneAt([], 1), null);

const script = 'Dans cette ville, tout le monde tombe. Mais moi, je reste debout. Et Jax tombe encore.';
const vtt = `WEBVTT\n\n${script.replace(/[.,]/g, '').split(' ').map((w, i) => `w${i + 1}\n00:00:${String(i).padStart(2, '0')}.000 --> 00:00:${String(i).padStart(2, '0')}.900 line:58%\n${w}\n`).join('\n')}`;
const words = vttWords(vtt);
assert.equal(words.length, 16);
assert.deepEqual(words[2], { start: 2, end: 2.9, text: 'ville' });
assert.equal(phraseAt(script, words, 1), 'Dans cette ville, tout le monde tombe.');
assert.equal(phraseAt(script, words, 8.5), 'Mais moi, je reste debout.');
assert.equal(phraseAt(script, words, 50), 'Et Jax tombe encore.');
assert.equal(phraseAt(script, [], 3), '');

// the retouch says where, why, and what to change
const r = retouches(curve, { duration: 20, scenes, script, vtt });
assert.equal(r[0].scene, 2);
assert.equal(r[0].place, 'cafeteria');
assert.equal(r[0].phrase, 'Dans cette ville, tout le monde tombe.');
assert.match(r[0].prompt, /^Le public décroche \(−16 points\) pendant « Dans cette ville, tout le monde tombe »\. Retouche : coupe plus tôt : la scène dure 4,5 s/);
assert.match(advice({ at: 1, fall: 0.2, kind: 'chute' }, scenes[0], ''), /dès la première image/);
assert.match(advice({ at: 9, fall: 0.1, end: 0.38, kind: 'seuil' }, scenes[2], ''), /^La rétention passe sous 38 % vers 9 s\. Retouche : mets une action visible/);
console.log('retention ok');
