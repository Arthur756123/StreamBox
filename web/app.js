'use strict';

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const escapeHTML = (value = '') => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const fmtTime = seconds => {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
  return h ? `${h}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}` : `${m}:${String(s).padStart(2,'0')}`;
};
const pct = value => `${Math.round(Math.max(0, Math.min(1, Number(value) || 0)) * 100)}%`;

let state = null;
let currentView = 'home';
let currentShowId = null;
let selectedSeason = null;
let selectedOtherGenre = null;
let selectedOtherCreator = null;
let searchTerm = '';
let playerItem = null;
let playerVariant = 0;
let lastProgressWrite = 0;
let resumePosition = 0;
let initialSeekDone = false;
let hideControlsTimer = null;
let clickTimer = null;
let toastTimer = null;
let centerTimer = null;
let externalTracks = [];
let nativeFullscreen = false;
let metadataListener = null;
let ignoreNextPauseProgress = false;
let autoAdaptTimer = null;
let lastAutoAdapt = 0;
const MIN_STARTUP_SPLASH_MS = 2400;
let startupSplashStartedAt = performance.now();

const video = $('#video');
const player = $('#player');

async function api(path, method = 'GET', data = undefined) {
  const options = {method, headers: {}};
  if (data !== undefined) {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || `Fout ${response.status}`);
  return payload;
}

function showToast(message) {
  const toast = $('#toast');
  toast.textContent = message;
  toast.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.add('hidden'), 2600);
}

const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
function updateStartupSplash(payload = {}) {
  const progress = Math.max(3, Math.min(100, Number(payload.loadingProgress) || 3));
  $('#startupProgressBar').style.width = `${progress}%`;
  $('#startupProgressPercent').textContent = `${Math.round(progress)}%`;
  $('#startupMessage').textContent = payload.loadingMessage || 'StreamBox wordt voorbereid…';
  $('#startupProgressLabel').textContent = progress < 10 ? 'Voorbereiden' : progress < 90 ? 'Bibliotheek laden' : 'Afronden';
}
function showStartupSplash(message = 'StreamBox wordt voorbereid…') {
  startupSplashStartedAt = performance.now();
  $('#startupSplash').classList.remove('hidden');
  updateStartupSplash({loadingProgress: 5, loadingMessage: message});
}
async function hideStartupSplash() {
  const elapsed = performance.now() - startupSplashStartedAt;
  if (elapsed < MIN_STARTUP_SPLASH_MS) await delay(MIN_STARTUP_SPLASH_MS - elapsed);
  $('#startupSplash').classList.add('hidden');
}
function formatBytes(value) {
  const bytes = Math.max(0, Number(value) || 0);
  return bytes >= 1024 * 1024 * 1024 ? `${(bytes / (1024 ** 3)).toFixed(2)} GB` : `${(bytes / (1024 ** 2)).toFixed(1)} MB`;
}
async function waitForScan(operation, fallbackMessage = 'Bibliotheek wordt gescand…') {
  showStartupSplash(fallbackMessage);
  let settled = false, result, failure;
  Promise.resolve(operation).then(value => { result = value; settled = true; }, error => { failure = error; settled = true; });
  await delay(120);
  while (!settled) {
    await delay(260);
    try {
      const status = await api('/api/state');
      updateStartupSplash(status);
    } catch (_) { /* operation promise reports the useful error */ }
  }
  if (failure) { hideStartupSplash(); throw failure; }
  if (result && result.loading === false) updateStartupSplash(result);
  await delay(240);
  hideStartupSplash();
  return result;
}

function posterCard(item, options = {}) {
  const otherMedia = item.kind === 'other-media';
  const landscape = item.kind === 'episode' || otherMedia || options.landscape;
  const image = item.poster || item.thumbnail || item.backdrop || '';
  const progress = item.progress || {};
  const hasProgress = !progress.completed && progress.positionMs > 30000 && progress.durationMs > 0;
  const label = item.kind === 'episode' ? `${item.showTitle || ''} · S${item.season} E${item.episode}` :
    item.kind === 'series' ? `${item.episodeCount || 0} afleveringen` :
    otherMedia ? `${item.genre || 'Andere media'} · ${item.creator || 'Onbekende maker'}` : (item.kind === 'movie' ? 'Film' : '');
  const cardTitle = item.kind === 'episode' ? `${item.showTitle || ''} · ${item.title}` : item.title;
  return `<article class="poster-card ${landscape ? 'landscape' : ''} ${otherMedia ? 'other-media-card' : ''}" data-action="open-item" data-id="${escapeHTML(item.id)}" data-kind="${escapeHTML(item.kind || '')}" data-resume="${options.resume ? '1' : '0'}" tabindex="0" role="button" aria-label="${escapeHTML(cardTitle)}">
    <div class="poster-art">${image ? `<img src="${escapeHTML(image)}" alt="${escapeHTML(cardTitle)}" loading="lazy" onerror="this.remove()">` : `<div class="poster-fallback">${escapeHTML((item.title || 'S').slice(0,1).toUpperCase())}</div>`}
      ${item.watched || progress.completed ? '<span class="watched-chip">✓ Bekeken</span>' : ''}
      ${item.durationMs > 0 ? `<span class="duration-badge">${fmtTime(item.durationMs / 1000)}</span>` : ''}
      ${item.isRemote ? `<span class="source-chip" title="Gestreamd vanaf ${escapeHTML(item.sourceDevice || 'ander apparaat')}">↗ NETWERK</span>` : ''}
      ${hasProgress ? `<div class="progress-track"><div class="progress-fill" style="width:${pct(progress.fraction)}"></div></div>` : ''}
      <div class="card-shade"><span>${item.kind === 'episode' ? '▶  Aflevering bekijken' : item.kind === 'series' ? 'Open serie' : '▶  Afspelen'}</span></div>
    </div>
    <div class="card-title">${escapeHTML(cardTitle || 'Onbekende titel')}</div>
    <div class="card-subtitle">${escapeHTML(label)}</div>
    ${hasProgress && options.resume ? `<div class="resume-time">Verder vanaf ${fmtTime(progress.positionMs / 1000)}</div>` : ''}
  </article>`;
}

function mediaRow(title, items, subtitle = '', cardOptions = {}) {
  if (!items || !items.length) return '';
  const id = `row-${Math.random().toString(36).slice(2,9)}`;
  return `<section class="media-row"><div class="row-heading"><div><h2>${escapeHTML(title)}</h2>${subtitle ? `<p>${escapeHTML(subtitle)}</p>` : ''}</div><div class="row-controls"><button class="row-arrow" data-action="scroll-row" data-target="${id}" data-dir="-1" aria-label="Vorige">‹</button><button class="row-arrow" data-action="scroll-row" data-target="${id}" data-dir="1" aria-label="Volgende">›</button></div></div><div class="row-track" id="${id}">${items.map(item => posterCard(item, cardOptions)).join('')}</div></section>`;
}

