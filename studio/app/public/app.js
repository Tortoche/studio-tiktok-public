// Studio TikTok home: Nouvelle vidéo, Bibliothèque (videos, series with their context), Personnages, and the generation
// screen of each job. Plain DOM, no build: served by studio/app/server.mjs.
const $ = (s, el = document) => el.querySelector(s);
const view = $('#view');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const api = async (path, body) => {
  const r = await fetch(path, body ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) } : {});
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
};
/** a dropped file to the studio, as raw bytes (the header says it comes from this page) */
const upload = async (path, file, params = {}) => {
  const q = new URLSearchParams({ ...params, file: file.name });
  const r = await fetch(`${path}?${q}`, { method: 'POST', headers: { 'x-studio': '1' }, body: file });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
};
const time = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;

// ---------------------------------------------------------------- characters
// The 33 characters as cast_lineup.jpg draws them: 9 a row, alphabetical from the right.
// shortcut: a character made later is not in that picture and shows a plain tile, until the picture is crops per character.
const LINEUP = ['ben', 'dad', 'dad_rain', 'dex', 'doctor', 'doctor_suit', 'fogg', 'gary', 'grandma', 'holly', 'ivy', 'jax', 'kai',
  'lily', 'lunchlady', 'mayor', 'mia', 'milo', 'mom', 'mrsclaus', 'nora', 'pip', 'pizza_guy', 'principal', 'red', 'remy', 'rosa',
  'santa', 'skye', 'teacher', 'tess', 'theo', 'zoe'];
const NAMES = { ben: 'Ben', dad: 'Papa', dad_rain: 'Papa (pluie)', dex: 'Dex', doctor: 'Docteur', doctor_suit: 'Astronaute', fogg: 'Fogg',
  gary: 'Gary', grandma: 'Mamie', holly: 'Holly', ivy: 'Ivy', jax: 'Jax', kai: 'Kai', lily: 'Lily', lunchlady: 'Dame de cantine',
  mayor: 'Maire', mia: 'Mia', milo: 'Milo', mom: 'Maman', mrsclaus: 'Mère Noël', nora: 'Nora', pip: 'Lutin', pizza_guy: 'Livreur',
  principal: 'Directeur', red: 'Léo (héros)', remy: 'Rémy', rosa: 'Rosa', santa: 'Père Noël', skye: 'Skye', teacher: 'Prof',
  tess: 'Tess', theo: 'Théo', zoe: 'Zoé' };
const label = (n) => NAMES[n] || n;
const PLACES = { school_front: "Devant l'école", school_hall: 'Couloir', cafeteria: 'Cantine', bedroom: 'Chambre', driveway: 'Allée' };
const place = (p) => PLACES[p] || p.replace(/_/g, ' ');
function who(name, width) {
  const i = LINEUP.indexOf(name);
  const s = width / 120;
  if (i < 0) return `<div class="who" style="width:${width}px;height:${Math.round(235 * s)}px;display:grid;place-items:center;font-weight:650;font-size:${Math.round(width / 3)}px;color:#888">${esc(name[0].toUpperCase())}</div>`;
  const x = 1107 - 127 * (i % 9) - 60;
  const y = 30 + 272 * Math.floor(i / 9);
  return `<div class="who" role="img" aria-label="${esc(label(name))}" style="width:${width}px;height:${Math.round(235 * s)}px;background-image:url(/ts/assets/cast_lineup.jpg);background-size:${1200 * s}px auto;background-position:${-x * s}px ${-y * s}px"></div>`;
}

let castCache;
const getCast = async () => (castCache ||= await api('/api/cast'));

// ---------------------------------------------------------------- jobs (rail)
const watched = new Map();
async function railJobs() {
  const jobs = await api('/api/jobs').catch(() => []);
  $('#rail-jobs').innerHTML = jobs.filter((j) => j.state === 'running').map((j) => {
    const done = j.steps.filter((s) => s.state === 'done').length;
    return `<a class="rail-job" href="#tache/${j.id}"><b>${esc(j.name || 'Personnage')}</b>${esc(j.steps.find((s) => s.state === 'running')?.label || '')}
      <div class="bar"><i style="width:${(done / j.steps.length) * 100}%"></i></div></a>`;
  }).join('');
}
setInterval(railJobs, 4000);

// ---------------------------------------------------------------- Nouvelle vidéo
async function pageNew(params) {
  view.innerHTML = `
  <header class="head"><h1>Nouvelle vidéo</h1><p class="sub">Écris l'histoire et choisis qui joue. Le studio fait le reste : script, voix, mise en scène, rendu, montage.</p></header>
  <section class="panel home-status" id="home-status" aria-live="polite"><p class="sub">Sauvegarde et usage…</p></section>
  <div class="notice" id="claude-off" hidden>Claude n'est pas connecté sur ce PC : la génération ne peut pas démarrer. <a href="#connexions">Se connecter</a></div>
  <form class="compose" id="f">
    <section class="panel">
      <label class="field"><span>Titre <em>facultatif</em></span><input name="title" maxlength="60" placeholder="Le menteur qui tombe"></label>
      <label class="field"><span>Histoire</span><textarea name="story" rows="8" required placeholder="Dans cette ville, chaque fois que quelqu'un ment, il tombe par terre…"></textarea></label>
      <div class="field"><span>Accroche <em id="hook-now">le studio l'écrit</em></span>
        <div class="row"><button type="button" class="ghost" id="hooks-go">Proposer 3 accroches</button><button type="button" class="link" id="hook-clear" hidden>revenir à l'automatique</button></div>
        <div class="hooks" id="hooks" aria-live="polite"></div></div>
      <div class="field"><span>Durée</span>
        <div class="seg" role="radiogroup" aria-label="Durée">
          <label><input type="radio" name="mode" value="court" checked><b>Court</b><small>61 à 90 s</small></label>
          <label><input type="radio" name="mode" value="moyen"><b>Moyen</b><small>91 s à 3 min</small></label>
          <label><input type="radio" name="mode" value="long"><b>Long</b><small>3 à 8 min</small></label>
        </div></div>
      <div class="field"><span>Style</span>
        <div class="seg wrap" role="radiogroup" aria-label="Style" id="looks">
          <label><input type="radio" name="look" value="roblox" checked><b>Roblox classique</b></label>
          <label><input type="radio" name="look" value="cartoon"><b>Cartoon 3D</b><small>grands yeux, contours</small></label>
          <label><input type="radio" name="look" value="ref2"><b>Référence 2</b><small>rythme serré, interface de jeu</small></label>
        </div>
        <div class="row"><button type="button" class="ghost" id="copy-style">Copier un style…</button><a class="link" href="#styles">Mes styles</a></div></div>
      <div class="field"><span>Qualité du rendu</span>
        <div class="seg" role="radiogroup" aria-label="Qualité du rendu">
          <label><input type="radio" name="qualite" value="brouillon"><b>Brouillon</b><small>plus rapide</small></label>
          <label><input type="radio" name="qualite" value="normal" checked><b>Normal</b></label>
          <label><input type="radio" name="qualite" value="haute"><b>Haute qualité</b><small>environ 2,5 fois plus lent</small></label>
        </div></div>
      <div class="field"><span>Type</span>
        <div class="seg" role="radiogroup" aria-label="Type">
          <label><input type="radio" name="kind" value="seule" checked><b>Vidéo seule</b></label>
          <label><input type="radio" name="kind" value="serie"><b>Épisode d'une série</b></label>
        </div>
        <div class="series-pick" hidden><select name="series" aria-label="Série"></select><button type="button" class="ghost" id="new-series">Nouvelle série</button></div>
      </div>
    </section>
    <section class="panel">
      <div class="field"><span>Inspiration <em>facultatif · jamais mise dans la vidéo</em></span>
        <label class="drop" id="insp-drop"><input type="file" id="insp-file" accept="video/*,audio/*,image/png,image/jpeg,image/webp" hidden>
          <b>Dépose une vidéo, un son ou une image que tu aimes</b><small>Le studio mesure son rythme (coupes, plans), ses couleurs et son volume.</small></label>
        <div class="row"><input id="insp-url" type="url" placeholder="… ou colle un lien TikTok, Instagram, YouTube" aria-label="Lien d'inspiration"><button type="button" class="ghost" id="insp-link">Ajouter</button></div>
        <div id="insp-out" class="sub" aria-live="polite"></div></div>
      <label class="check"><input type="checkbox" name="search" checked> Chercher seul des images et des sons libres pour les références (Wikimedia Commons, Freesound)</label>
    </section>
    <section class="panel">
      <div class="field"><span>Personnages <em id="count">le studio choisit</em></span></div>
      <div class="cast-pick" id="pick"></div>
      <a class="link" href="#personnages">Créer un personnage</a>
    </section>
    <div class="actions"><button class="primary" type="submit">Générer la vidéo</button><button type="button" id="to-queue">Ajouter à la file d'attente</button><span class="err" role="alert"></span></div>
  </form>`;
  homeStatus();
  const f = $('#f');
  let insp = null;
  const showInsp = (r) => {
    insp = r.id;
    $('#insp-out').innerHTML = r.text ? `<p class="ok">${esc(r.text)}</p>` : r.error ? `<p class="err">${esc(r.error)}</p>`
      : r.running ? '<p>Téléchargement et analyse en cours…</p>'
      : r.url && !r.ytdlp ? '<p>Lien enregistré. yt-dlp n\'est pas installé sur ce PC : dépose plutôt le fichier pour qu\'il soit analysé.</p>'
      : '<p>Rien à analyser.</p>';
    if (r.error) insp = null;
    if (r.running) setTimeout(() => api(`/api/inspiration?id=${encodeURIComponent(r.id)}`).then(showInsp).catch(() => {}), 3000);
  };
  const sendInsp = async (go) => { $('#insp-out').innerHTML = '<p>Analyse…</p>'; try { showInsp(await go()); } catch (err) { $('#insp-out').innerHTML = `<p class="err">${esc(err.message)}</p>`; } };
  $('#insp-file').onchange = (e) => e.target.files[0] && sendInsp(() => upload('/api/inspiration/upload', e.target.files[0]));
  const drop = $('#insp-drop');
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove('over'); const file = e.dataTransfer.files[0]; if (file) sendInsp(() => upload('/api/inspiration/upload', file)); };
  $('#insp-link').onclick = () => $('#insp-url').value.trim() && sendInsp(() => api('/api/inspiration/link', { url: $('#insp-url').value }));
  api('/api/health').then((h) => { $('#claude-off').hidden = h.claude; }).catch(() => {});
  const fillStyles = (pick) => api('/api/styles').then((list) => {
    $('#looks').querySelectorAll('[data-perso]').forEach((e) => e.remove());
    $('#looks').insertAdjacentHTML('beforeend', list.map((s) => `<label data-perso><input type="radio" name="look" value="perso:${esc(s.id)}"><b>${esc(s.nom)}</b><small>style copié</small></label>`).join(''));
    const r = pick && [...f.querySelectorAll('input[name=look]')].find((i) => i.value === pick);
    if (r) r.checked = true;
  }).catch(() => {});
  fillStyles(params.get('style'));
  $('#copy-style').onclick = async () => { const id = await styleDialog(); if (id) fillStyles(`perso:${id}`); };
  const picked = new Set();
  const { people } = await getCast();
  $('#pick').innerHTML = people.map((p) => `<button type="button" class="pick" aria-pressed="false" data-n="${esc(p.name)}">${who(p.name, 56)}${esc(label(p.name))}</button>`).join('');
  $('#pick').onclick = (e) => {
    const b = e.target.closest('.pick'); if (!b) return;
    const n = b.dataset.n;
    picked.has(n) ? picked.delete(n) : picked.add(n);
    b.setAttribute('aria-pressed', picked.has(n));
    $('#count').textContent = picked.size ? `${picked.size} choisi${picked.size > 1 ? 's' : ''}` : 'le studio choisit';
  };
  const lib = await api('/api/library');
  const sel = f.series;
  const fill = (list, pick) => { sel.innerHTML = list.map((s) => `<option value="${esc(s.id)}">${esc(s.title)}</option>`).join('') || '<option value="">Aucune série</option>'; if (pick) sel.value = pick; };
  fill(lib.series, params.get('serie'));
  const kind = () => { $('.series-pick', f).hidden = f.kind.value !== 'serie'; };
  f.kind.forEach((r) => (r.onchange = kind));
  if (params.get('serie')) { f.kind.value = 'serie'; kind(); }
  if (sessionStorage.draft) { const d = JSON.parse(sessionStorage.draft); delete sessionStorage.draft; f.title.value = d.title || ''; f.story.value = d.story || ''; }
  $('#new-series').onclick = async () => {
    const id = await seriesDialog([...picked]);
    if (id) fill((await api('/api/library')).series, id);
  };
  const showHook = () => { $('#hook-now').textContent = f.dataset.hook ? `« ${f.dataset.hook} »` : "le studio l'écrit"; $('#hook-clear').hidden = !f.dataset.hook; };
  $('#hook-clear').onclick = () => { delete f.dataset.hook; showHook(); $('#hooks').querySelectorAll('.hook').forEach((h) => h.setAttribute('aria-pressed', 'false')); };
  $('#hooks-go').onclick = async () => {
    const go = $('#hooks-go'); $('.err', f).textContent = '';
    if (!f.story.value.trim()) { f.story.reportValidity(); return; }
    go.disabled = true; go.textContent = 'Claude écrit 3 accroches…';
    try {
      const { hooks } = await api('/api/hooks', { story: f.story.value });
      $('#hooks').innerHTML = hooks.map((h, i) => `<button type="button" class="hook" aria-pressed="false" data-i="${i}">
        <span class="score ${h.score >= 75 ? 'good' : h.score >= 50 ? 'mid' : 'low'}">${h.score}</span><span><b>${esc(h.text)}</b>
        <small>${h.reasons.map(esc).join(' · ')}</small></span></button>`).join('');
      $('#hooks').onclick = (e) => {
        const b = e.target.closest('.hook'); if (!b) return;
        f.dataset.hook = hooks[b.dataset.i].text; showHook();
        $('#hooks').querySelectorAll('.hook').forEach((h) => h.setAttribute('aria-pressed', String(h === b)));
      };
    } catch (err) { $('.err', f).textContent = err.message; }
    finally { go.disabled = false; go.textContent = 'Proposer 3 autres accroches'; }
  };
  const send = async (btn, later) => {
    btn.disabled = true; $('.err', f).textContent = '';
    try {
      const series = f.kind.value === 'serie' ? sel.value : null;
      if (f.kind.value === 'serie' && !series) throw new Error("Crée d'abord la série.");
      const b = { title: f.title.value, story: f.story.value, mode: f.mode.value, style: f.look.value, qualite: f.qualite.value, cast: [...picked], series, hook: f.dataset.hook || '', inspiration: insp, search: f.search.checked };
      if (later) { await api('/api/queue', b); location.hash = 'file'; return; }
      const job = await api('/api/videos', b);
      location.hash = `tache/${job.id}`;
    } catch (err) { $('.err', f).textContent = err.message; btn.disabled = false; }
  };
  f.onsubmit = (e) => { e.preventDefault(); send($('button[type=submit]', f), false); };
  $('#to-queue').onclick = () => { if (f.reportValidity()) send($('#to-queue'), true); };
}

