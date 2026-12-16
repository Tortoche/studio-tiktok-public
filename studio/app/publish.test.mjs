// node studio/app/publish.test.mjs: the Postiz payloads, and a whole publish against a fake local Postiz (no real server).
import assert from 'node:assert/strict';
import { mkdtempSync, utimesSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { configured, postBody, postStats, publish, qcBlock, readKeys } from './publish.mjs';

const tmp = mkdtempSync(join(tmpdir(), 'publish-'));
writeFileSync(join(tmp, 'keys.env'), '# comment\nPOSTIZ_URL = "http://x/api/public/v1"\nPOSTIZ_API_KEY=abc\n');
assert.equal(readKeys(join(tmp, 'keys.env')).POSTIZ_API_KEY, 'abc');
assert.equal(configured(readKeys(join(tmp, 'none.env'))), false);

const accounts = [{ id: 't1', identifier: 'tiktok' }, { id: 'i1', identifier: 'instagram' }, { id: 'y1', identifier: 'youtube' }];
const media = { video: { id: 'v', path: 'https://u/v.mp4' }, thumb: { id: 'm', path: 'https://u/m.jpg' } };
const now = postBody({ accounts, text: 'Texte #fyp', title: 'Il ment', when: null, media });
assert.equal(now.type, 'now');
assert.equal(now.posts.length, 3);
assert.equal(now.posts[0].settings.content_posting_method, 'DIRECT_POST');
assert.equal(now.posts[1].settings.post_type, 'post');
assert.deepEqual(now.posts[2].settings.thumbnail, media.thumb);
assert.equal(now.posts[2].value[0].image[0].thumbnailTimestamp, undefined);
const later = new Date(Date.now() + 86400e3).toISOString();
assert.equal(postBody({ accounts, text: 'a', title: 'b', when: later, media }).type, 'schedule');
assert.throws(() => postBody({ accounts: [], text: 'a', title: 'b', when: null, media }), /plateforme/);
assert.throws(() => postBody({ accounts, text: 'a', title: 'b', when: '2001-01-01T00:00', media }), /passée/);

// a fake Postiz: records what it gets
const got = [];
const fake = createServer((req, res) => {
  let size = 0;
  req.on('data', (d) => { size += d.length; });
  req.on('end', () => {
    got.push({ method: req.method, url: req.url, auth: req.headers.authorization, size });
    res.setHeader('content-type', 'application/json');
    if (req.url.endsWith('/integrations')) return res.end(JSON.stringify([{ id: 't1', identifier: 'tiktok', name: 'tt' }, { id: 'y1', identifier: 'youtube', name: 'yt' }, { id: 'x1', identifier: 'x' }]));
    if (req.url.endsWith('/upload')) return res.end(JSON.stringify({ id: `u${got.length}`, path: `https://u/${got.length}` }));
    if (req.url.endsWith('/posts')) return res.end(JSON.stringify([{ postId: 'p1', integration: 't1' }, { postId: 'p2', integration: 'y1' }]));
    if (req.url.includes('/analytics/post/p1?date=30')) return res.end(JSON.stringify([
      { label: 'Likes', data: [{ total: '3', date: '2026-12-14' }, { total: '5', date: '2026-12-15' }], aggregation: 'sum' },
      { label: 'Views', data: [{ total: '120', date: '2026-12-15' }], total: 140 },
      { label: 'Followers', data: [{ total: '10' }, { total: '12' }], aggregation: 'latest' }]));
    res.statusCode = 404; res.end('{}');
  });
});
await new Promise((ok) => fake.listen(0, '127.0.0.1', ok));
const dir = mkdtempSync(join(tmpdir(), 'video-'));
writeFileSync(join(dir, 'export.mp4'), Buffer.alloc(1000));
writeFileSync(join(dir, 'miniature.jpg'), Buffer.alloc(100));
const keys = { POSTIZ_URL: `http://127.0.0.1:${fake.address().port}/api/public/v1/`, POSTIZ_API_KEY: 'secret' };
const r = await publish(keys, { dir, accountIds: ['t1', 'y1'], text: 'Texte', title: 'Titre', when: null });
assert.deepEqual(got.map((g) => `${g.method} ${g.url}`), ['GET /api/public/v1/integrations', 'POST /api/public/v1/upload', 'POST /api/public/v1/upload', 'POST /api/public/v1/posts']);
assert.ok(got.every((g) => g.auth === 'secret'));
assert.ok(got[1].size > 1000);  // the video went up
assert.deepEqual(r.platforms, ['TikTok', 'YouTube']);
await assert.rejects(publish(keys, { dir, accountIds: ['gone'], text: 'a', title: 'b', when: null }));
writeFileSync(join(dir, 'export.16x9.mp4'), Buffer.alloc(5000));  // a version: its own file goes up
got.length = 0;
await publish(keys, { dir, file: 'export.16x9.mp4', accountIds: ['t1'], text: 'Texte', title: 'Titre', when: null });
assert.ok(got[1].size > 5000 && got.length === 3, got);
assert.deepEqual(await postStats(keys, 'p1'), { Likes: 8, Views: 140, Followers: 12 });
fake.close();
// quality control: a red or out-of-date report blocks, no report (older video) does not
const q = mkdtempSync(join(tmpdir(), 'qc-'));
writeFileSync(join(q, 'export.mp4'), 'x');
assert.equal(qcBlock(q), null);
const report = (text, age) => { writeFileSync(join(q, 'qc.json'), text); const t = new Date(Date.now() + age * 1000); utimesSync(join(q, 'qc.json'), t, t); };
report('{"ok":true,"rouges":0}', 60);
assert.equal(qcBlock(q), null);
report('{"ok":false,"rouges":2}', 60);
assert.match(qcBlock(q), /2 point/);
report('{', 60);
assert.match(qcBlock(q), /rouge/);
report('{"ok":true}', -60);
assert.match(qcBlock(q), /changé/);

console.log('ok');