function heroMarkup(item) {
  if (!item) return '';
  const image = item.backdrop || item.poster || '';
  let playItem = item;
  let meta = item.kind === 'series' ? `${item.seasons?.length || 0} seizoenen · ${item.episodeCount || 0} afleveringen` :
    item.kind === 'other-media' ? `${item.genre || 'Andere media'} · ${item.creator || 'Eigen collectie'}` : 'Lokale film';
  if (item.kind === 'series' && item.latestEpisode) {
    playItem = item.latestEpisode;
    meta = `Verder kijken · Seizoen ${playItem.season}, aflevering ${playItem.episode}`;
  } else if (item.kind === 'series' && item.seasons?.length) {
    playItem = firstUnwatchedEpisode(item) || item;
  }
  const resumeAvailable = !!(playItem.progress?.positionMs > 30000 && !playItem.progress?.completed);
  return `<div class="hero" style="${image ? `--hero-image:url('${escapeHTML(image)}')` : ''}"><div class="hero-content">
    <div class="hero-kicker"><span class="mini-mark">▰</span> STREAMBOX ORIGINAL COLLECTION</div>
    <h1>${escapeHTML(item.title || 'Ontdek je bibliotheek')}</h1>
    <div class="hero-meta"><span class="meta-pill">${item.kind === 'series' ? 'SERIE' : item.kind === 'other-media' ? 'ANDERE MEDIA' : 'FILM'}</span><span>${escapeHTML(meta)}</span></div>
    <p class="hero-description">${item.kind === 'series' ? `Duik opnieuw in ${escapeHTML(item.title)}. Al je seizoenen en afleveringen staan klaar in je persoonlijke bibliotheek.` : item.kind === 'other-media' ? `Bekijk ${escapeHTML(item.title)} van ${escapeHTML(item.creator || 'deze maker')} binnen ${escapeHTML(item.genre || 'Andere media')}.` : `Bekijk ${escapeHTML(item.title)} vanuit je eigen collectie.`}</p>
    <div class="hero-actions"><button class="primary-btn" data-action="hero-play" data-id="${escapeHTML(playItem.id)}" data-resume="${resumeAvailable ? '1' : '0'}">▶ <span>${resumeAvailable ? 'Verder kijken' : 'Nu afspelen'}</span></button>${item.kind === 'series' ? `<button class="secondary-btn" data-action="detail" data-id="${escapeHTML(item.id)}">ⓘ Meer informatie</button>` : `<button class="secondary-btn" data-action="favorite" data-id="${escapeHTML(item.id)}">${item.favorite ? '♥ In mijn lijst' : '＋ Mijn lijst'}</button>`}</div>
  </div></div>`;
}

function renderHome() {
  const hero = $('#hero'), rows = $('#contentRows'), empty = $('#libraryEmpty');
  $('#listingView').classList.add('hidden'); $('#detailView').classList.add('hidden'); $('#searchView').classList.add('hidden');
  if (!state?.configured) {
    hero.classList.add('hidden'); rows.classList.add('hidden'); empty.classList.remove('hidden');
    return;
  }
  empty.classList.add('hidden'); hero.classList.remove('hidden'); rows.classList.remove('hidden');
  hero.innerHTML = heroMarkup(state.featured);
  const fragments = [];
  fragments.push(mediaRow('Verder kijken', state.continueWatching.map(x => ({...x, kind:x.kind, thumbnail:x.thumbnail || x.poster})), 'Ga verder waar je gebleven was', {resume:true}));
  fragments.push(mediaRow('Recent bekeken', state.recentlyWatched.map(x => ({...x, thumbnail:x.thumbnail || x.poster})), 'Je laatst afgespeelde titels'));
  fragments.push(mediaRow('Mijn lijst', state.favorites, 'Opgeslagen om later te bekijken'));
  fragments.push(mediaRow('Series', state.series.map(s => ({...s, kind:'series'}))));
  fragments.push(mediaRow('Films', state.movies));
  if (state.otherMedia?.length) {
    const genreCards = state.otherMedia.map(genre => otherCollectionCard({
      name: genre.name, artwork: genre.artwork,
      subtitle: `${genre.creators.length} creators · ${genre.itemCount} videos`,
      action: 'select-other-genre',
    })).join('');
    fragments.push(`<section class="media-row home-other-genres"><div class="row-heading"><div><h2>Other media</h2><p>${state.otherMedia.length} genres · ${state.counts.otherMedia || 0} videos</p></div><button class="text-control" data-action="home-other-media">Browse all ›</button></div><div class="collection-grid home-genre-grid">${genreCards}</div></section>`);
  }
  if (!fragments.join('').trim()) fragments.push('<div class="empty-row">Nog geen video’s gevonden. Controleer de bibliotheekmap via Instellingen.</div>');
  rows.innerHTML = fragments.join('');
}

function otherCollectionCard({name, artwork, subtitle, action, genre = ''}) {
  const image = artwork || '';
  const attributes = `data-action="${action}" data-name="${escapeHTML(name)}"${genre ? ` data-genre="${escapeHTML(genre)}"` : ''}`;
  return `<article class="collection-card" ${attributes} tabindex="0" role="button" aria-label="${escapeHTML(name)} openen">
    <div class="collection-art">${image ? `<img src="${escapeHTML(image)}" alt="${escapeHTML(name)}" loading="lazy" onerror="this.parentElement.classList.add('no-artwork');this.remove()">` : ''}<div class="collection-art-fallback"><span>${escapeHTML((name || '•').slice(0,1).toUpperCase())}</span></div><div class="collection-card-shade"><strong>${escapeHTML(name)}</strong><span>Openen <b>›</b></span></div></div>
    <div class="collection-card-title">${escapeHTML(name)}</div>
    <div class="collection-card-subtitle">${escapeHTML(subtitle || '')}</div>
  </article>`;
}

function renderOtherMediaListing() {
  const view = $('#listingView');
  const genres = state.otherMedia || [];
  const total = state.counts.otherMedia || 0;
  const selectedGenre = genres.find(genre => genre.name === selectedOtherGenre) || null;
  if (!selectedGenre) {
    selectedOtherGenre = null;
    selectedOtherCreator = null;
    const cards = genres.map(genre => otherCollectionCard({
      name: genre.name,
      artwork: genre.artwork,
      subtitle: `${genre.creators.length} creators · ${genre.itemCount} video’s`,
      action: 'select-other-genre',
    })).join('');
    view.innerHTML = `<div class="page-heading other-page-heading"><div><p class="eyebrow">JOUW COLLECTIE</p><h1>Andere media</h1><p>${genres.length} genres · ${total} video’s · ${state.counts.otherMediaWatched || 0} bekeken</p></div></div>${cards ? `<div class="collection-grid">${cards}</div>` : '<p class="empty-row">Nog geen genres gevonden. Maak genre-mappen aan onder Andere media en vernieuw je bibliotheek.</p>'}`;
    return;
  }

  const selectedCreator = selectedGenre.creators.find(creator => creator.name === selectedOtherCreator) || null;
  if (!selectedCreator) {
    selectedOtherCreator = null;
    const cards = selectedGenre.creators.map(creator => otherCollectionCard({
      name: creator.name,
      artwork: creator.artwork,
      subtitle: `${creator.itemCount} video’s · ${creator.watchedCount} bekeken`,
      action: 'select-other-creator',
      genre: selectedGenre.name,
    })).join('');
    view.innerHTML = `<div class="other-breadcrumbs"><button class="back-link" data-action="other-back-to-genres">‹ Alle genres</button><span>Andere media</span><span>›</span><strong>${escapeHTML(selectedGenre.name)}</strong></div>
      <div class="page-heading other-page-heading"><div><p class="eyebrow">GENRE</p><h1>${escapeHTML(selectedGenre.name)}</h1><p>${selectedGenre.creators.length} creators · ${selectedGenre.itemCount} video’s · ${selectedGenre.watchedCount} bekeken</p></div></div>
      ${cards ? `<div class="collection-grid">${cards}</div>` : '<p class="empty-row">In dit genre zijn nog geen creators of video’s gevonden.</p>'}`;
    return;
  }

  const creatorBanner = selectedCreator.artwork ? `<div class="creator-feature-art"><img src="${escapeHTML(selectedCreator.artwork)}" alt="${escapeHTML(selectedCreator.name)}" onerror="this.parentElement.remove()"></div>` : '';
  const videos = selectedCreator.items || [];
  view.innerHTML = `<div class="other-breadcrumbs"><button class="back-link" data-action="other-back-to-creators">‹ Creators</button><span>Andere media</span><span>›</span><button class="breadcrumb-button" data-action="other-back-to-genres">${escapeHTML(selectedGenre.name)}</button><span>›</span><strong>${escapeHTML(selectedCreator.name)}</strong></div>
    ${creatorBanner}
    <div class="page-heading other-page-heading"><div><p class="eyebrow">${escapeHTML(selectedGenre.name)}</p><h1>${escapeHTML(selectedCreator.name)}</h1><p>${videos.length} video’s · ${selectedCreator.watchedCount} bekeken · ${selectedGenre.name}</p></div><button class="secondary-btn random-media-button" data-action="random-other-media" data-genre="${escapeHTML(selectedGenre.name)}" data-creator="${escapeHTML(selectedCreator.name)}" ${videos.length ? '' : 'disabled'}>⤨ Willekeurige video</button></div>
    <div class="poster-grid other-video-grid">${videos.map(item => posterCard(item, {landscape:true})).join('') || '<p class="empty-row">Deze creator heeft nog geen video’s.</p>'}</div>`;
}