// a style's fiche.md, as a few lines of HTML (titles, bold, a list)
const md = (t) => esc(t || '').split('\n').map((l) => (l.startsWith('# ') ? `<h3>${l.slice(2)}</h3>` : l.startsWith('- ') ? `<li>${l.slice(2)}</li>` : l ? `<p>${l}</p>` : ''))
  .join('').replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`(.+?)`/g, '<code>$1</code>').replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');
const jobSteps = (j) => `<ol class="steps">${j.steps.map((s) => `<li data-state="${s.state}"><span class="dot"></span>${esc(s.label)}</li>`).join('')}</ol>`;

/** « Copier un style… »: links or dropped videos of one creator, a name, the analysis, then its fiche; the new style's id (or null) */
function styleDialog() {
  return new Promise((done) => {
    const d = document.createElement('dialog');
    d.className = 'style-dlg';
    d.innerHTML = `<form method="dialog"><h2>Copier un style</h2>
      <p class="sub">1 à 5 vidéos d'un même créateur. Le studio mesure leur rythme, leurs zooms, leurs sous-titres, leurs couleurs et leurs sons. Rien de ces vidéos ne va dans tes vidéos, et elles sont effacées après l'analyse.</p>
      <label class="field"><span>Nom du style</span><input name="nom" required maxlength="60" placeholder="Mon style préféré"></label>
      <label class="field"><span>Liens <em>un par ligne · TikTok, YouTube Shorts, Reels</em></span><textarea name="links" rows="3" placeholder="https://…"></textarea></label>
      <label class="drop" id="st-drop"><input type="file" id="st-file" accept="video/*" multiple hidden><b>… ou dépose les vidéos ici</b><small id="st-files">aucun fichier</small></label>
      <div id="st-run" aria-live="polite"></div>
      <div class="actions"><button class="primary" value="ok">Analyser</button><button class="ghost" value="cancel" formnovalidate>Fermer</button><span class="err" role="alert"></span></div></form>`;
    document.body.append(d);
    const f = $('form', d), go = $('button[value=ok]', d), drop = $('#st-drop', d);
    let files = [], made = null;
    const add = (list) => { files = [...files, ...list].slice(0, 5); $('#st-files', d).textContent = files.map((x) => x.name).join(', ') || 'aucun fichier'; };
    $('#st-file', d).onchange = (e) => add([...e.target.files]);
    drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('over'); };
    drop.ondragleave = () => drop.classList.remove('over');
    drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove('over'); add([...e.dataTransfer.files]); };
    f.onsubmit = async (e) => {
      if (e.submitter?.value !== 'ok') return;
      e.preventDefault();
      if (made) { d.close(); return; }
      const links = f.links.value.split(/\s+/).filter(Boolean);
      $('.err', d).textContent = '';
      if (!links.length && !files.length) { $('.err', d).textContent = 'Colle un lien ou dépose une vidéo.'; return; }
      if (links.length + files.length > 5) { $('.err', d).textContent = '5 vidéos au plus.'; return; }
      go.disabled = true;
      try {
        $('#st-run', d).innerHTML = '<p class="sub">Envoi des vidéos…</p>';
        for (const file of files) await upload('/api/styles/upload', file, { nom: f.nom.value });
        let j = await api('/api/styles', { nom: f.nom.value, links });
        while (j.state === 'running') {
          $('#st-run', d).innerHTML = jobSteps(j);
          await new Promise((ok) => setTimeout(ok, 1500));
          j = await api(`/api/jobs/${j.id}`);
        }
        if (j.state !== 'done' || !j.style) throw new Error(j.error || 'Analyse impossible.');
        made = j.style.id;
        $('#st-run', d).innerHTML = `<div class="fiche">${md(j.style.fiche)}</div>`;
        go.textContent = 'Utiliser ce style';
      } catch (err) { $('#st-run', d).innerHTML = ''; $('.err', d).textContent = err.message; }
      go.disabled = false;
    };
    d.onclose = () => { d.remove(); done(made); };
    d.showModal();
  });
}

async function pageStyles() {
  const draw = async () => {
    const list = await api('/api/styles');
    view.innerHTML = `<header class="head"><h1>Styles</h1><p class="sub">Les styles copiés depuis les vidéos d'un créateur : seulement des mesures (rythme, zooms, sous-titres, couleurs, sons). Choisis-les dans Nouvelle vidéo.</p></header>
      <div class="actions"><button class="primary" id="copy-style">Copier un style…</button></div>
      ${list.length ? list.map((s) => `<section class="panel style-card" data-id="${esc(s.id)}"><div class="fiche">${md(s.fiche)}</div>
        <div class="actions"><a class="primary" href="#nouveau?style=perso:${encodeURIComponent(s.id)}">Faire une vidéo</a><button class="ghost" data-rename>Renommer</button><button class="ghost" data-remove>Supprimer</button></div></section>`).join('')
        : '<p class="empty">Aucun style copié pour l\'instant.</p>'}`;
  };
  await draw();
  view.onclick = async (e) => {
    try {
      if (e.target.id === 'copy-style') { if (await styleDialog()) await draw(); return; }
      const card = e.target.closest('[data-id]');
      if (!card) return;
      const id = card.dataset.id, nom = $('h3', card)?.textContent.replace(/^Style « (.*) »$/, '$1');
      if (e.target.matches('[data-rename]')) {
        const v = prompt('Nouveau nom du style', nom || '');
        if (v?.trim()) { await api('/api/styles/rename', { id, nom: v }); await draw(); }
      } else if (e.target.matches('[data-remove]') && confirm(`Supprimer le style « ${nom} » ? Les vidéos déjà faites ne changent pas.`)) {
        await api('/api/styles/remove', { id }); await draw();
      }
    } catch (err) { alert(err.message); }
  };
}

function seriesDialog(cast) {
  return new Promise((done) => {
    const d = document.createElement('dialog');
    d.innerHTML = `<form method="dialog"><h2>Nouvelle série</h2>
      <label class="field"><span>Titre</span><input name="title" required maxlength="60" placeholder="La ville des menteurs"></label>
      <label class="field"><span>Règle du monde</span><textarea name="rule" rows="3" required placeholder="Chaque fois que quelqu'un ment, il tombe par terre."></textarea></label>
      <div class="actions"><button class="primary" value="ok">Créer</button><button class="ghost" value="cancel" formnovalidate>Annuler</button><span class="err"></span></div></form>`;
    document.body.append(d);
    const f = $('form', d);
    f.onsubmit = async (e) => {
      if (e.submitter?.value !== 'ok') return;
      e.preventDefault();
      try { const r = await api('/api/series', { title: f.title.value, rule: f.rule.value, cast }); d.close(); done(r.id); }
      catch (err) { $('.err', d).textContent = err.message; }
    };
    d.onclose = () => { d.remove(); done(null); };
    d.showModal();
  });
}

