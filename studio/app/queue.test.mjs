// node studio/app/queue.test.mjs: the waiting list, one video at a time, kept across restarts.
import assert from 'node:assert/strict';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import * as q from './queue.mjs';

const f = join(mkdtempSync(join(tmpdir(), 'file-')), 'file-attente.json');
assert.throws(() => q.add(f, { story: ' ' }), /histoire/);
const a = q.add(f, { story: 'A', mode: 'xx' }), b = q.add(f, { story: 'B', mode: 'long' }), c = q.add(f, { story: 'C' });
assert.equal(a.mode, 'court');
assert.equal(a.qualite, 'normal');
assert.equal(q.add(f, { story: 'D', qualite: 'haute' }).qualite, 'haute');
q.change(f, q.list(f).at(-1).id, 'remove');
for (const [style, kept] of [['perso:mon_style', 'perso:mon_style'], ['ref2', 'ref2'], ['perso:../x', ''], ['autre', '']]) {
  const x = q.add(f, { story: 'S', style });                 // a copied style is kept by its id only
  assert.equal(x.style, kept);
  q.change(f, x.id, 'remove');
}
q.change(f, c.id, 'up');
assert.deepEqual(q.list(f).map((x) => x.story), ['A', 'C', 'B']);
assert.equal(q.next(f, true), null);                         // something else renders: wait
assert.equal(q.next(f, false).story, 'A');
assert.equal(q.next(f, false), null);                        // one at a time
assert.throws(() => q.change(f, a.id, 'remove'), /en cours/);
q.recover(f);                                                // server restarted while A ran
assert.equal(q.list(f)[0].state, 'waiting');
q.next(f, false); q.finish(f, a.id, { state: 'failed', error: 'x' });
assert.equal(q.next(f, false).story, 'C');                   // a failure does not block the rest
q.finish(f, c.id, { state: 'done' });
q.change(f, a.id, 'retry');
assert.equal(q.next(f, false).story, 'A');
q.change(f, b.id, 'remove');
assert.deepEqual(q.list(f).map((x) => x.story), ['A', 'C']);
// big jobs (long, or high quality) wait for the night window, from the start hour until 7:00
const day = new Date(2026, 0, 1, 14), night = new Date(2026, 0, 1, 2);
assert.equal(q.isNight(day, 1), false); assert.equal(q.isNight(night, 1), true); assert.equal(q.isNight(new Date(2026, 0, 1, 0, 30), 1), false);
assert.equal(q.isNight(new Date(2026, 0, 1, 23), 22), true); assert.equal(q.isNight(new Date(2026, 0, 1, 5), 22), true); assert.equal(q.isNight(new Date(2026, 0, 1, 8), 22), false);
const g = join(mkdtempSync(join(tmpdir(), 'nuit-')), 'file-attente.json');
const big = q.add(g, { story: 'Gros', mode: 'long' }), hq = q.add(g, { story: 'HQ', qualite: 'haute' }), small = q.add(g, { story: 'Petit' });
assert.equal(big.nuit, true); assert.equal(hq.nuit, true); assert.equal(small.nuit, false);
assert.equal(q.add(g, { story: 'X', mode: 'long', nuit: false }).nuit, false);
assert.equal(q.next(g, false, day).story, 'Petit');           // the day: the small one goes first
q.finish(g, small.id, { state: 'done' });
q.change(g, q.list(g).at(-1).id, 'remove');
assert.equal(q.next(g, false, day), null);                    // only night jobs left: they wait
q.change(g, hq.id, 'jour');                                  // « Lancer cette nuit » unticked
assert.equal(q.next(g, false, day).story, 'HQ');
q.finish(g, hq.id, { state: 'done' });
assert.equal(q.next(g, false, night, 1).story, 'Gros');
console.log('ok');