function renderListing(kind) {
  currentView = kind;
  $('#hero').classList.add('hidden'); $('#contentRows').classList.add('hidden'); $('#libraryEmpty').classList.add('hidden');
  $('#detailView').classList.add('hidden'); $('#searchView').classList.add('hidden');
  const view = $('#listingView'); view.classList.remove('hidden');
  if (kind === 'other-media') {
    renderOtherMediaListing();
  } else {
    const title = kind === 'series' ? 'Series' : kind === 'movies' ? 'Films' : 'Mijn lijst';
    let items = kind === 'series' ? state.series.map(s => ({...s, kind:'series'})) : kind === 'movies' ? state.movies : state.favorites;
    view.innerHTML = `<div class="page-heading"><div><h1>${title}</h1><p>${items.length} ${kind === 'series' ? 'series' : kind === 'movies' ? 'films' : 'opgeslagen titels'}</p></div></div><div class="poster-grid">${items.map(item => posterCard(item)).join('') || '<p class="empty-row">Hier staat nog niets.</p>'}</div>`;
  }
  updateNav();
}

function renderSearch(term) {
  const q = term.trim().toLocaleLowerCase('nl');
  if (!q) { return renderHome(); }
  currentView = 'search';
  $('#hero').classList.add('hidden'); $('#contentRows').classList.add('hidden'); $('#libraryEmpty').classList.add('hidden'); $('#listingView').classList.add('hidden'); $('#detailView').classList.add('hidden');
  const results = [];
  for (const movie of state.movies) if (movie.title.toLocaleLowerCase('nl').includes(q)) results.push(movie);
  for (const show of state.series) {
    if (show.title.toLocaleLowerCase('nl').includes(q)) results.push({...show, kind:'series'});
    for (const season of show.seasons) for (const episode of season.episodes) {
      if (episode.title.toLocaleLowerCase('nl').includes(q)) results.push(episode);
    }
  }
  for (const item of state.otherMediaItems || []) {
    const searchable = `${item.title} ${item.genre || ''} ${item.creator || ''}`.toLocaleLowerCase('nl');
    if (searchable.includes(q)) results.push(item);
  }
  const view = $('#searchView'); view.classList.remove('hidden');
  view.innerHTML = `<div class="page-heading"><div><h1>Zoekresultaten</h1><p>${results.length} resultaten voor “${escapeHTML(term)}”</p></div></div><div class="poster-grid">${results.map(item => posterCard(item)).join('') || '<p class="empty-row">Geen titels gevonden. Probeer een andere zoekterm.</p>'}</div>`;
  updateNav();
}

function renderDetail(showId) {
  const show = state.series.find(item => item.id === showId);
  if (!show) return;
  currentView = 'detail'; currentShowId = showId;
  selectedSeason = show.seasons.some(s => s.number === selectedSeason) ? selectedSeason : (show.seasons[0]?.number ?? null);
  $('#hero').classList.add('hidden'); $('#contentRows').classList.add('hidden'); $('#libraryEmpty').classList.add('hidden'); $('#listingView').classList.add('hidden'); $('#searchView').classList.add('hidden');
  const view = $('#detailView'); view.classList.remove('hidden');
  const season = show.seasons.find(s => s.number === selectedSeason) || show.seasons[0];
  const episodes = season?.episodes || [];
  const poster = show.backdrop || show.poster || '';
  view.innerHTML = `<div class="detail-hero" style="${poster ? `--detail-image:url('${escapeHTML(poster)}')` : ''}"><div class="detail-copy"><button class="back-link" data-action="home">‹ Terug naar overzicht</button><p class="eyebrow">SERIE · STREAMBOX-BIBLIOTHEEK</p><h1 class="detail-title">${escapeHTML(show.title)}</h1><p class="detail-meta">${show.seasons.length} seizoenen · ${show.episodeCount} afleveringen</p><div class="detail-actions"><button class="primary-btn" data-action="play-show" data-id="${escapeHTML(show.id)}" data-resume="${show.latestEpisode ? '1' : '0'}">▶ ${show.latestEpisode ? 'Verder kijken' : 'Afspelen'}</button><button class="secondary-btn" data-action="favorite" data-id="${escapeHTML(show.id)}">${show.favorite ? '♥ In mijn lijst' : '＋ Mijn lijst'}</button></div></div></div>
    <div class="detail-body"><div class="season-bar"><h2>Afleveringen</h2>${show.seasons.map(s => `<button class="season-chip ${s.number === selectedSeason ? 'active' : ''}" data-action="season" data-season="${s.number}">${s.thumbnail ? `<img src="${escapeHTML(s.thumbnail)}" alt="" loading="lazy">` : ''}<span>Seizoen ${s.number}</span></button>`).join('')}</div>
    <div class="episode-list">${episodes.map(episode => {
      const p = episode.progress || {}; const image = episode.thumbnail || episode.poster || '';
      const status = p.completed ? '✓ Bekeken' : p.positionMs > 30000 ? `Verder vanaf ${fmtTime(p.positionMs/1000)}` : 'Nog niet bekeken';
      return `<article class="episode-card" data-action="open-item" data-id="${escapeHTML(episode.id)}" data-kind="episode" tabindex="0" role="button"><div class="episode-number">${String(episode.episode).padStart(2,'0')}</div><div class="episode-art">${image ? `<img src="${escapeHTML(image)}" alt="${escapeHTML(episode.title)}" loading="lazy" onerror="this.remove()">` : ''}${episode.durationMs > 0 ? `<span class="duration-badge">${fmtTime(episode.durationMs/1000)}</span>` : ''}${episode.isRemote ? `<span class="source-chip" title="Gestreamd vanaf ${escapeHTML(episode.sourceDevice || 'ander apparaat')}">↗ NETWERK</span>` : ''}<div class="progress-track"><div class="progress-fill" style="width:${pct(p.fraction)}"></div></div></div><div class="episode-details"><h3 class="episode-title">${escapeHTML(episode.title)}</h3><div class="episode-description">${escapeHTML(status)}${episode.variants?.length > 1 ? ` · ${episode.variants.length} beeldkwaliteiten` : ''}</div>${p.positionMs > 30000 && !p.completed ? `<div class="episode-progress"><span style="width:${pct(p.fraction)}"></span></div>` : ''}</div><div class="episode-play">▶</div></article>`;
    }).join('') || '<p class="empty-row">Geen afleveringen in dit seizoen gevonden.</p>'}</div></div>`;
  updateNav();
}

function updateNav() {
  $$('.nav-link').forEach(button => button.classList.toggle('active', button.dataset.view === currentView));
}

async function refreshState(keepView = true) {
  state = await api('/api/state');
  $('#libraryStatus').textContent = state.configured ? `${state.counts.movies} films · ${state.counts.series} series · ${state.counts.otherMedia || 0} andere media` : 'Geen bibliotheek';
  $('#movieCount').textContent = state.counts.movies;
  $('#seriesCount').textContent = state.counts.series;
  $('#episodeCount').textContent = state.counts.episodes;
  $('#otherMediaCount').textContent = state.counts.otherMedia || 0;
  $('#libraryPath').textContent = state.root || 'Nog geen map geselecteerd';
  if (!keepView || currentView === 'home') renderHome();
  else if (currentView === 'series' || currentView === 'movies' || currentView === 'favorites' || currentView === 'other-media') renderListing(currentView);
  else if (currentView === 'detail' && currentShowId) renderDetail(currentShowId);
  else if (currentView === 'search') renderSearch(searchTerm);
}