// ---------------------------------------------------------------- Accueil : sauvegarde sur le serveur et compteur d'usage
const ago = (t) => { const m = (Date.now() - t) / 6e4; return m < 60 ? `il y a ${Math.max(1, Math.round(m))} min` : m < 2880 ? `il y a ${Math.round(m / 60)} h` : `il y a ${Math.round(m / 1440)} jours`; };
const bytes = (b) => (b >= 1e9 ? `${(b / 1e9).toFixed(1).replace('.', ',')} Go` : b >= 1e6 ? `${Math.round(b / 1e6)} Mo` : `${Math.max(1, Math.round(b / 1e3))} Ko`);
const mins = (s) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${String(Math.round((s % 3600) / 60)).padStart(2, '0')}` : `${Math.round(s / 60)} min`);
const dayName = (d) => new Date(`${d}T12:00:00`).toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric' });
async function homeStatus() {
  const el = $('#home-status'); if (!el) return;
  clearTimeout(homeStatus.t);
  let bk, us;
  try { [bk, us] = await Promise.all([api('/api/backup'), api('/api/usage')]); } catch (err) { el.innerHTML = `<p class="err">${esc(err.message)}</p>`; return; }
  const s = bk.state;
  const off = bk.off ? `<p class="sub">${esc(bk.off)} <a class="link" href="#connexions">Régler</a></p>` : '';
  const line = bk.running ? `${bk.running.kind === 'restauration' ? 'Restauration' : 'Sauvegarde'} en cours…`
    : !s ? 'Aucune sauvegarde pour l\'instant.'
      : s.ok ? `Dernière sauvegarde : ${ago(s.at)} (${s.files} fichiers, ${bytes(s.bytes)})`
        : `<span class="err">La sauvegarde a échoué ${ago(s.at)} : ${esc(s.error)}${s.lastOk ? `. Dernière réussie : ${ago(s.lastOk.at)}` : ''}</span>`;
  const job = bk.running || null;
  const claude = us.limit ? `<b>Claude : ${esc(us.limit.label)}</b>${us.limit.resets ? ` · reprend à ${esc(us.limit.resets)}` : ''}` : 'Claude : aucune limite rencontrée';
  el.innerHTML = `<div class="row wrap"><div class="grow"><b>${line}</b><small class="sub">Chaque nuit à 03:30 (après pnpm backup:install) · 14 jours gardés · sans les clés</small></div>
      <button class="ghost" id="bk-now" ${job || bk.off ? 'disabled' : ''}>Sauvegarder maintenant</button><button class="ghost" id="bk-restore" ${job || bk.off ? 'disabled' : ''}>Restaurer…</button></div>${off}
    ${bk.last ? `<p class="${bk.last.ok ? 'sub' : 'err'}">${bk.last.kind === 'restauration' ? 'Restauration' : 'Sauvegarde'} ${bk.last.ok ? 'terminée' : 'échouée'} : ${esc(bk.last.text || '')}</p>` : ''}
    <div class="usage"><span>${claude} · ${us.pausesToday} pause${us.pausesToday > 1 ? 's' : ''} aujourd'hui, ${us.pauses} sur 7 jours</span>
      <span>Rendu aujourd'hui : <b>${mins(us.today)}</b>${us.days.length ? ` · ${us.days.slice(-7).map((d) => `${dayName(d.day)} ${mins(d.seconds)}`).join(' · ')}` : ''}</span>
      ${us.videos.length ? `<span>Par vidéo : ${us.videos.map((v) => `${esc(v.name)} ${mins(v.render_s)}`).join(' · ')}</span>` : ''}
      <span>Gros travaux (long ou haute qualité) : la nuit, dès ${String(us.nuitDebut).padStart(2, '0')}:00 · <a class="link" href="#file">régler</a></span></div>`;
  $('#bk-now').onclick = async (e) => { e.target.disabled = true; try { await api('/api/backup', {}); } catch (err) { alert(err.message); } homeStatus(); };
  $('#bk-restore').onclick = () => restoreDialog(bk.projects).then((started) => started && homeStatus());
  if (job) homeStatus.t = setTimeout(() => (location.hash || '#nouveau') === '#nouveau' && homeStatus(), 3000);
}

function restoreDialog(projects) {
  return new Promise((done) => {
    const d = document.createElement('dialog');
    const near = (snap) => `${projects.replace(/[\\/][^\\/]*$/, '')}${projects.includes('\\') ? '\\' : '/'}restauration-${snap}`;
    d.innerHTML = `<form method="dialog"><h2>Restaurer une sauvegarde</h2>
      <label class="field"><span>Sauvegarde</span><select name="snap" required><option value="">Chargement…</option></select></label>
      <label class="field"><span>Dossier où la remettre <em>un dossier neuf, à côté des projets</em></span><input name="target" required></label>
      <label class="check"><input type="checkbox" name="live"> Remplacer les projets en cours (écrase les fichiers du même nom)</label>
      <div class="actions"><button class="primary" value="ok">Restaurer</button><button class="ghost" value="cancel" formnovalidate>Annuler</button><span class="err" role="alert"></span></div></form>`;
    document.body.append(d);
    const f = $('form', d);
    const fill = () => { f.target.value = f.live.checked ? projects : near(f.snap.value || 'date'); f.target.readOnly = f.live.checked; };
    api('/api/backup/snapshots').then((list) => {
      if (!list.length) { f.snap.innerHTML = '<option value="">Aucune sauvegarde sur le serveur</option>'; return; }
      f.snap.innerHTML = list.slice().reverse().map((x) => `<option value="${esc(x.name)}">${esc(x.name.replace(/^(\d{4})-(\d\d)-(\d\d)_(\d\d)(\d\d)\d\d$/, '$3/$2/$1 à $4:$5'))} · ${bytes(x.bytes)} ajoutés</option>`).join('');
      fill();
    }).catch((err) => { $('.err', d).textContent = err.message; });
    f.snap.onchange = fill; f.live.onchange = fill;
    f.onsubmit = async (e) => {
      if (e.submitter?.value !== 'ok') return;
      e.preventDefault();
      const live = f.live.checked;
      if (live && !confirm(`Remplacer les projets en cours par la sauvegarde ${f.snap.value} ? Les fichiers du même nom seront écrasés.`)) return;
      try { await api('/api/backup/restore', { snapshot: f.snap.value, target: f.target.value, confirm: live }); d.close(); done(true); }
      catch (err) { $('.err', d).textContent = err.message; }
    };
    d.onclose = () => { d.remove(); done(false); };
    d.showModal();
  });
}

// ---------------------------------------------------------------- Bibliothèque
const card = (v) => `<article class="card">
  <button class="poster" data-open="${esc(v.id)}" title="Ouvrir dans le montage" style="background-image:url('${v.poster}')"><span class="dur">${time(v.duration)}</span></button>
  <div class="meta"><b>${esc(v.name)}</b><small>${esc(v.hook)}</small><a class="link" href="#video/${encodeURIComponent(v.id)}">Retouches et miniature</a></div></article>`;

async function openProject(id, el) {
  el?.setAttribute('aria-busy', 'true');
  try { const { url } = await api('/api/open', { project: id }); window.open(url, '_blank'); }
  catch (err) { alert(err.message); }
  finally { el?.removeAttribute('aria-busy'); }
}

async function pageLibrary() {
  view.innerHTML = `<header class="head"><h1>Bibliothèque</h1><p class="sub">Toutes tes vidéos. Clique sur une vidéo pour l'ouvrir dans l'outil de montage.</p></header>
    <div class="grid">${Array.from({ length: 4 }, () => '<div class="sk" style="aspect-ratio:9/19;border-radius:12px"></div>').join('')}</div>`;
  const lib = await api('/api/library');
  const series = lib.series.length ? `<div class="grid">${lib.series.map((s) => `<button class="folder" data-series="${esc(s.id)}">
      <span class="stack" style="${s.episodes[0] ? `background-image:url('${s.episodes[s.episodes.length - 1].poster}')` : ''}"></span>
      <span><b>${esc(s.title)}</b><small>${s.episodes.length} épisode${s.episodes.length > 1 ? 's' : ''}</small></span></button>`).join('')}</div>`
    : '<p class="empty">Aucune série. Une série garde un contexte (épisodes, personnages, gags, où en est l\'histoire) pour écrire la suite.</p>';
  const videos = lib.videos.length ? `<div class="grid">${lib.videos.map(card).join('')}</div>`
    : '<p class="empty">Aucune vidéo pour l\'instant. <a class="link" href="#nouveau">Crée la première</a>.</p>';
  view.innerHTML = `<header class="head row"><div><h1>Bibliothèque</h1><p class="sub">Toutes tes vidéos. Clique sur une vidéo pour l'ouvrir dans l'outil de montage.</p></div>
      <span class="spacer"></span><button class="ghost" id="new-series">Nouvelle série</button></header>
    <h2 class="section-title">Séries <small>${lib.series.length}</small></h2>${series}
    <h2 class="section-title">Vidéos seules <small>${lib.videos.length}</small></h2>${videos}`;
  view.onclick = (e) => {
    const c = e.target.closest('[data-open]'); if (c) return openProject(c.dataset.open, c);
    const s = e.target.closest('[data-series]'); if (s) location.hash = `serie/${s.dataset.series}`;
  };
  $('#new-series').onclick = async () => { const id = await seriesDialog([]); if (id) location.hash = `serie/${id}`; };
}

async function pageSeries(id) {
  const lib = await api('/api/library');
  const s = lib.series.find((x) => x.id === id);
  if (!s) { view.innerHTML = '<p class="empty">Série introuvable.</p>'; return; }
  view.innerHTML = `<header class="head"><a class="crumb" href="#bibliotheque">← Bibliothèque</a><h1>${esc(s.title)}</h1><p class="sub">${esc(s.rule)}</p></header>
    <div class="series-view">
      <div>
        <div class="row"><h2 class="section-title" style="margin-top:0">Épisodes <small>${s.episodes.length}</small></h2><span class="spacer"></span>
          <a class="primary" style="text-decoration:none;border-radius:9px" href="#nouveau?serie=${encodeURIComponent(s.id)}">Épisode suivant</a>
          <button type="button" class="ghost" id="auto">Épisode suivant automatique</button></div>
        <section class="panel auto" id="auto-out" hidden></section>
        ${s.episodes.length ? `<div class="grid">${s.episodes.map(card).join('')}</div>` : '<p class="empty">Pas encore d\'épisode. Le premier pose la règle et les personnages.</p>'}
      </div>
      <form class="panel context"><div class="field"><span>Contexte de la série <em>lu avant chaque épisode</em></span>
        <textarea name="text" spellcheck="false">${esc(s.context)}</textarea></div>
        <div class="actions"><button class="ghost">Enregistrer</button><span class="saved" style="color:var(--ok)"></span></div>
        <div class="votes"><button type="button" class="ghost" id="votes">Lire les commentaires de l'épisode précédent</button><div id="votes-out"></div></div></form>
    </div>`;
  view.onclick = (e) => { const c = e.target.closest('[data-open]'); if (c) openProject(c.dataset.open, c); };
  const f = $('.context', view);
  f.onsubmit = async (e) => {
    e.preventDefault();
    await api('/api/context', { series: s.id, text: f.text.value });
    $('.saved', f).textContent = 'Enregistré';
  };
  // votes into the context, then Claude's story for the next episode: read it, then start it or edit it first
  $('#auto').onclick = async () => {
    const out = $('#auto-out'), b = $('#auto');
    b.disabled = true; out.hidden = false;
    out.innerHTML = '<p class="sub">Lecture des commentaires, puis Claude écrit l\'histoire…</p><div class="sk sk-line"></div><div class="sk sk-line"></div>';
    try {
      const r = await api('/api/series/auto', { series: s.id });
      f.text.value = r.context;
      const probs = Object.entries(r.problems || {}).filter(([, p]) => p).map(([k, p]) => `${k} : ${esc(p)}`).join(' · ');
      out.innerHTML = `<h2>Épisode suivant proposé</h2>
        <p class="sub">${r.votes ? `Ajouté au contexte : ${esc(r.votes.replace(/^- /, ""))}` : r.episode ? `Aucun nouveau vote sous « ${esc(r.episode)} ».` : 'Aucun épisode publié : histoire tirée du contexte seul.'}${probs ? ` (${probs})` : ''}</p>
        <form id="f-auto"><label class="field"><span>Titre</span><input name="title" maxlength="60" value="${esc(r.title)}"></label>
        <label class="field"><span>Histoire</span><textarea name="story" rows="7">${esc(r.story)}</textarea></label>
        <div class="actions"><button class="primary">Lancer la vidéo</button><button type="button" class="ghost" id="auto-edit">Ouvrir dans Nouvelle vidéo</button><span class="err" role="alert"></span></div></form>`;
      const fa = $('#f-auto');
      fa.onsubmit = async (e) => {
        e.preventDefault(); e.stopPropagation();
        try { location.hash = `tache/${(await api('/api/videos', { title: fa.title.value, story: fa.story.value, mode: 'court', series: s.id })).id}`; }
        catch (err) { $('.err', fa).textContent = err.message; }
      };
      $('#auto-edit').onclick = () => {
        sessionStorage.draft = JSON.stringify({ title: fa.title.value, story: fa.story.value });
        location.hash = `nouveau?serie=${encodeURIComponent(s.id)}`;
      };
    } catch (err) { out.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
    b.disabled = false;
  };
  $('#votes').onclick = async () => {
    const out = $('#votes-out'), b = $('#votes');
    b.disabled = true; out.innerHTML = '<div class="sk sk-line"></div>';
    try {
      const r = await api(`/api/series/votes?series=${encodeURIComponent(s.id)}`);
      b.disabled = false;
      if (!r.episode) { out.innerHTML = '<p class="sub">Aucun épisode publié pour l\'instant.</p>'; return; }
      const voted = r.choices.reduce((a, c) => a + c.n, 0) || 1;
      const probs = Object.entries(r.problems).filter(([, p]) => p).map(([k, p]) => `${k} : ${esc(p)}`).join(' · ');
      out.innerHTML = `<p class="sub">« ${esc(r.episode)} » · ${r.total} commentaires${r.options.length ? '' : ' · pas de choix trouvé à la fin du script : voici les réponses les plus répétées'}</p>
        ${r.choices.length ? `<ul class="bars">${r.choices.map((c) => `<li><span>${esc(c.choice)}</span><i style="--w:${(100 * c.n) / voted}%"></i><b>${Math.round((100 * c.n) / voted)} % <small>(${c.n})</small></b></li>`).join('')}</ul>
        <button type="button" class="primary" id="votes-add">Mettre dans le contexte de la série</button>` : '<p class="sub">Pas encore de vote.</p>'}
        ${probs ? `<p class="sub">${probs}</p>` : ''}`;
      const add = $('#votes-add');
      if (add) add.onclick = async () => { const c = await api('/api/series/votes', { series: s.id, line: r.line }); f.text.value = c.context; add.outerHTML = '<p class="ok">Ajouté : le prochain épisode en tiendra compte.</p>'; };
    } catch (err) { b.disabled = false; out.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
  };
}

// ---------------------------------------------------------------- one video: retouch a scene, remake the thumbnail
async function pageVideo(id) {
  const lib = await api('/api/library');
  const v = [...lib.videos, ...lib.series.flatMap((s) => s.episodes)].find((x) => x.id === id);
  if (!v) { view.innerHTML = '<p class="empty">Vidéo introuvable.</p>'; return; }
  let at = 0;
  const scenes = v.scenesList.map((s) => { const r = { ...s, from: at }; at += s.length; return r; });
  view.innerHTML = `<header class="head"><a class="crumb" href="#bibliotheque">← Bibliothèque</a><h1>${esc(v.name)}</h1>
      <p class="sub">${time(v.duration)} · ${scenes.length} scènes. Une retouche ne refait que la scène choisie.</p></header>
    <div class="video-view">
      <div class="side">
        <img class="thumb" src="${v.poster}" alt="Miniature de ${esc(v.name)}">
        <button class="primary" data-open="${esc(v.id)}">Ouvrir dans le montage</button>
        ${qcPanel(v)}
        ${scorePanel(v)}
        <form class="panel" id="f-thumb"><h2>Miniature</h2>
          <label class="field"><span>Titre</span><input name="titre" maxlength="60" value="${esc(v.thumb?.titre || '')}" placeholder="IL MENT ET TOUT LE MONDE TOMBE"></label>
          <label class="field"><span>Ce qu'il faut changer <em>facultatif</em></span><textarea name="prompt" rows="3" placeholder="Mets Jax, l'air furieux, qui pointe du doigt"></textarea></label>
          <div class="actions"><button class="ghost">Refaire la miniature</button><span class="err" role="alert"></span></div></form>
        <section class="panel" id="publish"><h2>Publier</h2><div class="sk sk-line"></div><div class="sk sk-line"></div></section>
        ${v.published.length ? '<section class="panel" id="social"><h2>Commentaires et rétention</h2><div class="sk sk-line"></div><div class="sk sk-line"></div></section>' : ''}
      </div>
      <div>${refsPanel(v)}${versionsPanel(v)}<h2 class="section-title" style="margin-top:0">Scènes</h2>
        <div class="scene-list">${scenes.map((s) => `<form class="panel retouch" data-scene="${s.n}">
          <div class="row"><b>${s.n}. ${esc(place(s.place))}</b><span class="spacer"></span><small class="sub">${time(s.from)} → ${time(s.from + s.length)}</small></div>
          <textarea name="prompt" rows="2" required aria-label="Retouche de la scène ${s.n}" placeholder="Ex. : plus de gens au fond, Jax tombe plus fort, gros plan sur la cantinière"></textarea>
          <div class="actions"><button class="ghost">Retoucher cette scène</button><span class="err" role="alert"></span></div></form>`).join('')}</div></div>
    </div>`;
  view.onclick = async (e) => {
    const c = e.target.closest('[data-open]'); if (c) return openProject(c.dataset.open, c);
    const b = e.target.closest('[data-version]');
    if (b) {
      try { const job = await api('/api/version', JSON.parse(b.dataset.version)); location.hash = `tache/${job.id}`; }
      catch (err) { $('#versions-err').textContent = err.message; }
      return;
    }
    if (e.target.id === 'refs-redo') {
      try { const job = await api('/api/refs/redo', { project: v.id }); location.hash = `tache/${job.id}`; }
      catch (err) { $('#refs-err').textContent = err.message; }
    }
  };
  publishPanel(v);
  if (v.published.length) socialPanel(v);
  view.onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target;
    if (f.id === 'f-publish') return;
    $('.err', f).textContent = '';
    try {
      const job = f.id === 'f-score' ? await api('/api/score', { project: v.id })
        : f.id === 'f-qc' ? await api('/api/qc', { project: v.id })
        : f.id === 'f-thumb'
        ? await api('/api/miniature', { project: v.id, titre: f.titre.value, prompt: f.prompt.value })
        : await api('/api/retouche', { project: v.id, scene: f.dataset.scene, prompt: f.prompt.value });
      location.hash = `tache/${job.id}`;
    } catch (err) { $('.err', f).textContent = err.message; }
  };
}

// other languages (same images, new voice) and other formats (16:9, 1:1), each a file beside the video
function versionsPanel(v) {
  const btn = (body, label) => `<button type="button" class="ghost" data-version='${esc(JSON.stringify({ project: v.id, ...body }))}'>${label}</button>`;
  const list = (v.versions || []).map((x) => `<figure class="version"><video controls preload="metadata" src="${x.video}"></video>
    <figcaption><b>${esc(x.label)}</b> <a class="link" href="${x.video}" download="${esc(v.name)}.${esc(x.id)}.mp4">Télécharger</a>
    ${x.captions ? ` · <a class="link" href="${x.captions}" download>Sous-titres</a>` : ''}</figcaption></figure>`).join('');
  return `<section class="panel" id="versions"><h2>Langues et formats</h2>
    <p class="sub">Mêmes images, sans nouveau rendu. Une traduction garde les mêmes voix ; un format suit les personnages.</p>
    <div class="actions"><span>Traduire :</span>${btn({ langue: 'en' }, 'Anglais')}${btn({ langue: 'es' }, 'Espagnol')}</div>
    <div class="actions">${btn({ format: '16:9' }, 'Format YouTube 16:9')}${btn({ format: '1:1' }, 'Format carré 1:1')}<span class="err" id="versions-err" role="alert"></span></div>
    ${list ? `<div class="versions">${list}</div>` : '<p class="sub">Aucune autre version pour l\'instant.</p>'}</section>`;
}

// the references the script named: what is in the video, what is missing, the characters "inspired by"
const KINDS = { musique: 'Musique', son: 'Son', image: 'Image', 'perso-ref': 'Personnage' };
const STATUS = { ok: ['ok', 'Dans la vidéo'], 'à ajouter': ['todo', 'À ajouter'], perso: ['perso', 'Perso inspiré'] };
function refsPanel(v) {
  if (!v.refs?.length) return '';
  const rows = v.refs.map((r) => {
    const [cls, txt] = STATUS[r.status] || ['todo', r.status];
    const src = r.kind === 'perso-ref' ? 'Tenue décrite, jamais son visage'
      : r.file ? [r.source, r.license, r.credit && `crédit : ${r.credit}`].filter(Boolean).join(' · ')
      : r.kind === 'musique' ? 'Ton fichier, ou le son officiel dans TikTok' : '—';
    return `<tr><td>${esc(KINDS[r.kind] || r.kind)}</td><td>${esc(r.what)}${r.kind === 'musique' && r.start ? ` <small>à ${time(r.start)}</small>` : ''}</td>
      <td><span class="tag ${cls}">${txt}</span></td><td><small>${esc(src)}</small></td></tr>`;
  }).join('');
  const missing = v.refs.some((r) => r.status === 'à ajouter');
  return `<section class="panel refs"><h2>Références</h2><table class="stats"><thead><tr><th>Type</th><th>Nom</th><th>Statut</th><th>Source et licence</th></tr></thead><tbody>${rows}</tbody></table>
    ${missing ? `<p class="sub">Ajoute les fichiers manquants dans <a class="link" href="#references">Références</a>, ou laisse le studio chercher des fichiers libres, puis remets-les dans la vidéo (sans refaire le rendu).</p>
    <div class="actions"><button type="button" class="ghost" id="refs-redo">Chercher et remettre dans la vidéo</button><span class="err" id="refs-err" role="alert"></span></div>` : ''}</section>`;
}

// viral score /100 (studio/pipeline/score.py): the blocks, what blocks, the log of the rounds
// the checklist of export.mp4 (qc.py): a red point blocks publishing unless the person insists
function qcPanel(v) {
  const q = v.qc;
  const items = (q?.items || []).map((i) => `<li class="${i.ok ? 'ok' : 'err'}"><b>${i.ok ? '✓' : '✗'} ${esc(i.label)}</b>
    <small>${esc(i.mesure)}</small>${i.image ? `<img src="/files/${esc(v.id)}/${esc(i.image)}?t=${v.changed}" alt="Image du défaut : ${esc(i.label)}">` : ''}</li>`).join('');
  return `<form class="panel qc" id="f-qc"><h2>Contrôle qualité</h2>
    ${v.qcBlock ? `<p class="err" role="alert">${esc(v.qcBlock)}</p>` : `<p class="${q ? 'ok' : 'sub'}">${q ? 'Prêt à publier.' : 'Pas encore contrôlé.'}</p>`}
    ${q ? `<details${q.ok ? '' : ' open'}><summary>Les points contrôlés</summary><ul>${items}</ul></details>` : ''}
    <div class="actions"><button class="ghost">${q ? 'Relancer le contrôle' : 'Contrôler la vidéo'}</button><span class="err" role="alert"></span></div></form>`;
}

function scorePanel(v) {
  const s = v.score;
  const relaunch = `<div class="actions"><button class="ghost">Relancer l'auto-correction</button><span class="err" role="alert"></span></div>`;
  if (!s) return `<form class="panel" id="f-score"><h2>Score de viralité</h2><p class="sub">Pas encore noté.</p>${relaunch}</form>`;
  const fails = s.criteres.filter((c) => c.ok === false);
  return `<form class="panel score" id="f-score"><h2>Score de viralité</h2>
    <p class="score-total"><b class="${s.score >= 90 ? 'good' : s.plafonne ? 'bad' : ''}">${s.score}</b><span>/100</span></p>
    ${s.plafonne ? `<p class="blockers" role="alert">Plafonné à 79 : ${s.bloquants.map(esc).join(' · ')}</p>` : ''}
    <ul class="blocks">${s.blocs.map((b) => `<li><span>${esc(b.nom)}</span><span class="bar"><i style="width:${b.max ? (b.points / b.max) * 100 : 0}%"></i></span><small>${b.points}/${b.max}</small></li>`).join('')}</ul>
    ${fails.length ? `<details><summary>${fails.length} point${fails.length > 1 ? 's' : ''} à corriger</summary><ul class="fails">${fails.map((c) => `<li><b>${esc(c.label)}</b>${c.bloquant ? ' <em>bloquant</em>' : ''}<br><small>${esc(c.mesure)}</small></li>`).join('')}</ul></details>` : ''}
    ${s.a_mesurer?.length ? `<p class="sub">À mesurer après le rendu : ${s.a_mesurer.map(esc).join(', ')}</p>` : ''}
    ${v.scoreLog ? `<details><summary>Journal des tours</summary><pre class="score-log">${esc(v.scoreLog)}</pre></details>` : ''}
    ${relaunch}</form>`;
}

