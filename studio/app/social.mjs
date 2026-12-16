// Comments and retention from the platforms' own APIs (Postiz gives only counts).
// Keys live only in Town Story Engine's keys.env, never in this repo:
//   YouTube (Google Cloud): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
//     scopes youtube.force-ssl (read and reply to comments) and yt-analytics.readonly (retention)
//   Instagram (Meta, professional account): IG_USER_ID, IG_ACCESS_TOKEN (long-lived)
//   TikTok: comments need a Business account and TikTok's business API, not wired here.
export const BASES = {
  oauth: 'https://oauth2.googleapis.com/token',
  youtube: 'https://www.googleapis.com/youtube/v3',
  analytics: 'https://youtubeanalytics.googleapis.com/v2',
  graph: 'https://graph.facebook.com/v21.0',
};

export const hasYouTube = (k) => Boolean(k.YT_CLIENT_ID && k.YT_CLIENT_SECRET && k.YT_REFRESH_TOKEN);
export const hasInstagram = (k) => Boolean(k.IG_USER_ID && k.IG_ACCESS_TOKEN);

async function json(url, init, who) {
  const r = await fetch(url, init);
  const t = await r.text();
  if (!r.ok) throw new Error(`${who} : erreur ${r.status}${t ? ` (${t.slice(0, 200)})` : ''}`);
  return t ? JSON.parse(t) : {};
}

// ---------------------------------------------------------------- YouTube
async function ytToken(k, b) {
  const body = new URLSearchParams({ client_id: k.YT_CLIENT_ID, client_secret: k.YT_CLIENT_SECRET, refresh_token: k.YT_REFRESH_TOKEN, grant_type: 'refresh_token' });
  return (await json(b.oauth, { method: 'POST', body }, 'Google')).access_token;
}
const yt = (b, tok, path, init = {}) => json(`${b.youtube}${path}`, { ...init, headers: { Authorization: `Bearer ${tok}`, ...(init.headers || {}) } }, 'YouTube');

const same = (a, b) => norm(a) === norm(b) || norm(a).startsWith(norm(b).slice(0, 40));

/** The channel's video whose title matches the one we published (latest 50 uploads) */
async function ytFind(b, tok, title) {
  const ch = await yt(b, tok, '/channels?part=contentDetails&mine=true');
  const up = ch.items?.[0]?.contentDetails?.relatedPlaylists?.uploads;
  if (!up) throw new Error('YouTube : aucune chaîne sur ce compte.');
  const list = await yt(b, tok, `/playlistItems?part=snippet&maxResults=50&playlistId=${encodeURIComponent(up)}`);
  const hit = (list.items || []).find((i) => same(i.snippet.title, title));
  return hit?.snippet?.resourceId?.videoId || null;
}

export async function youtube(k, { title, id, since }, b = BASES) {
  const tok = await ytToken(k, b);
  const videoId = id || await ytFind(b, tok, title);
  if (!videoId) return { found: false };
  const th = await yt(b, tok, `/commentThreads?part=snippet&maxResults=100&order=relevance&textFormat=plainText&videoId=${videoId}`);
  const comments = (th.items || []).map((t) => { const s = t.snippet.topLevelComment.snippet;
    return { id: t.id, author: s.authorDisplayName, text: s.textDisplay, likes: s.likeCount || 0, at: s.publishedAt, replies: t.snippet.totalReplyCount || 0 }; });
  const range = `ids=channel==MINE&startDate=${(since || '2020-01-01').slice(0, 10)}&endDate=${new Date().toISOString().slice(0, 10)}&filters=video==${videoId}`;
  const auth = { headers: { Authorization: `Bearer ${tok}` } };
  const a = await json(`${b.analytics}/reports?${range}&metrics=averageViewDuration,averageViewPercentage,views`, auth, 'YouTube Analytics');
  const r = await json(`${b.analytics}/reports?${range}&metrics=audienceWatchRatio&dimensions=elapsedVideoTimeRatio`, auth, 'YouTube Analytics');
  const [avg, pct, views] = a.rows?.[0] || [];
  return { found: true, id: videoId, comments, avgSeconds: avg ?? null, avgPercent: pct ?? null, views: views ?? null,
    retention: (r.rows || []).map(([x, y]) => [x, y]) };
}