function findItem(id) {
  if (!state) return null;
  if (state.movies.some(x => x.id === id)) return state.movies.find(x => x.id === id);
  const otherItem = (state.otherMediaItems || []).find(x => x.id === id);
  if (otherItem) return otherItem;
  const matchingShow = state.series.find(x => x.id === id);
  if (matchingShow) return {...matchingShow, kind:'series'};
  for (const show of state.series) for (const season of show.seasons) {
    const found = season.episodes.find(x => x.id === id);
    if (found) return found;
  }
  return null;
}

function findNextEpisode(item) {
  if (!item || item.kind !== 'episode') return null;
  const show = state.series.find(s => s.title === item.showTitle);
  if (!show) return null;
  const episodes = show.seasons.flatMap(s => s.episodes);
  const index = episodes.findIndex(e => e.id === item.id);
  return index >= 0 ? episodes[index + 1] || null : null;
}

function firstUnwatchedEpisode(show) {
  return show?.seasons?.flatMap(season => season.episodes).find(episode => !episode.watched && !episode.progress?.completed)
    || show?.seasons?.[0]?.episodes?.[0]
    || null;
}

function setLoading(show) { $('#playerLoading').classList.toggle('hidden', !show); }

function rebuildSubtitleMenu() {
  const select = $('#subtitleSelect');
  const current = video.textTracks ? [...video.textTracks] : [];
  select.innerHTML = '<option value="-1">Uit</option>';
  current.forEach((track, index) => {
    const option = document.createElement('option'); option.value = String(index);
    option.textContent = track.label || track.language || `Ondertiteling ${index + 1}`;
    select.append(option);
  });
  if (current.length === 0 && externalTracks.length === 0) {
    select.innerHTML = '<option value="-1">Geen beschikbaar</option>';
  }
  const audioWrap = $('#audioWrap');
  const audioSelect = $('#audioSelect');
  const audioTracks = video.audioTracks ? [...video.audioTracks] : [];
  audioWrap.classList.toggle('hidden', audioTracks.length < 2);
  audioSelect.innerHTML = audioTracks.map((track, index) => `<option value="${index}" ${track.enabled ? 'selected' : ''}>${escapeHTML(track.label || track.language || `Audio ${index + 1}`)}</option>`).join('');
}

function selectSubtitle(value) {
  const tracks = video.textTracks ? [...video.textTracks] : [];
  tracks.forEach((track, index) => { track.mode = String(index) === String(value) ? 'showing' : 'disabled'; });
  if (String(value) === '-1') tracks.forEach(track => track.mode = 'disabled');
}

function defaultVariantIndex(item) {
  // Local variants are ordered highest quality first. Use the saved preference
  // when a concrete cap was selected; highest/auto keeps the best available one.
  if (item?.isRemote) return chooseRemoteVariant(item);
  const variants = item?.variants || [];
  const preference = state?.ui?.defaultResolution || 'highest';
  if (!variants.length || preference === 'highest' || preference === 'auto') return 0;
  const target = Number(String(preference).replace(/[^0-9]/g, '')) || 0;
  const values = variants.map(variant => {
    const match = String(variant.label || '').match(/(2160|1440|1080|720|576|480|360)/i);
    return match ? Number(match[1]) : 0;
  });
  const exact = values.findIndex(value => value === target);
  if (exact >= 0) return exact;
  const atOrBelow = values.map((value, index) => ({value, index})).filter(entry => entry.value > 0 && entry.value <= target);
  if (atOrBelow.length) return atOrBelow.reduce((best, entry) => entry.value > best.value ? entry : best).index;
  return values.reduce((best, value, index) => value > values[best] ? index : best, 0);
}

function chooseRemoteVariant(item) {
  const variants = item?.variants || [];
  if (!variants.length) return 0;
  const preference = state?.network?.quality || 'auto';
  if (preference === 'high') return 0;
  if (preference === 'low') return variants.length - 1;
  if (preference === 'medium') {
    const target = variants.findIndex(v => /720p|hd/i.test(v.label || ''));
    return target >= 0 ? target : Math.min(1, variants.length - 1);
  }
  const bandwidthKbps = Math.max(0, Number(item.peerBandwidthMbps) || 0) * 1000;
  if (!bandwidthKbps) return Math.min(1, variants.length - 1);
  let selected = variants.length - 1;
  variants.forEach((variant, index) => {
    const rate = Number(variant.bitrateKbps) || 0;
    if (rate > 0 && rate * 1.55 <= bandwidthKbps) selected = Math.min(selected, index);
  });
  return selected;
}

async function openPlayer(item, variantIndex = 0, resume = false) {
  if (!item || !item.variants?.length) { showToast('Geen afspeelbaar videobestand gevonden.'); return; }
  if (playerItem && !player.classList.contains('hidden')) {
    if (!video.paused) { ignoreNextPauseProgress = true; video.pause(); }
    await saveProgress(true);
  }
  playerItem = item;
  playerVariant = item.isRemote
    ? chooseRemoteVariant(item)
    : Math.max(0, Math.min(variantIndex, item.variants.length - 1));
  const progress = item.progress || {};
  // Only resume a real saved position. A fresh episode always starts at 00:00;
  // no intro offset or automatic chapter skipping is ever applied.
  resumePosition = resume && !progress.completed && progress.positionMs > 0 ? progress.positionMs / 1000 : 0;
  initialSeekDone = false;
  lastProgressWrite = 0;
  externalTracks.forEach(url => URL.revokeObjectURL(url)); externalTracks = [];
  $$('#video track').forEach(track => track.remove());
  if (!video.paused) { ignoreNextPauseProgress = true; video.pause(); }
  video.removeAttribute('src'); video.load();
  $('#playerTitle').textContent = item.kind === 'episode' ? item.showTitle : item.title;
  const uiText = value => window.StreamBoxI18n ? window.StreamBoxI18n.translate(value) : value;
  $('#playerSubTitle').textContent = item.kind === 'episode'
    ? `${uiText('Season')} ${item.season} · ${uiText('Episode')} ${item.episode} — ${item.title}`
    : item.kind === 'other-media' ? `${uiText('Other media')} · ${item.genre || ''} · ${item.creator || uiText('Unknown creator')}`
    : `StreamBox · ${uiText('Local library')}`;
  const quality = $('#qualitySelect');
  quality.innerHTML = item.variants.map((variant, index) => `<option value="${index}">${escapeHTML(variant.label || `Versie ${index + 1}`)}</option>`).join('');
  quality.value = String(playerVariant);
  $('#qualityWrap').classList.toggle('hidden', item.variants.length < 2);
  $('#nextEpisode').classList.toggle('hidden', !findNextEpisode(item));
  $('#subtitleSelect').innerHTML = '<option value="-1">Uit</option>';
  $('#subtitleFile').value = '';
  $('#audioWrap').classList.add('hidden');
  $('#audioSelect').innerHTML = ''; 
  $('#currentTime').textContent = '0:00'; $('#durationTime').textContent = '0:00';
  $('#seekBar').value = '0'; $('#seekBar').style.setProperty('--seek','0%');
  player.classList.remove('hidden'); player.classList.remove('idle');
  document.body.style.overflow = 'hidden';
  loadVariant(playerVariant, resumePosition, true);
  scheduleControlHide();
}

function loadVariant(index, position, autoplay) {
  const variant = playerItem?.variants?.[index];
  if (!variant) return;
  playerVariant = index;
  setLoading(true);
  const wasInitial = !initialSeekDone;
  const requestedPosition = Math.max(0, Number(position) || 0);
  if (metadataListener) video.removeEventListener('loadedmetadata', metadataListener);
  const onMeta = () => {
    metadataListener = null;
    const duration = Number.isFinite(video.duration) ? video.duration : 0;
    const seekPosition = wasInitial ? requestedPosition : Math.min(requestedPosition, Math.max(0, duration - .5));
    if (seekPosition > 0 && seekPosition < duration - .5) video.currentTime = seekPosition;
    else if (wasInitial) video.currentTime = 0;
    if (wasInitial) initialSeekDone = true;
    $('#durationTime').textContent = fmtTime(duration);
    if (autoplay) video.play().catch(() => { setLoading(false); showToast('Druk op afspelen om de video te starten.'); });
    updatePlayButton();
    rebuildSubtitleMenu();
  };
  metadataListener = onMeta;
  video.addEventListener('loadedmetadata', onMeta, {once:true});
  video.src = variant.url;
  video.load();
}