// publishing through Postiz: nothing leaves this computer before the person confirms
const ICONS = { TikTok: '♪', Instagram: '◎', YouTube: '▶' };
async function publishPanel(v) {
  const box = $('#publish');
  const past = (v.published || []).map((p) => `<li>${esc(p.platforms.join(', '))} · ${p.when ? `prévu le ${new Date(p.when).toLocaleString('fr-FR')}` : `publié le ${new Date(p.at).toLocaleString('fr-FR')}`}</li>`).join('');
  const history = past ? `<ul class="history">${past}</ul>` : '';
  const notes = (v.notes || []).length ? `<ul class="pub-notes">${v.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : '';
  let st;
  try { st = await api('/api/publish/accounts'); }
  catch (err) { box.innerHTML = `<h2>Publier</h2>${notes}<p class="err">${esc(err.message)}</p>${history}`; return; }
  if (!st.configured) {
    box.innerHTML = `<h2>Publier</h2>${notes}<p class="key-missing"><b>Ajoute ta clé Postiz</b> pour publier d'ici.</p>
      <p class="sub">Règle l'adresse de l'API et la clé sur la page <a href="#connexions">Connexions</a>.</p>
      <p class="sub">La clé se trouve dans Postiz › Réglages › API publique. Rien n'est publié sans elle.</p>${history}`;
    return;
  }
  if (!st.accounts.length) { box.innerHTML = `<h2>Publier</h2>${notes}<p class="sub">Aucun compte TikTok, Instagram ou YouTube connecté dans Postiz.</p>${history}`; return; }
  const go = v.qcBlock ? 'Publier quand même…' : 'Publier…';
  box.innerHTML = `<h2>Publier</h2>${notes}<form id="f-publish">${v.qcBlock ? `<p class="err">${esc(v.qcBlock)}</p>` : ''}
    <div class="field"><span>Où</span><div class="accounts">${st.accounts.map((a) => `<label class="acct"><input type="checkbox" name="acct" value="${esc(a.id)}" checked>
      <span class="ico" aria-hidden="true">${ICONS[a.platform] || '•'}</span>${esc(a.platform)} <small>${esc(a.name)}</small>${a.reconnect ? ' <small class="err">à reconnecter</small>' : ''}</label>`).join('')}</div></div>
    <div class="field"><span>Quand</span><div class="seg" role="radiogroup" aria-label="Quand">
      <label><input type="radio" name="quand" value="now"><b>Maintenant</b></label>
      <label><input type="radio" name="quand" value="later" checked><b>Plus tard</b></label></div>
      <input type="datetime-local" name="when" aria-label="Date et heure"></div>
    ${(v.versions || []).length ? `<label class="field"><span>Version</span><select name="version"><option value="">Vidéo verticale (originale)</option>
      ${v.versions.map((x) => `<option value="${esc(x.id)}">${esc(x.label)}</option>`).join('')}</select></label>` : ''}
    <label class="field"><span>Titre <em>YouTube et TikTok</em></span><input name="title" maxlength="90"></label>
    <label class="field"><span>Texte et hashtags</span><textarea name="text" rows="5"></textarea></label>
    <div class="actions"><button type="button" class="ghost" id="propose">Proposer un texte</button></div>
    <p class="sub">La miniature part comme image de la vidéo YouTube.</p>
    <div class="actions"><button class="primary">${go}</button><span class="err" role="alert"></span></div></form>${history}`;
  const f = $('#f-publish');
  const d = new Date(Date.now() + 3600e3); d.setMinutes(0, 0, 0);
  f.when.value = new Date(d - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 16);
  f.quand.forEach((r) => (r.onchange = () => { f.when.hidden = f.quand.value === 'now'; }));
  const propose = async () => {
    const b = $('#propose'), go = $('button.primary', f);
    b.disabled = go.disabled = true; b.textContent = 'Claude écrit…';
    try { const t = await api('/api/publish/text', { project: v.id }); f.text.value = t.text; f.title.value = t.title; }
    catch (err) { $('.err', f).textContent = err.message; }
    finally { b.disabled = go.disabled = false; b.textContent = 'Proposer un texte'; }
  };
  $('#propose').onclick = propose;
  propose();
  f.onsubmit = async (e) => {
    e.preventDefault();
    const ids = [...f.querySelectorAll('[name=acct]:checked')].map((c) => c.value);
    const names = st.accounts.filter((a) => ids.includes(a.id)).map((a) => a.platform).join(', ');
    const when = f.quand.value === 'now' ? null : f.when.value;
    $('.err', f).textContent = '';
    if (!ids.length) { $('.err', f).textContent = 'Choisis au moins une plateforme.'; return; }
    const version = f.version?.value || '';
    const which = version ? ` (version ${f.version.selectedOptions[0].textContent})` : '';
    if (!confirm(`${when ? `Programmer pour le ${new Date(when).toLocaleString('fr-FR')}` : 'Publier MAINTENANT'} sur ${names}${which} ?\n\n${v.qcBlock ? `${v.qcBlock}\n\n` : ''}La vidéo sera envoyée à Postiz.`)) return;
    const btn = $('button.primary', f); btn.disabled = true; btn.textContent = 'Envoi…';
    try {
      const r = await api('/api/publish', { project: v.id, version, accountIds: ids, text: f.text.value, title: f.title.value, when, confirm: true, force: !!v.qcBlock });
      box.innerHTML = `<h2>Publier</h2>${notes}<p class="ok">${r.when ? 'Programmé' : 'Publié'} sur ${esc(r.platforms.join(', '))}.</p>`;
    } catch (err) { $('.err', f).textContent = err.message; btn.disabled = false; btn.textContent = go; }
  };
}

