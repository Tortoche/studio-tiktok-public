// node studio/app/social.test.mjs: YouTube and Instagram readers against a fake local API, and the audience vote count.
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { contextLine, instagram, instagramReply, options, tally, youtube, youtubeReply } from './social.mjs';

// the audience's choice
assert.deepEqual(options('Il hésite. Écris « je prends » ou « je reste » en commentaire !'), ['je prends', 'je reste']);
assert.deepEqual(options('Et toi ? Écris porte rouge ou porte bleue.'), ['porte rouge', 'porte bleue']);
assert.deepEqual(options('Fin.'), []);
const cs = ['Je PRENDS !!', 'je prends évidemment', 'je reste', 'lol', 'Je prends'].map((text) => ({ text }));
const t = tally(cs, ['je prends', 'je reste']);
assert.deepEqual(t.choices, [{ choice: 'je prends', n: 3 }, { choice: 'je reste', n: 1 }]);
assert.equal(t.other, 1);
assert.equal(contextLine('Épisode 2', t), '- Après « Épisode 2 » (5 commentaires) : je prends 75 % (3), je reste 25 % (1)');
assert.deepEqual(tally(['oui', 'Oui !', 'non', 'un long commentaire qui parle de tout'].map((text) => ({ text })), []).choices, [{ choice: 'oui', n: 2 }]);

// a fake Google + Meta
const got = [];
const fake = createServer((req, res) => {
  let body = '';
  req.on('data', (d) => { body += d; });
  req.on('end', () => {
    got.push(`${req.method} ${req.url.split('?')[0]}`);
    res.setHeader('content-type', 'application/json');
    const u = req.url;
    const out = u.startsWith('/token') ? { access_token: body.includes('refresh_token=r') ? 'tok' : 'bad' }
      : u.startsWith('/yt/channels') ? { items: [{ contentDetails: { relatedPlaylists: { uploads: 'UU1' } } }] }
      : u.startsWith('/yt/playlistItems') ? { items: [{ snippet: { title: 'Autre', resourceId: { videoId: 'x' } } }, { snippet: { title: 'IL MENT, TOUT LE MONDE TOMBE', resourceId: { videoId: 'v42' } } }] }
      : u.startsWith('/yt/commentThreads') ? { items: [{ id: 'c1', snippet: { totalReplyCount: 0, topLevelComment: { snippet: { authorDisplayName: 'a', textDisplay: 'je prends', likeCount: 3, publishedAt: '2026-12-15' } } } }] }
      : u.startsWith('/yt/comments') ? { id: 'r1', body: JSON.parse(body) }
      : u.includes('dimensions=elapsedVideoTimeRatio') ? { rows: [[0.01, 1.2], [0.5, 0.6], [1, 0.3]] }
      : u.startsWith('/an/reports') ? { rows: [[38, 62.5, 1200]] }
      : u.startsWith('/ig/17/media') ? { data: [{ id: 'm9', caption: 'Dans cette ville, chaque fois… #roblox' }] }
      : u.startsWith('/ig/m9/comments') ? { data: [{ id: 'k1', text: 'je reste', username: 'b', like_count: 1 }] }
      : u.startsWith('/ig/m9/insights') ? { data: [{ name: 'ig_reels_avg_watch_time', values: [{ value: 9000 }] }, { name: 'views', values: [{ value: 800 }] }] }
      : u.startsWith('/ig/k1/replies') ? { id: 'rr' } : null;
    if (!out) { res.statusCode = 404; return res.end('{}'); }
    if (u.startsWith('/yt') || u.startsWith('/an')) assert.equal(req.headers.authorization, 'Bearer tok');
    if (u.startsWith('/ig')) assert.ok(u.includes('access_token=igt'));
    res.end(JSON.stringify(out));
  });
});
await new Promise((ok) => fake.listen(0, '127.0.0.1', ok));
const h = `http://127.0.0.1:${fake.address().port}`;
const B = { oauth: `${h}/token`, youtube: `${h}/yt`, analytics: `${h}/an`, graph: `${h}/ig` };
const K = { YT_CLIENT_ID: 'c', YT_CLIENT_SECRET: 's', YT_REFRESH_TOKEN: 'r', IG_USER_ID: '17', IG_ACCESS_TOKEN: 'igt' };

const y = await youtube(K, { title: 'IL MENT, TOUT LE MONDE TOMBE' }, B);
assert.equal(y.id, 'v42');
assert.equal(y.comments[0].text, 'je prends');
assert.equal(y.avgSeconds, 38);
assert.deepEqual(y.retention[1], [0.5, 0.6]);
assert.equal((await youtube(K, { title: 'introuvable' }, B)).found, false);
const reply = await youtubeReply(K, 'c1', 'Merci !', B);
assert.deepEqual(reply.body.snippet, { parentId: 'c1', textOriginal: 'Merci !' });

const i = await instagram(K, { text: 'Dans cette ville, chaque fois… #roblox' }, B);
assert.equal(i.id, 'm9');
assert.equal(i.avgSeconds, 9);
assert.equal(i.comments[0].text, 'je reste');
await instagramReply(K, 'k1', 'Merci', B);
assert.ok(got.includes('POST /ig/k1/replies'));
fake.close();
console.log('ok');