function updatePlayButton() {
  $('#playPause').textContent = video.paused ? '▶' : 'Ⅱ';
  $('#centerFeedback').textContent = video.paused ? '▶' : 'Ⅱ';
}

function showCenterFeedback(symbol) {
  const box = $('#centerFeedback'); box.textContent = symbol; box.classList.add('visible');
  clearTimeout(centerTimer); centerTimer = setTimeout(() => box.classList.remove('visible'), 650);
}

function togglePlayback() {
  if (!playerItem) return;
  const wasPaused = video.paused;
  if (wasPaused) video.play().catch(() => showToast('Afspelen is niet gelukt.'));
  else video.pause();
  updatePlayButton(); showCenterFeedback(wasPaused ? '▶' : 'Ⅱ');
}

function seekBy(seconds) {
  if (!Number.isFinite(video.duration)) return;
  video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + seconds));
  showPlayerToast(`${seconds < 0 ? '↶' : '↷'} ${Math.abs(seconds)} seconden`);
  saveProgress(true);
}

function showPlayerToast(message) {
  const box = $('#playerToast'); box.textContent = message; box.classList.add('visible');
  clearTimeout(centerTimer); centerTimer = setTimeout(() => box.classList.remove('visible'), 800);
}

function scheduleControlHide() {
  // Hide both the chrome and the OS cursor after inactivity, even while paused.
  player.classList.remove('idle');
  clearTimeout(hideControlsTimer);
  hideControlsTimer = setTimeout(() => player.classList.add('idle'), 2600);
}

async function closePlayer() {
  await saveProgress(true);
  clearTimeout(hideControlsTimer); clearTimeout(clickTimer);
  if (!video.paused) { ignoreNextPauseProgress = true; video.pause(); }
  player.classList.add('hidden'); player.classList.remove('idle');
  document.body.style.overflow = '';
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  if (nativeFullscreen && window.pywebview?.api?.set_fullscreen) {
    window.pywebview.api.set_fullscreen(false).catch(() => {});
    nativeFullscreen = false;
  }
  video.removeAttribute('src'); video.load();
  externalTracks.forEach(url => URL.revokeObjectURL(url)); externalTracks = [];
  playerItem = null;
  await refreshState(true).catch(() => {});
}

function scheduleAutoQualityDownshift() {
  clearTimeout(autoAdaptTimer);
  if (!playerItem?.isRemote || (state?.network?.quality || 'auto') !== 'auto') return;
  autoAdaptTimer = setTimeout(() => {
    if (!playerItem?.isRemote || video.readyState >= HTMLMediaElement.HAVE_FUTURE_DATA ||
        playerVariant >= playerItem.variants.length - 1 || Date.now() - lastAutoAdapt < 12000) return;
    const position = video.currentTime || 0;
    const wasPlaying = !video.paused;
    lastAutoAdapt = Date.now();
    const nextIndex = playerVariant + 1;
    showPlayerToast(`Netwerkbuffer aanpassen · ${playerItem.variants[nextIndex].label}`);
    if (wasPlaying) { ignoreNextPauseProgress = true; video.pause(); }
    loadVariant(nextIndex, position, wasPlaying);
    $('#qualitySelect').value = String(nextIndex);
  }, 6500);
}

function scheduleAutoQualityUpshift() {
  clearTimeout(autoAdaptTimer);
  if (!playerItem?.isRemote || (state?.network?.quality || 'auto') !== 'auto' ||
      playerVariant <= 0 || video.paused) return;
  autoAdaptTimer = setTimeout(() => {
    if (!playerItem?.isRemote || video.paused || playerVariant <= 0 ||
        Date.now() - lastAutoAdapt < 30000) return;
    const peer = (state?.network?.peers || []).find(p => p.id === playerItem.sourcePeerId);
    const bandwidthKbps = Math.max(0, Number(peer?.bandwidthMbps || playerItem.peerBandwidthMbps) || 0) * 1000;
    if (!bandwidthKbps) return;
    const betterIndex = playerVariant - 1;
    const bitrate = Number(playerItem.variants[betterIndex]?.bitrateKbps) || 0;
    if (!bitrate || bitrate * 1.8 > bandwidthKbps) return;
    const position = video.currentTime || 0;
    lastAutoAdapt = Date.now();
    showPlayerToast(`Netwerk stabiel · kwaliteit verhogen naar ${playerItem.variants[betterIndex].label}`);
    loadVariant(betterIndex, position, true);
    $('#qualitySelect').value = String(betterIndex);
  }, 30000);
}

async function saveProgress(force = false) {
  if (!playerItem || !Number.isFinite(video.currentTime) || !Number.isFinite(video.duration)) return;
  const now = Date.now();
  if (!force && now - lastProgressWrite < 5000) return;
  lastProgressWrite = now;
  const positionMs = Math.round(video.currentTime * 1000);
  const durationMs = Math.round(video.duration * 1000);
  if (positionMs < 1000 && durationMs < 1000) return;
  const itemId = playerItem.id;
  try {
    const progress = await api('/api/progress', 'POST', {id:itemId, variant:playerVariant, positionMs, durationMs});
    if (playerItem && playerItem.id === itemId) playerItem.progress = progress;
  } catch (error) { /* progress will retry on next timeupdate or pause */ }
}

async function nextEpisode() {
  const next = findNextEpisode(playerItem);
  if (!next) { showToast('Dit is de laatste aflevering.'); return; }
  await saveProgress(true);
  openPlayer(next, defaultVariantIndex(next));
}

async function toggleFavorite(id) {
  try {
    const result = await api('/api/favorite', 'POST', {id});
    showToast(result.favorite ? 'Toegevoegd aan Mijn lijst' : 'Verwijderd uit Mijn lijst');
    await refreshState(true);
  } catch (error) { showToast(error.message); }
}

async function chooseLibrary() {
  if (!window.pywebview?.api?.select_folder) {
    showToast('De mapkiezer is beschikbaar wanneer StreamBox als desktopapp is gestart.'); return;
  }
  try {
    const path = await window.pywebview.api.select_folder();
    if (!path) return;
    state = await waitForScan(api('/api/library', 'POST', {root:path}), 'Nieuwe bibliotheek op je HDD doorzoeken…');
    await refreshState(false);
    $('#settingsModal').classList.add('hidden');
    showToast(`${state.counts.movies} films, ${state.counts.episodes} afleveringen en ${state.counts.otherMedia || 0} andere media gevonden`);
  } catch (error) { showToast(error.message); }
}

async function toggleFullscreen() {
  try {
    if (window.pywebview?.api?.set_fullscreen) {
      nativeFullscreen = await window.pywebview.api.set_fullscreen(!nativeFullscreen);
      $('#playerFullscreen').textContent = nativeFullscreen ? '⤢' : '⛶';
      $('#playerFullscreenTop').textContent = nativeFullscreen ? '⤢' : '⛶';
    } else if (!document.fullscreenElement) {
      await player.requestFullscreen();
    } else {
      await document.exitFullscreen();
    }
  } catch (error) { showToast('Volledig scherm kon niet worden gewijzigd.'); }
}

function showSettingsSection(name) {
  const sections = $$('.settings-section');
  const tabs = $$('.settings-tab');
  sections.forEach(section => section.classList.toggle('active', section.dataset.settingsSection === name));
  tabs.forEach(tab => tab.classList.toggle('active', tab.dataset.settingsTab === name));
}

