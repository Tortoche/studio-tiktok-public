// Stats into retouches: where the audience leaves (YouTube's audienceWatchRatio curve), which scene and which sentence
// were on screen then, and a retouch written in plain words from the retention skill (skills/retention/SKILL.md).

/** Where the curve falls much faster than its average slope, or first goes under `floor`.
 *  points: [[elapsedVideoTimeRatio 0..1, audienceWatchRatio]] ; duration in seconds. */
export function drops(points, duration, { factor = 2.5, minFall = 0.03, floor = 0.4, max = 4 } = {}) {
  const p = (points || []).filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y)).sort((a, b) => a[0] - b[0]);
  if (p.length < 3 || !(duration > 0)) return [];
  const span = p.at(-1)[0] - p[0][0] || 1;
  const mean = Math.max(0, (p[0][1] - p.at(-1)[1]) / span);  // loss per unit of video, on average
  const out = [];
  let cur = null;
  for (let i = 0; i + 1 < p.length; i += 1) {
    const [x0, y0] = p[i], [x1, y1] = p[i + 1];
    const steep = y0 - y1 >= minFall && (y0 - y1) / ((x1 - x0) || 1e-9) > factor * mean;
    if (steep && cur) { cur.to = x1; cur.end = y1; continue; }
    if (cur) { out.push(cur); cur = null; }
    if (steep) cur = { from: x0, to: x1, start: y0, end: y1, kind: 'chute' };
  }
  if (cur) out.push(cur);
  const big = out.sort((a, b) => (b.start - b.end) - (a.start - a.end)).slice(0, max);
  const under = p.findIndex(([, y]) => y < floor);
  if (under > 0 && !big.some((d) => p[under][0] >= d.from && p[under][0] <= d.to)) {
    const [x0, y0] = p[under - 1], [x1, y1] = p[under];
    big.push({ from: x0, to: x1, start: y0, end: y1, kind: 'seuil' });
  }
  return big.map((d) => ({ ...d, at: +(d.from * duration).toFixed(2), until: +(d.to * duration).toFixed(2), fall: +(d.start - d.end).toFixed(3) }))
    .sort((a, b) => a.at - b.at);
}

/** The scene on screen at `t` seconds (scenes.json: n, place, at, length) */
export function sceneAt(scenes, t) {
  const list = scenes || [];
  return list.find((s) => t >= s.at && t < s.at + s.length) || (t >= 0 ? list.at(-1) : list[0]) || null;
}

/** captions.vtt into words with their times */
export function vttWords(vtt) {
  const sec = (s) => s.split(':').reduce((a, v) => a * 60 + Number(v), 0);
  return [...String(vtt || '').matchAll(/(\d+:\d\d:\d\d\.\d+|\d\d:\d\d\.\d+) --> (\S+)[^\n]*\n([^\n]+)/g)]
    .map((m) => ({ start: sec(m[1]), end: sec(m[2]), text: m[3].trim() }));
}

const sentences = (script) => String(script || '').split(/(?<=[.!?…])\s+/).filter(Boolean);

/** The script sentence being said at `t`: the caption word at t, placed in the script by its rank */
export function phraseAt(script, words, t) {
  const list = sentences(script);
  if (!list.length || !words?.length) return '';
  let k = words.findIndex((w) => w.start > t);
  k = k < 0 ? words.length - 1 : Math.max(0, k - 1);
  const counts = list.map((s) => s.split(/\s+/).length);
  const total = counts.reduce((a, b) => a + b, 0);
  // shortcut: rank by proportion, since captions may split words unlike the script; match the text if sentences drift
  let rank = Math.round((k / Math.max(1, words.length - 1)) * (total - 1));
  for (let i = 0; i < list.length; i += 1) { if (rank < counts[i]) return list[i]; rank -= counts[i]; }
  return list.at(-1);
}

/** The retouch, in plain words, for one drop (rules of skills/retention) */
export function advice(d, scene, phrase) {
  const said = phrase ? `pendant « ${phrase.replace(/[.!?…]+$/, '')} »` : `vers ${Math.round(d.at)} s`;
  const fixes = [];
  if (d.at < 2.5) fixes.push("l'action doit être visible dès la première image (quelqu'un court, tombe, explose), sans intro, avec une première coupe avant 2 s");
  if (scene && scene.length > 2.4) fixes.push(`coupe plus tôt : la scène dure ${scene.length.toFixed(1).replace('.', ',')} s, découpe-la en plans de 2,4 s maximum (gros plan, autre angle)`);
  if (phrase && phrase.split(/\s+/).length > 12) fixes.push('la phrase est longue : montre-la en deux plans courts avec une action visible sur chacun');
  fixes.push("mets une action visible et forte à l'écran (une chute, une réaction exagérée) et enlève tout temps mort avant la phrase suivante");
  const why = d.kind === 'seuil' ? `La rétention passe sous ${Math.round(d.end * 100)} %` : `Le public décroche (−${Math.round(d.fall * 100)} points)`;
  return `${why} ${said}. Retouche : ${fixes.slice(0, 2).join(' ; ')}.`;
}

/** Every drop with its scene, its sentence and its retouch */
export function retouches(points, { duration, scenes, script, vtt } = {}) {
  const words = vttWords(vtt);
  return drops(points, duration).map((d) => {
    const scene = sceneAt(scenes, d.at);
    const phrase = phraseAt(script, words, d.at);
    return { ...d, scene: scene?.n ?? null, place: scene?.place ?? null, phrase, prompt: advice(d, scene, phrase) };
  });
}