// comments and retention, read from YouTube and Instagram themselves; a reply leaves only after a confirm
const SETUP = `<details class="setup"><summary>Comment connecter YouTube et Instagram</summary>
  <p><b>YouTube</b> (Google Cloud Console, gratuit) :</p><ol>
  <li>Sur console.cloud.google.com, crée un projet.</li>
  <li>Active « YouTube Data API v3 » et « YouTube Analytics API ».</li>
  <li>Écran de consentement OAuth : type Externe, ajoute ton compte Google comme testeur.</li>
  <li>Identifiants › Créer › ID client OAuth › Application de bureau.</li>
  <li>Avec ces identifiants, obtiens un « refresh token » pour les autorisations <code>youtube.force-ssl</code> et <code>yt-analytics.readonly</code> (par exemple avec OAuth Playground, en cochant « utiliser mes propres identifiants »).</li></ol>
  <p><b>Instagram</b> (Meta for Developers) :</p><ol>
  <li>Ton compte Instagram doit être professionnel (Créateur ou Entreprise) et relié à une page Facebook.</li>
  <li>Sur developers.facebook.com, crée une app de type Entreprise et ajoute le produit Instagram.</li>
  <li>Demande les autorisations <code>instagram_basic</code>, <code>instagram_manage_comments</code> et <code>instagram_manage_insights</code>.</li>
  <li>Génère un jeton longue durée et note l'identifiant de ton compte Instagram.</li></ol>
  <p>Puis enregistre-les sur la page <a href="#connexions">Connexions</a>.</p></details>`;

// the retention curve, with the scenes marked (lines, numbers) and the drops shaded
function curve(points, { scenes = [], duration = 0, drops = [] } = {}) {
  if (points.length < 2) return '';
  const w = 260, h = 80, top = Math.max(1, ...points.map(([, y]) => y));
  const d = points.map(([x, y], i) => `${i ? 'L' : 'M'}${(x * w).toFixed(1)},${(h - (y / top) * h).toFixed(1)}`).join(' ');
  const end = points.at(-1)[1];
  const X = (t) => ((t / duration) * w).toFixed(1);
  const marks = duration ? scenes.map((s) => `<line class="cut" x1="${X(s.at)}" x2="${X(s.at)}" y1="0" y2="${h}"/><text x="${+X(s.at) + 2}" y="9">${s.n}</text>`).join('') : '';
  const zones = duration ? drops.map((z, i) => `<rect class="drop" x="${X(z.at)}" width="${Math.max(2, X(z.until) - X(z.at))}" y="0" height="${h}"><title>Décrochage ${i + 1}</title></rect>`).join('') : '';
  return `<figure class="curve"><svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Courbe de rétention : ${Math.round(end * 100)} % encore là à la fin${drops.length ? `, ${drops.length} décrochage${drops.length > 1 ? 's' : ''}` : ''}">${zones}${marks}<path d="${d}"/></svg>
    <figcaption><span>début${marks ? ' · traits = scènes' : ''}</span><span>${Math.round(end * 100)} % encore là à la fin</span></figcaption></figure>`;
}

// one retouch per drop, ready to send to the scene's retouch (text can be changed first)
const dropList = (drops) => (drops?.length ? `<h4>Décrochages</h4><ol class="drops">${drops.map((z) => `<li><form class="fix" data-scene="${z.scene}">
    <p><b>${time(z.at)}</b> · scène ${z.scene} (${esc(place(z.place || ''))})${z.phrase ? ` · « ${esc(z.phrase)} »` : ''}</p>
    <textarea name="prompt" rows="6" aria-label="Retouche proposée pour la scène ${z.scene}">${esc(z.prompt)}</textarea>
    <div class="actions"><button class="ghost">Appliquer cette retouche</button><span class="err" role="alert"></span></div></form></li>`).join('')}</ol>`
  : '<p class="sub">Pas de décrochage net : la courbe baisse régulièrement.</p>');

async function socialPanel(v) {
  const box = $('#social');
  let r;
  try { r = await api(`/api/social?project=${encodeURIComponent(v.id)}`); }
  catch (err) { box.innerHTML = `<h2>Commentaires et rétention</h2><p class="err">${esc(err.message)}</p>`; return; }
  const part = (name, x) => {
    if (x.setup) return `<h3>${name}</h3><p class="sub">Non connecté.</p>`;
    if (x.error) return `<h3>${name}</h3><p class="err">${esc(x.error)}</p>`;
    if (!x.found) return `<h3>${name}</h3><p class="sub">Vidéo pas encore trouvée sur la chaîne (elle n'est peut-être pas encore en ligne).</p>`;
    const avg = x.avgSeconds != null ? `<b>${Math.round(x.avgSeconds)} s</b> regardées en moyenne${x.avgPercent != null ? ` (${Math.round(x.avgPercent)} %)` : ''}` : '';
    return `<h3>${name} <small>${x.comments.length} commentaires</small></h3>${avg ? `<p>${avg}</p>` : ''}${curve(x.retention || [], { scenes: r.scenes, duration: r.duration, drops: x.drops || [] })}${x.retention?.length ? dropList(x.drops) : ''}
      <ul class="comments">${x.comments.map((c) => `<li><p><b>${esc(c.author || '')}</b> ${esc(c.text)}${c.likes ? ` <small>♥ ${c.likes}</small>` : ''}</p>
        <form class="reply" data-platform="${name.toLowerCase()}" data-id="${esc(c.id)}"><input name="text" placeholder="Répondre…" aria-label="Répondre à ${esc(c.author || '')}"><button class="ghost">Envoyer…</button></form></li>`).join('')}</ul>`;
  };
  box.innerHTML = `<h2>Commentaires et rétention</h2>${part('YouTube', r.youtube)}${part('Instagram', r.instagram)}
    <h3>TikTok</h3><p class="sub">${esc(r.tiktok.note)}</p>${r.youtube.setup || r.instagram.setup ? SETUP : ''}`;
  box.onsubmit = async (e) => {
    const fix = e.target.closest('form.fix');
    if (fix) {
      e.preventDefault(); e.stopPropagation();
      try { location.hash = `tache/${(await api('/api/retouche', { project: v.id, scene: fix.dataset.scene, prompt: fix.prompt.value })).id}`; }
      catch (err) { $('.err', fix).textContent = err.message; }
      return;
    }
    const f = e.target.closest('form.reply'); if (!f) return;
    e.preventDefault(); e.stopPropagation();
    const text = f.text.value.trim(); if (!text) return;
    if (!confirm(`Répondre publiquement sur ${f.dataset.platform === 'youtube' ? 'YouTube' : 'Instagram'} :\n\n« ${text} » ?`)) return;
    const b = $('button', f); b.disabled = true;
    try { await api('/api/social/reply', { platform: f.dataset.platform, commentId: f.dataset.id, text, confirm: true }); f.outerHTML = '<p class="ok">Réponse envoyée.</p>'; }
    catch (err) { b.disabled = false; f.insertAdjacentHTML('beforeend', `<span class="err">${esc(err.message)}</span>`); }
  };
}

// ---------------------------------------------------------------- Personnages
async function pageCast() {
  view.innerHTML = `<header class="head"><h1>Personnages</h1><p class="sub">Les personnages du studio. Décris-en un nouveau : il est fabriqué avec les pièces fournies, et des vêtements générés si besoin.</p></header>
    <form class="creator panel" id="f"><label class="field"><span>Nouveau personnage</span>
      <input name="description" required maxlength="300" placeholder="Une boulangère avec un tablier blanc, des cheveux roux en chignon et des lunettes rondes"></label>
      <button class="primary">Créer</button><span class="err" role="alert" style="grid-column:1/-1"></span></form>
    <div class="cast-grid">${Array.from({ length: 12 }, () => '<div class="sk" style="height:250px;border-radius:12px"></div>').join('')}</div>`;
  const f = $('#f');
  f.onsubmit = async (e) => {
    e.preventDefault();
    try { const job = await api('/api/characters', { description: f.description.value }); location.hash = `tache/${job.id}`; }
    catch (err) { $('.err', f).textContent = err.message; }
  };
  const [{ people }, vs] = await Promise.all([getCast(), api('/api/voices')]);
  const voiceOf = (id) => vs.choices[id]?.label || 'voix gratuite auto';
  const grid = $('.cast-grid');
  grid.insertAdjacentHTML('beforebegin', `<div class="narrator panel"><div><b>Narrateur</b><small>${esc(voiceOf('narrateur'))}</small></div>
    <button class="ghost" data-voice="narrateur">Choisir sa voix</button></div>`);
  grid.innerHTML = people.map((p) => `<div class="person">${who(p.name, 96)}<b>${esc(label(p.name))}</b><small>${esc(p.role)}</small>
    <button class="voice-btn" data-voice="${esc(p.name)}" aria-label="Voix de ${esc(label(p.name))}">🔊 ${esc(voiceOf(p.name))}</button></div>`).join('');
  view.onclick = (e) => { const b = e.target.closest('[data-voice]'); if (b) voiceDialog(b.dataset.voice, vs, pageCast); };
}