function filterSettings(query) {
  const term = String(query || '').trim().toLocaleLowerCase();
  const sections = $$('.settings-section');
  if (!term) {
    const active = $('.settings-tab.active')?.dataset.settingsTab || 'general';
    sections.forEach(section => section.classList.toggle('active', section.dataset.settingsSection === active));
    return;
  }
  sections.forEach(section => {
    const matches = section.textContent.toLocaleLowerCase().includes(term);
    section.classList.toggle('active', matches);
  });
}

function openSettings() {
  $('#settingsModal').classList.remove('hidden');
  const ui = state?.ui || {language:'en', defaultResolution:'highest', gpuAcceleration:true};
  $('#languageSelect').value = ui.language || 'en';
  $('#defaultResolution').value = ui.defaultResolution || 'highest';
  $('#gpuAcceleration').checked = ui.gpuAcceleration !== false;
  $('#settingsSearch').value = '';
  showSettingsSection('general');
  $('#libraryPath').textContent = state?.root || 'No folder selected';
  $('#movieCount').textContent = state?.counts?.movies || 0;
  $('#seriesCount').textContent = state?.counts?.series || 0;
  $('#episodeCount').textContent = state?.counts?.episodes || 0;
  $('#otherMediaCount').textContent = state?.counts?.otherMedia || 0;
  const cache = state?.cache || {enabled:true, maxMb:512, usedBytes:0, folder:''};
  $('#cacheEnabled').checked = !!cache.enabled;
  $('#cacheMaxMb').value = String(cache.maxMb || 512);
  $('#cacheUsage').textContent = `${formatBytes(cache.usedBytes)} used of ${cache.maxMb || 512} MB`;
  $('#cacheLocation').textContent = cache.folder || 'User cache folder';
  const network = state?.network || {enabled:false, quality:'auto', peers:[]};
  $('#mediaShareEnabled').checked = !!network.enabled;
  $('#streamQuality').value = network.quality || 'auto';
  renderNetworkPeers(network);
  const browserShare = state?.browserShare || {enabled:false};
  $('#browserShareEnabled').checked = !!browserShare.enabled;
  renderBrowserShare(browserShare);
}

function renderBrowserShare(browserShare = state?.browserShare) {
  const panel = $('#browserShareAddress');
  const primary = $('#browserShareUrl');
  const fallback = $('#browserShareIpUrl');
  if (!panel || !primary || !fallback) return;
  const enabled = !!browserShare?.enabled;
  const primaryUrl = browserShare?.url || browserShare?.ipUrl || '';
  panel.classList.toggle('hidden', !enabled);
  if (primaryUrl) {
    primary.href = primaryUrl;
    primary.textContent = primaryUrl.replace(/^https?:\/\//, '').replace(/\/$/, '');
  } else {
    primary.href = '#';
    primary.textContent = enabled ? 'Geen adres gevonden. Controleer je netwerkverbinding.' : 'Uitgeschakeld';
  }
  if (browserShare?.ipUrl) {
    fallback.href = browserShare.ipUrl;
    fallback.textContent = browserShare.ipUrl.replace(/^https?:\/\//, '').replace(/\/$/, '');
    fallback.parentElement.classList.remove('hidden');
  } else {
    fallback.removeAttribute('href');
    fallback.textContent = 'Niet beschikbaar';
    fallback.parentElement.classList.toggle('hidden', !enabled);
  }
}

function renderNetworkPeers(network = state?.network) {
  const container = $('#networkPeers');
  if (!container) return;
  const peers = network?.peers || [];
  container.innerHTML = peers.length
    ? peers.map(peer => `<div class="network-peer"><span class="network-peer-dot"></span><span>${escapeHTML(peer.name)}</span><small>${peer.mediaCount} media · ${peer.bandwidthMbps ? `${peer.bandwidthMbps} Mbps` : 'bandbreedte meten'}</small></div>`).join('')
    : `<span class="network-empty">${network?.enabled ? 'Zoeken naar andere StreamBox-apparaten…' : 'Media delen staat uit.'}</span>`;
}

function updateCacheUsage(cache) {
  if (!cache) return;
  $('#cacheUsage').textContent = `${formatBytes(cache.usedBytes)} gebruikt van ${cache.maxMb} MB`;
  $('#cacheLocation').textContent = cache.folder || 'User cache folder';
}

function activateAction(target) {
  const action = target.dataset.action;
  if (!action) return;
  if (action === 'open-item') {
    const item = findItem(target.dataset.id) || state.favorites.find(x => x.id === target.dataset.id);
    if (!item) return;
    if (item.kind === 'series') renderDetail(item.id); else openPlayer(item, defaultVariantIndex(item), target.dataset.resume === '1');
  } else if (action === 'detail') renderDetail(target.dataset.id);
  else if (action === 'hero-play') {
    const item = findItem(target.dataset.id);
    if (item) openPlayer(item, defaultVariantIndex(item), target.dataset.resume === '1');
  } else if (action === 'play-show') {
    const show = state.series.find(s => s.id === target.dataset.id);
    const item = show?.latestEpisode || firstUnwatchedEpisode(show);
    if (item) openPlayer(item, defaultVariantIndex(item), target.dataset.resume === '1');
  } else if (action === 'favorite') toggleFavorite(target.dataset.id);
  else if (action === 'season') { selectedSeason = Number(target.dataset.season); renderDetail(currentShowId); }
  else if (action === 'select-other-genre') {
    selectedOtherGenre = target.dataset.name || null; selectedOtherCreator = null; renderListing('other-media');
  } else if (action === 'select-other-creator') {
    selectedOtherGenre = target.dataset.genre || selectedOtherGenre; selectedOtherCreator = target.dataset.name || null; renderListing('other-media');
  } else if (action === 'other-back-to-creators') {
    selectedOtherCreator = null; renderListing('other-media');
  } else if (action === 'other-back-to-genres') {
    selectedOtherGenre = null; selectedOtherCreator = null; renderListing('other-media');
  } else if (action === 'random-other-media') {
    const genre = state.otherMedia.find(x => x.name === target.dataset.genre);
    const creator = genre?.creators.find(x => x.name === target.dataset.creator);
    const items = creator?.items || [];
    if (items.length) {
      const selected = items[Math.floor(Math.random() * items.length)];
      openPlayer(selected, defaultVariantIndex(selected), false);
    }
  } else if (action === 'home-other-media') { selectedOtherGenre = null; selectedOtherCreator = null; renderListing('other-media'); }
  else if (action === 'home') { currentView='home'; renderHome(); updateNav(); }
  else if (action === 'scroll-row') {
    const row = document.getElementById(target.dataset.target);
    row?.scrollBy({left:Number(target.dataset.dir) * row.clientWidth * .78, behavior:'smooth'});
  }
}

$('#mainContent').addEventListener('click', event => {
  const target = event.target.closest('[data-action]');
  if (target) activateAction(target);
});
$('#mainContent').addEventListener('keydown', event => {
  if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('.poster-card,.episode-card')) {
    event.preventDefault(); activateAction(event.target);
  }
});
$$('.nav-link').forEach(button => button.addEventListener('click', () => {
  searchTerm = ''; $('#searchInput').value = '';
  const destination = button.dataset.view;
  if (destination === 'other-media') { selectedOtherGenre = null; selectedOtherCreator = null; }
  if (destination === 'home') {
    currentView = 'home';
    renderHome();
    updateNav();
  } else {
    renderListing(destination);
  }
}));
$('#homeBrand').addEventListener('click', () => { searchTerm=''; $('#searchInput').value=''; currentView='home'; renderHome(); updateNav(); });
$('#settingsButton').addEventListener('click', openSettings);
$('#setupLibraryButton').addEventListener('click', chooseLibrary);
$('#changeFolderButton').addEventListener('click', chooseLibrary);
$('#rescanButton').addEventListener('click', async () => {
  try {
    state = await waitForScan(api('/api/rescan', 'POST', {}), 'Je HDD-bibliotheek opnieuw doorzoeken…');
    await refreshState(true); openSettings(); showToast('Bibliotheek bijgewerkt.');
  } catch (error) { hideStartupSplash(); showToast(error.message); }
});
$$('.settings-tab').forEach(button => button.addEventListener('click', () => {
  $('#settingsSearch').value = '';
  filterSettings('');
  showSettingsSection(button.dataset.settingsTab);
}));
$('#settingsSearch').addEventListener('input', event => filterSettings(event.target.value));
$('#saveUiSettingsButton').addEventListener('click', async () => {
  const previous = state?.ui || {};
  try {
    const ui = await api('/api/ui/settings', 'POST', {
      language: $('#languageSelect').value,
      defaultResolution: $('#defaultResolution').value,
      gpuAcceleration: $('#gpuAcceleration').checked,
    });
    if (state) state.ui = ui;
    if (window.StreamBoxI18n) window.StreamBoxI18n.setLanguage(ui.language);
    showToast(ui.gpuAcceleration !== previous.gpuAcceleration
      ? 'Preferences saved. Restart StreamBox to apply the GPU acceleration change.'
      : 'Preferences saved.');
    openSettings();
  } catch (error) { showToast(error.message); }
});
$('#saveCacheButton').addEventListener('click', async () => {
  try {
    const maxMb = Number($('#cacheMaxMb').value);
    if (!Number.isInteger(maxMb) || maxMb < 64 || maxMb > 16384) throw new Error('Kies een cachegrootte tussen 64 en 16384 MB.');
    const cache = await api('/api/cache/settings', 'POST', {enabled:$('#cacheEnabled').checked, maxMb});
    await refreshState(true); updateCacheUsage(cache);
    showToast(cache.enabled ? `Cache ingesteld op maximaal ${cache.maxMb} MB` : 'Cache volledig uitgeschakeld');
  } catch (error) { showToast(error.message); }
});
$('#saveNetworkButton').addEventListener('click', async () => {
  try {
    await api('/api/network/settings', 'POST', {
      enabled: $('#mediaShareEnabled').checked,
      quality: $('#streamQuality').value,
    });
    await refreshState(true);
    openSettings();
    showToast(state.network.enabled
      ? 'Media delen ingeschakeld. Andere StreamBox-apparaten worden gezocht.'
      : 'Media delen uitgeschakeld. Netwerkmedia worden verborgen.');
  } catch (error) { showToast(error.message); }
});
$('#saveBrowserShareButton').addEventListener('click', async () => {
  const button = $('#saveBrowserShareButton');
  button.disabled = true;
  try {
    const result = await api('/api/browser-share/settings', 'POST', {
      enabled: $('#browserShareEnabled').checked,
    });
    await refreshState(true);
    openSettings();
    showToast(result.enabled
      ? 'Browserdeling ingeschakeld. Open het getoonde adres op je tv of telefoon.'
      : 'Browserdeling uitgeschakeld. De webserver is gesloten.');
  } catch (error) {
    $('#browserShareEnabled').checked = !!state?.browserShare?.enabled;
    showToast(`Browserdeling kon niet worden aangepast: ${error.message}`);
  } finally {
    button.disabled = false;
  }
});
$('#copyBrowserShareUrl').addEventListener('click', async () => {
  // The numeric LAN URL is the most compatible fallback for Smart TV browsers
  // whose system resolver does not support multicast-DNS .local names.
  const value = state?.browserShare?.ipUrl || state?.browserShare?.url;
  if (!value) return showToast('Er is nog geen browseradres beschikbaar.');
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(value);
    else {
      const input = document.createElement('textarea');
      input.value = value; input.style.position = 'fixed'; input.style.opacity = '0';
      document.body.appendChild(input); input.select();
      const copied = document.execCommand('copy'); input.remove();
      if (!copied) throw new Error('Kopiëren wordt niet ondersteund.');
    }
    showToast('Browseradres gekopieerd.');
  } catch (error) { showToast(error.message || 'Kopiëren is niet gelukt.'); }
});
$('#clearCacheButton').addEventListener('click', async () => {
  try {
    const cache = await api('/api/cache/clear', 'POST', {});
    if (state) state.cache = cache;
    updateCacheUsage(cache); showToast('Tijdelijke cache is leeggemaakt.');
  } catch (error) { showToast(error.message); }
});
$$('[data-close]').forEach(button => button.addEventListener('click', () => document.getElementById(button.dataset.close).classList.add('hidden')));
$('#settingsModal').addEventListener('click', event => { if (event.target === $('#settingsModal')) $('#settingsModal').classList.add('hidden'); });
$('#searchInput').addEventListener('input', event => {
  searchTerm = event.target.value;
  if (searchTerm.trim()) renderSearch(searchTerm);
  else { currentView='home'; renderHome(); updateNav(); }
});