/** The channel this sign-in reaches (the Connexions page's test) */
export async function youtubeChannel(k, b = BASES) {
  const ch = await yt(b, await ytToken(k, b), '/channels?part=snippet&mine=true');
  return ch.items?.[0]?.snippet?.title || null;
}

/** The Instagram account this token reaches (the Connexions page's test) */
export const instagramAccount = async (k, b = BASES) => (await ig(k, b, `/${encodeURIComponent(k.IG_USER_ID)}?fields=username`)).username || null;

export const youtubeReply = async (k, commentId, text, b = BASES) => yt(b, await ytToken(k, b), '/comments?part=snippet',
  { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ snippet: { parentId: commentId, textOriginal: text } }) });

// ---------------------------------------------------------------- Instagram
const ig = (k, b, path, init) => json(`${b.graph}${path}${path.includes('?') ? '&' : '?'}access_token=${encodeURIComponent(k.IG_ACCESS_TOKEN)}`, init, 'Instagram');

export async function instagram(k, { text, id }, b = BASES) {
  let mediaId = id;
  if (!mediaId) {
    const media = await ig(k, b, `/${k.IG_USER_ID}/media?fields=id,caption,media_product_type&limit=50`);
    mediaId = (media.data || []).find((m) => m.caption && same(m.caption, text))?.id;
  }
  if (!mediaId) return { found: false };
  const c = await ig(k, b, `/${mediaId}/comments?fields=id,text,username,timestamp,like_count&limit=100`);
  const ins = await ig(k, b, `/${mediaId}/insights?metric=ig_reels_avg_watch_time,views,reach`).catch(() => ({ data: [] }));
  const val = (n) => ins.data?.find((d) => d.name === n)?.values?.[0]?.value ?? null;
  const avgMs = val('ig_reels_avg_watch_time');
  return { found: true, id: mediaId, avgSeconds: avgMs == null ? null : avgMs / 1000, views: val('views'), retention: [],
    comments: (c.data || []).map((x) => ({ id: x.id, author: x.username, text: x.text, likes: x.like_count || 0, at: x.timestamp, replies: 0 })) };
}

export const instagramReply = (k, commentId, text, b = BASES) =>
  ig(k, b, `/${commentId}/replies?message=${encodeURIComponent(text)}`, { method: 'POST' });

// ---------------------------------------------------------------- the audience's choice
export const norm = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();

/** The options an episode's ending offers: « A » ou « B », or "écris A ou B" */
export function options(script) {
  const end = String(script || '').split(/(?<=[.!?])\s+/).slice(-3).join(' ');
  const quoted = [...end.matchAll(/[«"“]\s*([^»"”]{1,40}?)\s*[»"”]/g)].map((m) => m[1]);
  if (quoted.length >= 2) return quoted;
  const m = end.match(/(?:[ée]cris|tape|commente|r[ée]ponds)\s+(.{1,60}?)\s+ou\s+(.{1,60}?)(?:[.!?,]|$)/i);
  return m ? [m[1], m[2]] : [];
}

/** How many comments chose each option; without options, the most repeated short comments */
export function tally(comments, opts) {
  if (opts.length) {
    const counts = opts.map((o) => ({ choice: o, n: 0 }));
    let other = 0;
    for (const c of comments) {
      const t = ` ${norm(c.text)} `;
      const hit = counts.find((o) => t.includes(` ${norm(o.choice)} `));
      if (hit) hit.n += 1; else other += 1;
    }
    return { choices: counts.sort((a, b) => b.n - a.n), other, total: comments.length };
  }
  const by = new Map();
  for (const c of comments) { const t = norm(c.text); if (t && t.split(' ').length <= 4) by.set(t, (by.get(t) || 0) + 1); }
  const choices = [...by].map(([choice, n]) => ({ choice, n })).filter((x) => x.n > 1).sort((a, b) => b.n - a.n).slice(0, 5);
  return { choices, other: comments.length - choices.reduce((s, x) => s + x.n, 0), total: comments.length };
}

/** The line added to the series context, read by the next episode */
export function contextLine(episode, t) {
  const voted = t.choices.reduce((s, x) => s + x.n, 0) || 1;
  return `- Après « ${episode} » (${t.total} commentaires) : ${t.choices.map((c) => `${c.choice} ${Math.round((100 * c.n) / voted)} % (${c.n})`).join(', ')}`;
}