// choosing a character's voice: free French voices, or ElevenLabs' (searched with the stored key)
function voiceDialog(id, vs, done) {
  const name = id === 'narrateur' ? 'Narrateur' : label(id);
  const cur = vs.choices[id];
  const d = document.createElement('dialog');
  d.className = 'voices';
  const row = (v, provider) => `<li class="${cur && cur.voice === (v.voiceId || v.voice) ? 'on' : ''}">
    ${v.preview || provider === 'edge' ? `<button type="button" class="play" data-src="${esc(v.preview || `/api/voices/sample?voice=${encodeURIComponent(v.voice)}`)}" aria-label="Écouter ${esc(v.label || v.name)}">▶</button>` : '<span class="play"></span>'}
    <div><b>${esc(v.label || v.name)}</b><small>${esc([v.gender === 'm' ? 'homme' : v.gender === 'f' ? 'femme' : '', v.age, v.accent, v.note, v.description].filter(Boolean).join(' · ').slice(0, 140))}</small></div>
    <button type="button" class="ghost" data-pick="${esc(v.voiceId || v.voice)}" data-provider="${provider}" data-label="${esc(v.label || v.name)}">Choisir</button></li>`;
  d.innerHTML = `<h2>Voix de ${esc(name)}</h2>
    <p class="sub">Actuelle : <b>${esc(cur?.label || 'voix gratuite choisie automatiquement')}</b>${cur ? ' · <button type="button" class="link" data-clear>revenir à l\'automatique</button>' : ''}</p>
    <h3>ElevenLabs</h3>
    ${vs.eleven ? `<form class="vsearch"><input name="q" placeholder="Nom, accent, style… (ex. jeune garçon énergique)" aria-label="Recherche">
      <select name="gender" aria-label="Genre"><option value="">Genre</option><option value="m">Homme</option><option value="f">Femme</option></select>
      <select name="age" aria-label="Âge"><option value="">Âge</option><option value="young">Jeune</option><option value="middle">Adulte</option><option value="old">Âgé</option></select>
      <select name="language" aria-label="Langue"><option value="fr">Français</option><option value="">Toutes</option><option value="en">Anglais</option></select>
      <button class="primary">Chercher</button></form><p class="sub vnote"></p><ul class="vlist" id="eleven"></ul>`
    : `<p class="sub">Pour les vraies voix ElevenLabs, règle ta clé sur la page <a href="#connexions">Connexions</a>, puis rouvre cette fenêtre. En attendant, choisis une voix gratuite.</p>`}
    <h3>Voix gratuites</h3><ul class="vlist">${vs.free.map((v) => row(v, 'edge')).join('')}</ul>
    <div class="actions"><button type="button" class="ghost" data-close>Fermer</button><span class="err" role="alert"></span></div>`;
  document.body.append(d);
  const audio = new Audio();
  const close = () => { audio.pause(); d.close(); d.remove(); };
  d.addEventListener('close', () => { audio.pause(); d.remove(); });
  const search = async (f) => {
    const out = $('#eleven', d), note = $('.vnote', d);
    out.innerHTML = '<li><div class="sk sk-line"></div></li>'; note.textContent = '';
    try {
      const r = await api(`/api/voices/search?${new URLSearchParams(new FormData(f))}`);
      out.innerHTML = r.voices.length ? r.voices.map((v) => row(v, 'elevenlabs')).join('') : '<li class="sub">Aucune voix.</li>';
      note.textContent = r.note || '';
    } catch (err) { out.innerHTML = ''; note.textContent = err.message; }
  };
  const f = $('.vsearch', d);
  if (f) { f.onsubmit = (e) => { e.preventDefault(); search(f); }; search(f); }
  d.onclick = async (e) => {
    const t = e.target;
    if (t.closest('[data-close]')) return close();
    const play = t.closest('.play[data-src]');
    if (play) {
      if (audio.dataset.src === play.dataset.src && !audio.paused) { audio.pause(); return; }
      audio.src = play.dataset.src; audio.dataset.src = play.dataset.src;
      play.textContent = '…'; audio.play().catch((err) => { $('.err', d).textContent = `Extrait indisponible : ${err.message}`; }).finally(() => { play.textContent = '▶'; });
      return;
    }
    const pick = t.closest('[data-pick]'), clear = t.closest('[data-clear]');
    if (!pick && !clear) return;
    try {
      await api('/api/voices', clear ? { who: id, clear: true } : { who: id, provider: pick.dataset.provider, voice: pick.dataset.pick, label: pick.dataset.label });
      close(); done();
    } catch (err) { $('.err', d).textContent = err.message; }
  };
  d.showModal();
}

// ---------------------------------------------------------------- generation
const sk = (n, cls = 'sk-line') => Array.from({ length: n }, (_, i) => `<div class="sk ${cls}" style="${cls === 'sk-line' ? `width:${92 - ((i * 17) % 30)}%` : ''}"></div>`).join('');
function stepPanel(title, state, filled, skeleton) {
  return `<section class="panel ${state === 'waiting' ? 'waiting' : ''}"><h2>${title}</h2>${filled ?? skeleton}</section>`;
}

async function pageJob(id) {
  let timer;
  let last = '';
  const draw = async () => {
    let j;
    try { j = await api(`/api/jobs/${id}`); } catch { view.innerHTML = '<p class="empty">Cette génération n\'existe plus (le studio a redémarré). <a class="link" href="#bibliotheque">Voir la bibliothèque</a></p>'; return; }
    const key = JSON.stringify({ ...j, elapsed: 0 });
    if (key === last) {  // nothing new: keep the page (a playing voice keeps playing), just tick the clock
      view.querySelectorAll('[data-clock]').forEach((el) => (el.textContent = time(j.elapsed)));
      if (j.state === 'running') timer = setTimeout(draw, 2500);
      return;
    }
    last = key;
    const st = Object.fromEntries(j.steps.map((s) => [s.id, s.state]));
    const steps = `<ol class="steps">${j.steps.map((s) => `<li data-state="${s.state}"><span class="dot"></span>${esc(s.label)}</li>`).join('')}</ol>`;
    let out;
    const small = ['retouche', 'miniature', 'refs', 'score', 'traduire', 'format', 'qc'].includes(j.kind);
    if (small && j.state === 'failed') {
      out = '';
    } else if (small) {
      out = stepPanel(j.kind === 'miniature' ? 'Nouvelle miniature' : j.kind === 'refs' ? 'Références remises dans la vidéo' : j.kind === 'traduire' ? 'Version traduite' : j.kind === 'format' ? 'Nouveau format' : j.kind === 'qc' ? 'Contrôle qualité' : j.kind === 'score' ? `Score : ${j.project?.score?.score ?? '…'}/100` : `Scène ${j.scene} retouchée`, j.state === 'done' ? 'done' : 'running',
        j.project ? `<div class="final"><img class="thumb" src="${j.project.poster}" alt="Miniature">
          <div><b>${esc(j.project.name)}</b><p><button class="primary" data-open="${esc(j.project.id)}">Ouvrir dans le montage</button></p>
          <a class="link" href="#video/${encodeURIComponent(j.project.id)}">${j.kind === 'score' ? 'Voir le score et le journal' : ['traduire', 'format'].includes(j.kind) ? 'Voir les versions' : 'Autre retouche'}</a></div></div>` : null,
        '<div class="final"><div class="sk sk-video"></div><div style="flex:1">' + sk(2) + '</div></div>');
    } else if (j.kind === 'style') {
      out = stepPanel('Fiche du style', j.state === 'done' ? 'done' : 'running', j.style ? `<div class="fiche">${md(j.style.fiche)}</div><a class="link" href="#styles">Mes styles</a>` : null, sk(5));
    } else if (j.kind === 'character') {
      out = stepPanel('Personnage', j.state === 'done' ? 'done' : 'running',
        j.state === 'done' && j.character ? `<div class="row">${who(j.character, 96)}<div><b>${esc(j.character)}</b><p class="sub">Prêt à jouer dans une vidéo.</p><a class="link" href="#nouveau">Faire une vidéo</a></div></div>` : null,
        `<div class="row"><div class="sk" style="width:96px;height:188px;border-radius:10px"></div><div style="flex:1">${sk(3)}</div></div>`);
    } else {
      const r = j.render;
      out = [
        stepPanel('Script', st.script, j.script ? `<p class="script">${esc(j.script)}</p>` : null, sk(6)),
        stepPanel('Voix', st.voix, j.voice && st.voix === 'done' ? `<audio controls preload="none" src="${j.voice}"></audio>` : null, '<div class="sk" style="height:40px;border-radius:20px"></div>'),
        stepPanel('Scènes', st.scene, j.scenes ? `<div class="scenes">${j.scenes.map((s, i) => `<div class="scene"><b>${i + 1}. ${esc(place(s.place))}</b><p>${esc(s.lines.join(' '))}</p></div>`).join('')}</div>${j.rhythm ? `<p class="sub" style="margin-top:10px">${esc(j.rhythm)}</p>` : ''}` : null,
          `<div class="scenes">${sk(6, 'sk-block')}</div>`),
        stepPanel('Rendu Blender 1080×1920', st.rendu, st.rendu === 'running' || st.rendu === 'done' ? `<div class="bar"><i style="width:${st.rendu === 'done' ? 100 : r ? Math.min(99, (r.done / r.total) * 100) : 2}%"></i></div>
          <p class="sub" style="margin-top:8px">${st.rendu === 'done' ? 'Terminé' : r ? `${r.done} plans sur ${r.total}` : 'Démarrage'} · <span data-clock>${time(j.elapsed)}</span> écoulées</p>` : null, sk(1)),
        stepPanel('Vidéo finale', st.montage, j.project ? `<div class="final"><video controls src="${j.project.video}" poster="${j.project.poster}"></video>
          <div><b>${esc(j.project.name)}</b><p class="sub">${time(j.project.duration)} · ${j.project.scenes} scènes</p><p><button class="primary" data-open="${esc(j.project.id)}">Ouvrir dans le montage</button></p></div></div>` : null,
          '<div class="final"><div class="sk sk-video"></div><div style="flex:1">' + sk(2) + '</div></div>'),
      ].join('');
    }
    const err = j.state === 'failed' ? `<section class="panel"><h2>Arrêté</h2><pre class="mono">${esc(j.error)}</pre></section>` : '';
    view.innerHTML = `<header class="head"><h1>${esc(j.kind === 'character' ? 'Nouveau personnage' : j.name)}</h1>
      <p class="sub">${j.state === 'running' ? `En cours · <span data-clock>${time(j.elapsed)}</span>` : j.state === 'done' ? 'Terminé' : 'Arrêté'}</p></header>
      <div class="gen">${steps}<div class="out">${err}${out}</div></div>`;
    view.onclick = (e) => { const c = e.target.closest('[data-open]'); if (c) openProject(c.dataset.open, c); };
    if (j.state === 'running') timer = setTimeout(draw, 2500);
  };
  watched.set('current', () => clearTimeout(timer));
  await draw();
}