$('#closePlayer').addEventListener('click', closePlayer);
$('#playPause').addEventListener('click', togglePlayback);
$('#skipBack').addEventListener('click', () => seekBy(-10));
$('#skipForward').addEventListener('click', () => seekBy(10));
$('#playerFullscreen').addEventListener('click', toggleFullscreen);
$('#playerFullscreenTop').addEventListener('click', toggleFullscreen);
$('#nextEpisode').addEventListener('click', nextEpisode);
$('#qualitySelect').addEventListener('change', async () => {
  const wasPlaying = !video.paused;
  const current = video.currentTime || 0;
  if (wasPlaying) { ignoreNextPauseProgress = true; video.pause(); }
  await saveProgress(true);
  loadVariant(Number($('#qualitySelect').value), current, wasPlaying);
});
$('#subtitleSelect').addEventListener('change', () => selectSubtitle($('#subtitleSelect').value));
$('#subtitleFileButton').addEventListener('click', () => $('#subtitleFile').click());
$('#subtitleFile').addEventListener('change', async event => {
  const file = event.target.files?.[0];
  if (!file) return;
  try {
    let text = await file.text();
    if (file.name.toLowerCase().endsWith('.srt')) {
      text = 'WEBVTT\n\n' + text.replace(/^\uFEFF/, '').replace(/\r/g, '').replace(/(\d{2}:\d{2}:\d{2}),(\d{3})/g, '$1.$2');
    }
    const url = URL.createObjectURL(new Blob([text], {type:'text/vtt'}));
    externalTracks.push(url);
    const track = document.createElement('track');
    track.kind = 'subtitles'; track.label = file.name; track.srclang = 'nl'; track.src = url;
    video.append(track);
    track.addEventListener('load', () => {
      rebuildSubtitleMenu();
      const index = [...video.textTracks].length - 1;
      $('#subtitleSelect').value = String(index);
      selectSubtitle(String(index));
    }, {once:true});
    setTimeout(() => {
      rebuildSubtitleMenu();
      const index = [...video.textTracks].length - 1;
      if (index >= 0) { $('#subtitleSelect').value = String(index); selectSubtitle(String(index)); }
    }, 500);
    showToast(`Ondertiteling geladen: ${file.name}`);
  } catch (error) { showToast('Dit ondertitelbestand kon niet worden gelezen.'); }
});
$('#audioSelect').addEventListener('change', () => {
  if (!video.audioTracks) return;
  [...video.audioTracks].forEach((track, index) => { track.enabled = index === Number($('#audioSelect').value); });
});
$('#muteButton').addEventListener('click', () => { video.muted = !video.muted; $('#muteButton').textContent = video.muted ? '◖×' : '◖))'; });
$('#volumeBar').addEventListener('input', event => { video.volume = Number(event.target.value); video.muted = false; });
$('#seekBar').addEventListener('input', event => {
  if (Number.isFinite(video.duration) && video.duration > 0) {
    const position = Number(event.target.value) / 1000 * video.duration;
    $('#seekBar').style.setProperty('--seek', `${Number(event.target.value)/10}%`);
    $('#currentTime').textContent = fmtTime(position);
  }
});
$('#seekBar').addEventListener('change', event => {
  if (Number.isFinite(video.duration)) video.currentTime = Number(event.target.value) / 1000 * video.duration;
  saveProgress(true);
});