// ---------------------------------------------------------------- Stats
// Postiz's labels, in French and in reading order; any other label follows as it comes
const METRICS = { Views: 'Vues', Impressions: 'Vues', Likes: 'J\'aime', Comments: 'Commentaires', Shares: 'Partages', Saves: 'Enregistrements', Followers: 'Abonnés' };
const fmt = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1).replace('.0', '')} M` : n >= 1e4 ? `${Math.round(n / 1e3)} k` : n.toLocaleString('fr-FR'));
async function pageStats() {
  view.innerHTML = `<h1>Stats</h1><p class="sub">Les chiffres de tes vidéos publiées, sur 30 jours.</p><div class="sk sk-line"></div><div class="sk sk-line"></div>`;
  const st = await api('/api/stats');
  const head = `<h1>Stats</h1><p class="sub">Les chiffres de tes vidéos publiées, sur 30 jours.</p>`;
  if (!st.configured) { view.innerHTML = `${head}<p class="empty">Ajoute ta clé Postiz sur la page <a href="#connexions">Connexions</a>.</p>`; return; }
  if (!st.rows.length) { view.innerHTML = `${head}<p class="empty">Aucune vidéo publiée pour l'instant. Publie depuis la page d'une vidéo.</p>`; return; }
  const labels = [...new Set(st.rows.flatMap((r) => Object.keys(r.metrics || {})))];
  const order = (l) => { const i = Object.keys(METRICS).indexOf(l); return i < 0 ? 99 : i; };
  labels.sort((a, b) => order(a) - order(b));
  view.innerHTML = `${head}<div class="panel"><table class="stats"><thead><tr><th>Vidéo</th><th>Où</th><th>Date</th>
    ${labels.map((l) => `<th class="num">${esc(METRICS[l] || l)}</th>`).join('')}</tr></thead><tbody>
    ${st.rows.map((r) => `<tr><td><a class="vid" href="#video/${encodeURIComponent(r.video)}"><img src="${r.poster}" alt="">${esc(r.name)}</a></td>
      <td>${esc(r.platform)}</td><td>${new Date(r.at).toLocaleDateString('fr-FR')}</td>
      ${r.error ? `<td class="err" colspan="${labels.length}">${esc(r.error)}</td>` : labels.map((l) => `<td class="num">${l in r.metrics ? fmt(r.metrics[l]) : '–'}</td>`).join('')}</tr>`).join('')}
    </tbody></table></div>
    <p class="sub">Le texte des commentaires n'est pas disponible par Postiz : seul leur nombre l'est.</p>`;
}

// ---------------------------------------------------------------- File d'attente
const STATE = { waiting: 'En attente', running: 'En cours', done: 'Terminée', failed: 'Échec' };
async function pageQueue() {
  const { items, paused, nuitDebut } = await api('/api/queue');
  const head = `<header class="head"><h1>File d'attente</h1><p class="sub">Les vidéos se font l'une après l'autre, même la nuit : laisse le studio ouvert. Ajoute-en depuis <a href="#nouveau">Nouvelle vidéo</a>.</p></header>`;
  const hours = Array.from({ length: 24 }, (_, h) => `<option value="${h}" ${h === nuitDebut ? 'selected' : ''}>${String(h).padStart(2, '0')}:00</option>`).join('');
  const night = `<p class="sub row"><label>Les gros travaux (long ou haute qualité) partent la nuit, à partir de <select id="nuit-debut" aria-label="Heure de début la nuit">${hours}</select></label></p>`;
  const onHour = () => { $('#nuit-debut').onchange = (e) => api('/api/reglages', { nuitDebut: Number(e.target.value) }).catch((err) => alert(err.message)); };
  if (!items.length) { view.innerHTML = `${head}${night}<p class="empty">La file est vide.</p>`; onHour(); return; }
  const waiting = items.filter((x) => x.state === 'waiting').length;
  view.innerHTML = `${head}${night}${paused ? `<div class="notice">En pause : ${esc(paused)}. Elle reprend toute seule ensuite.</div>` : ''}<p class="sub">${waiting} en attente${waiting ? ` · environ ${waiting * 25} min` : ''}</p><ol class="queue">${items.map((x) => {
    const p = x.progress, done = p ? p.steps.filter((s) => s.state === 'done').length : 0;
    return `<li class="panel q-${x.state}" data-id="${x.id}">
      <div class="q-main"><b>${esc(x.title || x.story.slice(0, 60))}</b><span class="state ${x.state === 'done' ? 'on' : ''}">${STATE[x.state]}</span>
        <small>${esc({ court: 'Court', moyen: 'Moyen', long: 'Long' }[x.mode])}${x.series ? ` · série ${esc(x.series)}` : ''}${x.cast.length ? ` · ${x.cast.map(esc).join(', ')}` : ''}${x.note ? ` · ${esc(x.note)}` : ''}</small>
        ${p ? `<div class="bar"><i style="width:${(done / p.steps.length) * 100}%"></i></div><small>${esc(p.steps.find((s) => s.state === 'running')?.label || '')}</small>` : ''}
        ${x.error ? `<pre class="err">${esc(x.error)}</pre>` : ''}</div>
      <div class="row">${x.state === 'waiting' ? `<label class="check"><input type="checkbox" data-nuit ${x.nuit ? 'checked' : ''}> Lancer cette nuit</label>` : ''}${x.state === 'waiting' ? '<button class="ghost" data-a="up" aria-label="Monter">↑</button><button class="ghost" data-a="down" aria-label="Descendre">↓</button>' : ''}
        ${x.state === 'done' && x.project ? `<a class="btn" href="#video/${encodeURIComponent(x.project)}">Voir</a>` : ''}
        ${x.state === 'running' && x.job ? `<a class="btn" href="#tache/${x.job}">Suivre</a>` : ''}
        ${x.state === 'failed' ? '<button data-a="retry">Réessayer</button>' : ''}
        ${x.state !== 'running' ? '<button class="ghost" data-a="remove">Retirer</button>' : ''}</div></li>`;
  }).join('')}</ol>`;
  onHour();
  view.onchange = async (e) => {
    if (!e.target.matches('[data-nuit]')) return;
    await api('/api/queue/change', { id: e.target.closest('[data-id]').dataset.id, action: e.target.checked ? 'nuit' : 'jour' }).catch((err) => alert(err.message));
    pageQueue();
  };
  view.onclick = async (e) => {
    const b = e.target.closest('button[data-a]'); if (!b) return;
    await api('/api/queue/change', { id: b.closest('[data-id]').dataset.id, action: b.dataset.a }).catch((err) => alert(err.message));
    pageQueue();
  };
  clearTimeout(pageQueue.t);
  if (items.some((x) => x.state === 'running' || x.state === 'waiting')) pageQueue.t = setTimeout(() => location.hash === '#file' && pageQueue(), 5000);
}

// ---------------------------------------------------------------- Calendrier
async function pageCalendar(params) {
  const month = params.get('mois') ? new Date(`${params.get('mois')}-01T00:00:00`) : new Date(new Date().getFullYear(), new Date().getMonth(), 1);
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = new Date(first); start.setDate(1 - ((first.getDay() + 6) % 7));  // the Monday on or before the 1st
  const end = new Date(start); end.setDate(start.getDate() + 42);
  const ym = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  const prev = new Date(first); prev.setMonth(prev.getMonth() - 1);
  const nextM = new Date(first); nextM.setMonth(nextM.getMonth() + 1);
  const title = first.toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' });
  view.innerHTML = `<header class="head"><h1>Calendrier</h1><p class="sub">Les publications programmées et publiées dans Postiz.</p></header><div class="sk sk-line"></div>`;
  const cal = await api(`/api/calendar?from=${start.toISOString()}&to=${end.toISOString()}`);
  if (!cal.configured) { view.innerHTML = `<header class="head"><h1>Calendrier</h1></header><p class="empty">Connecte Postiz dans <a href="#connexions">Connexions</a> pour voir tes publications.</p>`; return; }
  const day = (d) => d.toDateString();
  const today = day(new Date());
  const cells = Array.from({ length: 42 }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return d; });
  view.innerHTML = `<header class="head cal-head"><h1>Calendrier</h1>
    <div class="row"><a class="btn ghost" href="#calendrier?mois=${ym(prev)}" aria-label="Mois précédent">‹</a><b class="cal-title">${esc(title)}</b><a class="btn ghost" href="#calendrier?mois=${ym(nextM)}" aria-label="Mois suivant">›</a><a class="btn ghost" href="#calendrier">Aujourd'hui</a></div></header>
    <div class="cal">${['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.'].map((d) => `<div class="cal-dow">${d}</div>`).join('')}
    ${cells.map((d) => {
      const posts = cal.posts.filter((x) => day(new Date(x.at)) === day(d));
      return `<div class="cal-day${d.getMonth() !== first.getMonth() ? ' out' : ''}${day(d) === today ? ' today' : ''}"><span class="n">${d.getDate()}</span>
        ${posts.map((x) => `<div class="cal-post ${/error|fail/i.test(x.state || '') ? 'bad' : /publish/i.test(x.state || '') ? 'done' : ''}" title="${esc(x.text)}">
          <b>${new Date(x.at).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })}</b> ${esc(x.platform)}${x.url ? ` <a href="${esc(x.url)}" target="_blank" rel="noopener">↗</a>` : ''}</div>`).join('')}</div>`;
    }).join('')}</div>
    <p class="sub">${cal.posts.length} publication(s) sur la période. Pour programmer : page d'une vidéo › Publier.</p>`;
}

// ---------------------------------------------------------------- Connexions
const state = (on) => `<span class="state ${on ? 'on' : ''}">${on ? 'Réglé' : 'Non réglé'}</span>`;
async function pageAccounts(note) {
  const a = await api('/api/accounts');
  const c = a.claude.login;
  // one panel per setting: empty fields keep what is stored, which is never sent back here
  const panel = (s, title, help, fields, extra = '') => `<section class="panel acc" data-s="${s}"><h2>${title} ${state(a[s].connected)}</h2>
    <p class="sub">${help}</p>
    <form class="col" data-a="save">${fields.map(([f, label, secret]) => `<label class="field"><span>${label}</span>
      <input name="${f}" ${secret ? 'type="password"' : ''} autocomplete="off" spellcheck="false" placeholder="${a[s].set[f] ? 'Enregistré (vide : inchangé)' : ''}"></label>`).join('')}
      <div class="row"><button type="button" class="ghost" data-a="test">Tester</button><button class="primary">Enregistrer</button><button type="button" class="ghost" data-a="logout">Effacer</button></div></form>${extra}</section>`;
  view.innerHTML = `<header class="head"><h1>Connexions</h1><p class="sub">Tous les réglages du studio. Ils restent sur ce PC, hors du dépôt, et ne sont jamais réaffichés.</p></header>
  <div class="accounts">
  <section class="panel acc" data-s="claude"><h2>Claude ${state(a.claude.connected)}</h2>
    <p class="sub">Écrit les scripts et la mise en scène. Obligatoire pour générer.</p>
    <div class="row"><button class="ghost" data-a="test">Tester</button><button class="primary" data-a="login">Se connecter</button><button class="ghost" data-a="logout">Effacer</button></div>
    ${c.running ? `<p>Une page d'autorisation s'est ouverte dans ton navigateur : clique <b>Autoriser</b>.${c.url ? ` Si rien ne s'est ouvert, <a href="${esc(c.url)}" target="_blank" rel="noopener">ouvre ce lien</a>.` : ''}</p>
      ${c.asksCode ? `<form class="row" data-a="code"><input name="code" autocomplete="off" aria-label="Code d'autorisation" placeholder="Code affiché après Autoriser (si demandé)"><button>Valider</button></form>` : ''}` : ''}
    ${c.failed ? '<p class="err">La connexion n\'a pas abouti. Réessaie.</p>' : ''}</section>

  ${panel('elevenlabs', 'ElevenLabs', 'Les vraies voix des personnages. Clé dans ElevenLabs › Developers › API Keys.', [['key', 'Clé API', true]])}
  ${panel('postiz', 'Postiz', 'Publie sur TikTok, Instagram et YouTube, et donne les stats. Les réseaux se connectent dans Postiz.',
    [['url', 'Adresse de l\'API (…/api/public/v1)'], ['key', 'Clé API (Réglages › API publique)', true]])}
  ${panel('youtube', 'YouTube', 'Lire les commentaires et la rétention de ta chaîne.', [['clientId', 'ID client Google'], ['clientSecret', 'Code secret du client', true]],
    `${a.youtube.set.clientId && !a.youtube.connected ? '<div class="row"><button class="primary" data-a="start">Se connecter avec Google</button></div>' : ''}
    <details><summary>Une seule fois : créer ton ID client Google (5 min)</summary><ol class="guide">
          <li>Ouvre <a href="https://console.cloud.google.com/projectcreate" target="_blank" rel="noopener">Google Cloud</a> et crée un projet (nom au choix).</li>
          <li>Dans <b>API et services › Bibliothèque</b>, active <b>YouTube Data API v3</b> et <b>YouTube Analytics API</b>.</li>
          <li>Dans <b>Écran de consentement OAuth</b> : type Externe, puis ajoute ton adresse Google dans <b>Utilisateurs test</b>.</li>
          <li>Dans <b>Identifiants › Créer › ID client OAuth</b> : type <b>Application Web</b>, URI de redirection autorisée :<br><code>${esc(a.youtube.redirect)}</code></li>
          </ol></details>`)}
  ${panel('instagram', 'Instagram', 'Lire les commentaires de tes Reels (compte Professionnel relié à une page Facebook).', [['userId', 'Identifiant du compte Instagram Business'], ['token', 'Jeton longue durée', true]],
    `<details><summary>Comment obtenir l'identifiant et le jeton</summary><ol class="guide">
          <li>Sur <a href="https://developers.facebook.com/apps" target="_blank" rel="noopener">Meta for Developers</a>, crée une app de type Business et ajoute le produit <b>Instagram</b>.</li>
          <li>Dans l'<b>Explorateur de l'API Graph</b>, génère un jeton avec <code>instagram_basic</code>, <code>instagram_manage_comments</code>, <code>pages_show_list</code>, puis prolonge-le (jeton longue durée, 60 jours).</li>
          <li>L'identifiant est celui du compte Instagram Business (requête <code>me/accounts?fields=instagram_business_account</code>).</li></ol></details>`)}
  ${panel('freesound', 'Freesound', 'Sons libres (CC0, CC BY) cherchés pour les références. Clé gratuite sur freesound.org/apiv2/apply.', [['key', 'Clé API', true]])}
  ${panel('sauvegarde', 'Sauvegarde', 'Copie de tes projets sur ton serveur, par SSH (clé sans phrase de passe). Désactivée tant que rien n\'est réglé.',
    [['server', 'Serveur (nom ou adresse)'], ['user', 'Utilisateur'], ['key', 'Chemin de la clé SSH sur ce PC'], ['dir', 'Dossier distant (avec « studio-tiktok »)']])}
  ${panel('donnees', 'Dossier de données', 'Moteur 3D, banques gratuites, journaux. Sans réglage : le dossier habituel. Rien n\'est déplacé.', [['dir', 'Chemin complet']])}

  <section class="panel acc"><h2>TikTok <span class="state">Publication par Postiz</span></h2>
    <p class="sub">La publication et les stats TikTok passent par Postiz. Lire les commentaires TikTok demande un compte TikTok Business et l'accès à son API : <a href="https://business-api.tiktok.com/portal" target="_blank" rel="noopener">en savoir plus</a>.</p></section>
  </div>
  <section class="panel" id="composants"><h2>Composants</h2><p class="sub">Vérification…</p></section>`;
  pageComposants();

  const out = (el, html) => { let o = el.querySelector('.out'); if (!o) { o = document.createElement('div'); o.className = 'out'; o.setAttribute('role', 'status'); el.append(o); } o.innerHTML = html; };
  if (note) out($(`[data-s="${note[0]}"]`), `<p class="ok">${esc(note[1])}</p>`);
  const run = async (el, action, body = {}) => {
    el.querySelector('.out')?.remove();
    el.querySelectorAll('button').forEach((b) => { b.disabled = true; });
    try {
      const r = await api(`/api/accounts/${el.dataset.s}/${action}`, body);
      if (r.url && action === 'start') { location.href = r.url; return; }
      if (action === 'login' || action === 'code') watchClaude();
      if (action !== 'test') return await pageAccounts(r.saved && [el.dataset.s, r.saved]);
      if (r.accounts) out(el, r.accounts.length ? `<ul class="found">${r.accounts.map((x) => `<li><b>${esc(x.platform)}</b> ${esc(x.name)}${x.reconnect ? ' <span class="err">à reconnecter dans Postiz</span>' : ''}</li>`).join('')}</ul>` : '<p>Aucun réseau connecté dans Postiz.</p>');
      else out(el, `<p class="ok">${esc(r.found)}</p>`);
    } catch (err) { out(el, `<p class="err">${esc(err.message)}</p>`); }
    el.querySelectorAll('button').forEach((b) => { b.disabled = false; });
  };
  view.onclick = (e) => {
    const b = e.target.closest('button[data-a]'); if (!b) return;
    const el = b.closest('[data-s]'), f = b.closest('form');
    if (b.dataset.a === 'logout' && !confirm('Effacer ? Ce réglage sera retiré de ce PC.')) return;
    run(el, b.dataset.a, f ? Object.fromEntries(new FormData(f)) : {});
  };
  view.onsubmit = (e) => {
    e.preventDefault();
    const f = e.target;
    run(f.closest('[data-s]'), f.dataset.a, Object.fromEntries(new FormData(f)));
  };
}
async function pageComposants(maj, note) {
  const el = $('#composants'); if (!el) return;
  const niveaux = { obligatoire: 'Obligatoire', leger: 'Facultatif', lourd: 'Facultatif, lourd' };
  let list;
  try { list = await api(`/api/composants${maj ? '?maj=1' : ''}`); } catch (e) { el.innerHTML = `<h2>Composants</h2><p class="err">${esc(e.message)}</p>`; return; }
  el.innerHTML = `<h2>Composants</h2><p class="sub">La même liste que l'installateur. Windows peut demander ton accord.</p>
    ${note || ''}<ul class="found">${list.map((c) => `<li>${esc(c.nom)} · ${niveaux[c.niveau]} · <strong>${!c.installe ? 'manquant' : c.maj ? 'mise à jour disponible' : 'installé'}</strong>
      ${!c.installe || c.maj ? `<button type="button" class="ghost" data-id="${esc(c.id)}" data-maj="${c.maj ? 1 : ''}" aria-label="${c.maj ? 'Mettre à jour' : 'Installer'} ${esc(c.nom)}">${c.maj ? 'Mettre à jour' : 'Installer'}</button>` : ''}</li>`).join('')}</ul>
    <button type="button" class="ghost" data-maj-list>Chercher les mises à jour</button>`;
  el.querySelector('[data-maj-list]').onclick = (e) => { e.target.disabled = true; e.target.textContent = 'Recherche…'; pageComposants(true); };
  el.querySelectorAll('button[data-id]').forEach((b) => { b.onclick = async () => {
    el.querySelectorAll('button').forEach((x) => { x.disabled = true; });
    b.textContent = 'Installation…';
    try {
      let job = await api('/api/composants', { id: b.dataset.id, maj: Boolean(b.dataset.maj) });
      while (job.state === 'running') { await new Promise((r) => setTimeout(r, 2000)); job = await api(`/api/jobs/${job.id}`); }
      pageComposants(false, job.state === 'done' ? '' : `<p class="err">${esc(job.error || 'échec')}</p>`);
    } catch (e) { pageComposants(false, `<p class="err">${esc(e.message)}</p>`); }
  }; });
}
function watchClaude() {
  clearInterval(watchClaude.t);
  watchClaude.t = setInterval(async () => {
    if (location.hash !== '#connexions') return clearInterval(watchClaude.t);
    const a = await api('/api/accounts').catch(() => null);
    if (a && (a.claude.connected || !a.claude.login.running)) { clearInterval(watchClaude.t); pageAccounts(); }
  }, 2000);
}

// ---------------------------------------------------------------- Références: the person's own songs, meme sounds and pictures
const isImage = (f) => /\.(png|jpe?g|webp|gif)$/i.test(f);
async function pageRefs() {
  const list = await api('/api/refs');
  view.innerHTML = `<header class="head"><h1>Références</h1><p class="sub">Tes musiques, sons de mèmes et images. Quand une histoire en parle, le studio en met un court extrait (2,5 s, sous la voix) ou l'image 2 s. Une musique n'est jamais téléchargée : ajoute ton fichier, ou le son officiel dans TikTok au moment de publier.</p></header>
    <form class="panel compose-ref" id="f-ref">
      <label class="drop" id="ref-drop"><input type="file" name="file" accept=".mp3,.wav,.m4a,.png,.jpg,.jpeg,.webp" hidden><b id="ref-file">Dépose un fichier ou clique</b><small>mp3, wav, m4a, png, jpg, webp</small></label>
      <div class="col"><label class="field"><span>Nom</span><input name="name" required maxlength="80" placeholder="Artiste – Titre, ou « vine boom »"></label>
        <label class="field"><span>Mots-clés <em>séparés par des virgules</em></span><input name="tags" maxlength="200" placeholder="mème, boum, chute"></label>
        <div class="actions"><button class="primary">Ajouter</button><span class="err" role="alert"></span></div></div></form>
    <h2 class="section-title">Bibliothèque <small>${list.length}</small></h2>
    ${list.length ? `<div class="ref-list">${list.slice().reverse().map((r) => `<article class="panel ref-item">
      ${isImage(r.file) ? `<img src="/refs/${encodeURIComponent(r.file)}" alt="${esc(r.name)}">` : `<audio controls preload="none" src="/refs/${encodeURIComponent(r.file)}"></audio>`}
      <div><b>${esc(r.name)}</b><small>${esc([...(r.tags || []).filter((t) => t !== 'auto'), r.source, r.license, r.credit && `crédit : ${r.credit}`].filter(Boolean).join(' · '))}</small></div>
      <button class="ghost" data-del="${esc(r.id)}" aria-label="Supprimer ${esc(r.name)}">Supprimer</button></article>`).join('')}</div>`
    : '<p class="empty">Rien pour l\'instant. Ajoute un son ou une image.</p>'}`;
  const f = $('#f-ref'), drop = $('#ref-drop');
  let file = null;
  const pick = (x) => { file = x; $('#ref-file').textContent = x ? x.name : 'Dépose un fichier ou clique'; if (x && !f.name.value) f.name.value = x.name.replace(/\.[^.]+$/, ''); };
  f.file.onchange = () => pick(f.file.files[0]);
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove('over'); pick(e.dataTransfer.files[0]); };
  f.onsubmit = async (e) => {
    e.preventDefault();
    $('.err', f).textContent = '';
    if (!file) { $('.err', f).textContent = 'Choisis un fichier.'; return; }
    try { await upload('/api/refs/upload', file, { name: f.name.value, tags: f.tags.value }); await pageRefs(); }
    catch (err) { $('.err', f).textContent = err.message; }
  };
  view.onclick = async (e) => {
    const b = e.target.closest('[data-del]'); if (!b) return;
    if (!confirm('Supprimer ce fichier de tes références ?')) return;
    await api('/api/refs/remove', { id: b.dataset.del }); await pageRefs();
  };
}

// ---------------------------------------------------------------- routing
async function route() {
  const turn = (route.turn = (route.turn || 0) + 1);
  watched.get('current')?.(); watched.delete('current');
  const [path, query] = (location.hash.slice(1) || 'nouveau').split('?');
  const [page, arg] = path.split('/');
  const params = new URLSearchParams(query || '');
  document.querySelectorAll('[data-nav]').forEach((a) => a.toggleAttribute('aria-current', false));
  const nav = { nouveau: 'nouveau', bibliotheque: 'bibliotheque', serie: 'bibliotheque', video: 'bibliotheque', personnages: 'personnages', references: 'references', styles: 'styles', stats: 'stats', connexions: 'connexions', file: 'file', calendrier: 'calendrier' }[page];
  $(`[data-nav="${nav}"]`)?.setAttribute('aria-current', 'page');
  view.onclick = null; view.onsubmit = null; view.onchange = null;
  try {
    if (page === 'bibliotheque') await pageLibrary();
    else if (page === 'video') await pageVideo(decodeURIComponent(arg));
    else if (page === 'serie') await pageSeries(decodeURIComponent(arg));
    else if (page === 'personnages') await pageCast();
    else if (page === 'references') await pageRefs();
    else if (page === 'styles') await pageStyles();
    else if (page === 'stats') await pageStats();
    else if (page === 'connexions') await pageAccounts();
    else if (page === 'file') await pageQueue();
    else if (page === 'calendrier') await pageCalendar(params);
    else if (page === 'tache') await pageJob(arg);
    else await pageNew(params);
  // a page left before it finished loading fails late: its error must not cover the page shown now
  } catch (err) { if (turn === route.turn) view.innerHTML = `<p class="empty">Erreur : ${esc(err.message)}</p>`; }
  view.focus({ preventScroll: true });
}
addEventListener('hashchange', route);
route();
railJobs();