video.addEventListener('error', () => {
  setLoading(false);
  if (!playerItem) return;
  const code = video.error?.code;
  const messages = {2:'Leesfout bij het openen van het bestand.',3:'Deze video kan niet worden gedecodeerd door de WebView.',4:'Dit videoformaat wordt niet ondersteund door de WebView.'};
  showToast(messages[code] || 'De video kon niet worden geopend. Controleer het MP4-bestand en de codecs.');
});
video.addEventListener('loadeddata', () => setLoading(false));
video.addEventListener('canplay', () => setLoading(false));
video.addEventListener('waiting', () => { setLoading(true); scheduleAutoQualityDownshift(); });
video.addEventListener('canplay', () => { clearTimeout(autoAdaptTimer); scheduleAutoQualityUpshift(); });
video.addEventListener('playing', () => { setLoading(false); updatePlayButton(); scheduleControlHide(); });
video.addEventListener('pause', () => { updatePlayButton(); setLoading(false); player.classList.remove('idle'); scheduleControlHide(); if (ignoreNextPauseProgress) { ignoreNextPauseProgress = false; return; } saveProgress(true); });
video.addEventListener('timeupdate', () => {
  if (!Number.isFinite(video.duration) || video.duration <= 0) return;
  const fraction = Math.min(1, video.currentTime / video.duration);
  $('#seekBar').value = String(Math.round(fraction * 1000));
  $('#seekBar').style.setProperty('--seek', `${fraction * 100}%`);
  $('#currentTime').textContent = fmtTime(video.currentTime);
  $('#durationTime').textContent = fmtTime(video.duration);
  saveProgress(false);
});
video.addEventListener('ended', async () => {
  if (!playerItem) return;
  try { await api('/api/watched', 'POST', {id:playerItem.id}); } catch (e) {}
  const next = findNextEpisode(playerItem);
  if (next) {
    showToast(`Volgende aflevering: ${next.title}`);
    setTimeout(() => openPlayer(next, defaultVariantIndex(next)), 900);
  } else {
    showToast(playerItem.kind === 'other-media' ? 'Video voltooid.' : playerItem.kind === 'movie' ? 'Film voltooid.' : 'Aflevering voltooid.');
    closePlayer();
  }
});

// Single click/tap in the picture toggles playback. A double click at either
// side skips 10 seconds; this is deliberately separate from the control bar.
$('#videoHit').addEventListener('click', event => {
  if (event.detail > 1) return;
  clearTimeout(clickTimer);
  clickTimer = setTimeout(() => togglePlayback(), 240);
});
$('#videoHit').addEventListener('dblclick', event => {
  clearTimeout(clickTimer);
  const ratio = event.clientX / Math.max(1, window.innerWidth);
  if (ratio < .36) seekBy(-10);
  else if (ratio > .64) seekBy(10);
  else togglePlayback();
});
player.addEventListener('pointermove', scheduleControlHide, {passive:true});
player.addEventListener('touchstart', scheduleControlHide, {passive:true});
player.addEventListener('mouseenter', scheduleControlHide);
player.addEventListener('mouseleave', () => { if (!video.paused) player.classList.add('idle'); });
document.addEventListener('fullscreenchange', () => {
  const active = !!document.fullscreenElement || nativeFullscreen;
  $('#playerFullscreen').textContent = active ? '⤢' : '⛶';
  $('#playerFullscreenTop').textContent = active ? '⤢' : '⛶';
});
document.addEventListener('keydown', event => {
  if (player.classList.contains('hidden')) {
    if (event.key === 'Escape' && !$('#settingsModal').classList.contains('hidden')) $('#settingsModal').classList.add('hidden');
    return;
  }
  if (event.target.matches('input,select,textarea') && event.target !== $('#seekBar')) return;
  if (event.key === ' ' || event.key.toLowerCase() === 'k') { event.preventDefault(); togglePlayback(); }
  else if (event.key === 'ArrowLeft') { event.preventDefault(); seekBy(-10); }
  else if (event.key === 'ArrowRight') { event.preventDefault(); seekBy(10); }
  else if (event.key.toLowerCase() === 'f') toggleFullscreen();
  else if (event.key.toLowerCase() === 'm') { video.muted = !video.muted; }
  else if (event.key === 'Escape' && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  else if (event.key === 'Escape' && nativeFullscreen) toggleFullscreen();
  else if (event.key === 'Escape') closePlayer();
  scheduleControlHide();
});
window.addEventListener('beforeunload', () => { saveProgress(true); });

(async function init() {
  try {
    let startupState;
    do {
      startupState = await api('/api/state');
      if (startupState.ui && window.StreamBoxI18n) window.StreamBoxI18n.setLanguage(startupState.ui.language || 'en');
      updateStartupSplash(startupState);
      if (startupState.loading) await delay(260);
    } while (startupState.loading);
    await refreshState(false);
    if (state?.ui && window.StreamBoxI18n) window.StreamBoxI18n.setLanguage(state.ui.language || 'en');
    await delay(180);
    hideStartupSplash();
  } catch (error) {
    updateStartupSplash({loadingProgress:100, loadingMessage:`StreamBox kon niet laden: ${error.message}`});
    $('#startupProgressLabel').textContent = 'Fout';
    showToast(`StreamBox kon niet laden: ${error.message}`);
  }
})();


// Poll the peer table while sharing is enabled. Exclusive remote entries disappear
// from the visible library as soon as the peer lease expires.
let lastPeerSignature = '';
setInterval(async () => {
  if (!state?.network?.enabled) return;
  try {
    const fresh = await api('/api/state');
    if (playerItem?.isRemote) {
      const currentPeer = (fresh.network?.peers || []).find(peer => peer.id === playerItem.sourcePeerId);
      if (currentPeer) playerItem.peerBandwidthMbps = currentPeer.bandwidthMbps;
      state = fresh;
      if (!$('#settingsModal').classList.contains('hidden')) renderNetworkPeers(fresh.network);
      return;
    }
    if (playerItem) return;
    const signature = JSON.stringify({
      peers: (fresh.network?.peers || []).map(p => [p.id, p.mediaCount]).sort(),
      movies: fresh.movies.filter(x => x.isRemote).map(x => x.id).sort(),
      series: fresh.series.filter(x => x.isRemote).map(x => x.id).sort(),
      other: fresh.otherMediaItems.filter(x => x.isRemote).map(x => x.id).sort(),
    });
    if (signature !== lastPeerSignature) {
      lastPeerSignature = signature;
      state = fresh;
      if (currentView === 'home') renderHome();
      else if (currentView === 'other-media' || currentView === 'movies' || currentView === 'series' || currentView === 'favorites') renderListing(currentView);
      else if (currentView === 'search') renderSearch(searchTerm);
    }
    if (!$('#settingsModal').classList.contains('hidden')) renderNetworkPeers(fresh.network);
  } catch (_) { /* peer discovery must never interrupt local browsing */ }
}, 4000);


// Frameless fullscreen window: reveal the close control only near the top-right corner.
(() => {
  const closeButton = document.getElementById('appCloseButton');
  if (!closeButton) return;
  const revealWidth = 150;
  const revealHeight = 92;
  let pointerInsideClose = false;
  window.addEventListener('pointermove', event => {
    const nearTopRight = event.clientX >= window.innerWidth - revealWidth && event.clientY <= revealHeight;
    if (nearTopRight !== pointerInsideClose) {
      pointerInsideClose = nearTopRight;
      document.body.classList.toggle('close-zone', nearTopRight);
    }
  }, {passive: true});
  window.addEventListener('blur', () => { pointerInsideClose = false; document.body.classList.remove('close-zone'); });
  closeButton.addEventListener('click', async () => {
    try { if (window.pywebview?.api?.close_app) await window.pywebview.api.close_app(); }
    catch (error) { console.error('StreamBox sluiten mislukt', error); }
  });
})();
