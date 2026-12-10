(function () {
  'use strict';
  if (!String.prototype.padStart) {
    String.prototype.padStart = function (targetLength, padString) {
      var output = String(this); padString = String(padString || ' ');
      while (output.length < targetLength) output = padString + output;
      return output.slice(-targetLength);
    };
  }
  var catalog = null;
  var allItems = [];
  var currentView = 'home';
  var selectedShowId = null;
  var selectedSeason = null;
  var selectedGenre = null;
  var selectedCreator = null;
  var searchTerm = '';
  var activeItem = null;
  var currentVariant = 0;
  var lastProgressSave = 0;
  var hideTimer = null;
  var tapTimer = null;
  var player = document.getElementById('playerOverlay');
  var stage = document.getElementById('playerStage');
  var video = document.getElementById('video');
  var quality = document.getElementById('qualitySelect');
  var audioSelect = document.getElementById('audioSelect');
  var audioWrap = document.getElementById('audioWrap');
  var subtitleFile = document.getElementById('subtitleFile');
  var externalSubtitleUrl = null;
  var search = document.getElementById('search');
  var grid = document.getElementById('mediaGrid');
  var status = document.getElementById('status');

  function $(id) { return document.getElementById(id); }
  function safeText(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch];
    });
  }
  function uiText(value) {
    return window.StreamBoxI18n ? window.StreamBoxI18n.translate(value) : value;
  }
  function requestJSON(url, callback) {
    var xhr = new XMLHttpRequest();
    xhr.open('GET', url, true); xhr.setRequestHeader('Accept', 'application/json'); xhr.timeout = 12000;
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) return;
      if (xhr.status >= 200 && xhr.status < 300) {
        try { callback(null, JSON.parse(xhr.responseText)); }
        catch (error) { callback(new Error('The library response could not be read.')); }
      } else callback(new Error(xhr.status === 403 ? 'Browser sharing is disabled on the StreamBox computer.' : 'StreamBox is temporarily unavailable.'));
    };
    xhr.onerror = function () { callback(new Error('Connection to the StreamBox computer was lost.')); };
    xhr.ontimeout = function () { callback(new Error('StreamBox did not respond. Check your Wi-Fi connection.')); };
    xhr.send();
  }
  function postJSON(url, payload, callback) {
    var xhr = new XMLHttpRequest(); xhr.open('POST', url, true);
    xhr.setRequestHeader('Content-Type', 'application/json'); xhr.timeout = 8000;
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) return;
      if (xhr.status >= 200 && xhr.status < 300) {
        try { callback(null, JSON.parse(xhr.responseText)); }
        catch (error) { callback(null, {}); }
      } else callback(new Error('Progress could not be saved.'));
    };
    xhr.onerror = function () { callback(new Error('Progress could not be saved.')); };
    xhr.send(JSON.stringify(payload));
  }
  function duration(ms) {
    var seconds = Math.floor(Math.max(0, Number(ms || 0)) / 1000);
    if (!seconds) return '';
    var h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60), s = seconds % 60;
    return h ? h + ':' + String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0') : m + ':' + String(s).padStart(2, '0');
  }
  function fmt(seconds) {
    seconds = Math.max(0, Math.floor(Number(seconds) || 0));
    var h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60), s = seconds % 60;
    return h ? h + ':' + String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0') : m + ':' + String(s).padStart(2, '0');
  }
  function titleFor(item) {
    if (item.kind === 'episode') return (item.showTitle ? item.showTitle + ' · ' : '') + 'S' + (item.season || 1) + ' E' + (item.episode || 1) + ' · ' + item.title;
    return item.title || 'Untitled';
  }
  function imageFor(item) {
    return item.thumbnail || item.poster || item.showPoster || item.backdrop || item.showBackdrop || '';
  }
  function progressFor(item) { return item.progress || {positionMs:0, durationMs:item.durationMs || 0, completed:false, fraction:0}; }
  function card(item, options) {
    options = options || {};
    var p = progressFor(item);
    var image = imageFor(item);
    var title = titleFor(item);
    var isSeries = item.kind === 'series' || Array.isArray(item.seasons);
    var subtitle = item.kind === 'episode' ? 'S' + (item.season || 1) + ' · E' + (item.episode || 1) :
      item.kind === 'other-media' ? [item.genre, item.creator].filter(Boolean).join(' · ') :
      isSeries ? (item.episodeCount || 0) + ' episodes' : 'Movie';
    var progress = !p.completed && p.positionMs > 30000 && p.durationMs > 0;
    var action = isSeries ? 'choose-series' : 'play-item';
    return '<button class="media-card ' + (item.kind === 'episode' || item.kind === 'other-media' ? 'landscape' : '') + '" type="button" data-action="' + action + '" data-id="' + safeText(item.id) + '">' +
      '<div class="' + (image ? 'media-art' : 'media-art no-image') + '">' + (image ? '<img loading="lazy" src="' + safeText(image) + '" alt="" onerror="this.style.display=\'none\';this.parentNode.classList.add(\'no-image\')">' : '') +
      '<span class="art-fallback">' + safeText((item.title || 'S').charAt(0).toUpperCase()) + '</span>' +
      (item.durationMs ? '<span class="duration">' + duration(item.durationMs) + '</span>' : '') +
      (progress ? '<span class="card-progress"><i style="width:' + Math.round((p.fraction || 0) * 100) + '%"></i></span>' : '') +
      (p.completed ? '<span class="watched-chip">✓ Watched</span>' : '') + '</div>' +
      '<span class="media-title">' + safeText(title) + '</span><span class="media-meta">' + safeText(subtitle) + '</span>' +
      (progress && options.resume ? '<span class="resume-meta">Resume at ' + fmt(p.positionMs / 1000) + '</span>' : '') + '</button>';
  }
  function collectionCard(item, action, meta, image) {
    image = image || item.artwork || item.poster || item.backdrop || '';
    return '<button class="collection-card" type="button" data-action="' + action + '" data-name="' + safeText(item.name || item.title) + '" data-id="' + safeText(item.id || '') + '">' +
      '<span class="' + (image ? 'collection-art' : 'collection-art no-image') + '">' + (image ? '<img loading="lazy" src="' + safeText(image) + '" alt="" onerror="this.style.display=\'none\';this.parentNode.classList.add(\'no-image\')">' : '') +
      '<span class="collection-fallback">' + safeText((item.name || item.title || 'S').charAt(0).toUpperCase()) + '</span>' +
      '<span class="collection-overlay"><strong>' + safeText(item.name || item.title) + '</strong><span>Open ›</span></span></span>' +
      '<span class="collection-title">' + safeText(item.name || item.title) + '</span><span class="collection-meta">' + safeText(meta || '') + '</span></button>';
  }
  function row(title, items, resume) {
    if (!items || !items.length) return '';
    return '<section class="media-row"><div class="row-heading"><h2>' + safeText(title) + '</h2><span>' + items.length + '</span></div><div class="row-track">' + items.map(function (item) { return card(item, {resume: !!resume}); }).join('') + '</div></section>';
  }
  function flattenCatalog() {
    allItems = [];
    (catalog.movies || []).forEach(function (item) { allItems.push(item); });
    (catalog.series || []).forEach(function (show) {
      (show.seasons || []).forEach(function (season) { (season.episodes || []).forEach(function (episode) { allItems.push(episode); }); });
    });
    (catalog.otherMedia || []).forEach(function (genre) {
      (genre.creators || []).forEach(function (creator) { (creator.items || []).forEach(function (item) { allItems.push(item); }); });
    });
  }
  function setView(view) {
    currentView = view; selectedShowId = null; selectedSeason = null;
    selectedGenre = null; selectedCreator = null; searchTerm = ''; search.value = '';
    render(); window.scrollTo(0, 0);
  }
  function setNav() {
    var main = currentView;
    if (main === 'series-detail') main = 'series';
    Array.prototype.forEach.call(document.querySelectorAll('[data-view]'), function (button) {
      button.classList.toggle('active', button.getAttribute('data-view') === main);
    });
  }
  function setHeading(eyebrow, title, count) {
    $('sectionEyebrow').textContent = eyebrow;
    $('sectionTitle').textContent = title;
    $('mediaCount').textContent = count == null ? '' : count;
  }
  function setGrid(html, message) {
    grid.innerHTML = html || '';
    grid.classList.toggle('stacked', !!html && html.indexOf('media-row') !== -1);
    status.classList.toggle('hidden', !!html);
    if (!html) status.textContent = message || 'No media found in this section.';
    $('breadcrumbs').classList.add('hidden');
  }
  function renderHome() {
    var featured = (catalog.continueWatching || [])[0] || (catalog.movies || [])[0] || (catalog.series || [])[0];
    $('heroTitle').innerHTML = featured ? safeText(featured.showTitle || featured.title || 'Your library') : 'Your library.<br>Available everywhere.';
    $('heroDescription').textContent = 'Stream directly from your StreamBox computer. Media is not copied to this device.';
    $('heroPlay').disabled = !featured;
    $('heroPlay').onclick = function () { if (featured) { if (featured.kind === 'series' || Array.isArray(featured.seasons)) openShow(featured); else openPlayer(featured, true); } };
    var fragments = [];
    fragments.push(row('Continue watching', catalog.continueWatching || [], true));
    fragments.push(row('Recently watched', catalog.recentlyWatched || [], false));
    fragments.push(row('My list', catalog.favorites || [], false));
    fragments.push(row('Movies', catalog.movies || [], false));
    fragments.push(row('Series', catalog.series || [], false));
    if (catalog.otherMedia && catalog.otherMedia.length) {
      var genres = catalog.otherMedia.map(function (genre) {
        return collectionCard({name:genre.name, artwork:genre.artwork}, 'choose-genre', (genre.creators || []).length + ' creators · ' + genre.itemCount + ' videos');
      }).join('');
      fragments.push('<section class="media-row"><div class="row-heading"><h2>Other media</h2><span>' + catalog.otherMedia.length + ' genres</span></div><div class="collection-grid compact-grid">' + genres + '</div></section>');
    }
    $('hero').classList.remove('hidden'); setHeading('YOUR COLLECTION', 'Home', allItems.length);
    setGrid(fragments.join(''), 'Your library is empty. Add media to the StreamBox computer.');
  }
  function renderMovies() {
    $('hero').classList.add('hidden'); setHeading('YOUR COLLECTION', 'Movies', (catalog.movies || []).length);
    setGrid((catalog.movies || []).map(function (item) { return card(item); }).join(''), 'No movies were found.');
  }
  function renderFavorites() {
    $('hero').classList.add('hidden');
    var favorites = catalog.favorites || [];
    setHeading('YOUR COLLECTION', 'My list', favorites.length);
    setGrid(favorites.map(function (item) { return card(item); }).join(''), 'Your list is empty. Add favorites in the StreamBox desktop app.');
  }
  function renderSeries() {
    $('hero').classList.add('hidden');
    var show = null;
    (catalog.series || []).some(function (entry) { if (entry.id === selectedShowId) { show = entry; return true; } return false; });
    if (!show) {
      setHeading('YOUR COLLECTION', 'Series', (catalog.series || []).length);
      setGrid((catalog.series || []).map(function (item) { return collectionCard(item, 'choose-series', item.episodeCount + ' episodes', item.poster || item.backdrop); }).join(''), 'No series were found.');
      return;
    }
    var seasons = show.seasons || [];
    if (selectedSeason == null && seasons.length) selectedSeason = seasons[0].number;
    var current = null;
    seasons.some(function (season) { if (Number(season.number) === Number(selectedSeason)) { current = season; return true; } return false; });
    var crumbs = '<button type="button" data-action="back-series">‹ All series</button><span>›</span><strong>' + safeText(show.title) + '</strong>';
    $('breadcrumbs').innerHTML = crumbs; $('breadcrumbs').classList.remove('hidden');
    setHeading('SERIES', show.title, show.episodeCount + ' episodes');
    var chips = '<div class="season-chips">' + seasons.map(function (season) {
      return '<button type="button" class="season-chip ' + (Number(season.number) === Number(selectedSeason) ? 'active' : '') + '" data-action="choose-season" data-season="' + season.number + '">Season ' + season.number + '</button>';
    }).join('') + '</div>';
    var episodes = current ? current.episodes : [];
    setGrid(chips + '<div class="episode-grid">' + episodes.map(function (episode) {
      var image = imageFor(episode), p = progressFor(episode);
      return '<button class="episode-card" type="button" data-action="play-item" data-id="' + safeText(episode.id) + '"><span class="' + (image ? 'episode-art' : 'episode-art no-image') + '">' + (image ? '<img src="' + safeText(image) + '" alt="" loading="lazy" onerror="this.style.display=\'none\';this.parentNode.classList.add(\'no-image\')">' : '') +
        '<span class="art-fallback">▶</span>' + (episode.durationMs ? '<span class="duration">' + duration(episode.durationMs) + '</span>' : '') + '</span><span class="episode-copy"><strong>' + safeText('E' + episode.episode + ' · ' + episode.title) + '</strong><small>' + (p.completed ? 'Watched' : p.positionMs > 30000 ? 'Resume at ' + fmt(p.positionMs / 1000) : 'Not watched') + '</small></span><span class="episode-play">▶</span></button>';
    }).join('') + '</div>', 'No episodes in this season.');
  }
  function renderOtherMedia() {
    $('hero').classList.add('hidden');
    var genres = catalog.otherMedia || [];
    var genre = null, creator = null;
    genres.some(function (entry) { if (entry.name === selectedGenre) { genre = entry; return true; } return false; });
    if (!genre) {
      selectedGenre = null; selectedCreator = null;
      setHeading('YOUR COLLECTION', 'Other media', genres.length + ' genres');
      setGrid(genres.map(function (entry) { return collectionCard({name:entry.name, artwork:entry.artwork}, 'choose-genre', (entry.creators || []).length + ' creators · ' + entry.itemCount + ' videos'); }).join(''), 'No genres found in Other media.');
      return;
    }
    (genre.creators || []).some(function (entry) { if (entry.name === selectedCreator) { creator = entry; return true; } return false; });
    if (!creator) {
      var crumbs = '<button type="button" data-action="back-genres">‹ All genres</button><span>›</span><strong>' + safeText(genre.name) + '</strong>';
      $('breadcrumbs').innerHTML = crumbs; $('breadcrumbs').classList.remove('hidden');
      setHeading('OTHER MEDIA · GENRE', genre.name, genre.itemCount + ' videos');
      setGrid((genre.creators || []).map(function (entry) { return collectionCard({name:entry.name, artwork:entry.artwork}, 'choose-creator', entry.itemCount + ' videos · ' + entry.watchedCount + ' watched'); }).join(''), 'No creators found in this genre.');
      return;
    }
    var crumbs2 = '<button type="button" data-action="back-creators">‹ Creators</button><span>›</span><button type="button" data-action="back-genres">' + safeText(genre.name) + '</button><span>›</span><strong>' + safeText(creator.name) + '</strong>';
    $('breadcrumbs').innerHTML = crumbs2; $('breadcrumbs').classList.remove('hidden');
    setHeading('OTHER MEDIA · ' + genre.name.toUpperCase(), creator.name, creator.itemCount + ' videos');
    var items = creator.items || [];
    var randomButton = items.length ? '<div class="creator-actions"><button class="primary-button" type="button" data-action="random-creator-video">⌁ Random video</button></div>' : '';
    setGrid(randomButton + items.map(function (item) { return card(item); }).join(''), 'This creator has no videos yet.');
  }
  function renderSearch() {
    $('hero').classList.add('hidden');
    var term = searchTerm.toLocaleLowerCase();
    var matches = allItems.filter(function (item) {
      return [item.title, item.showTitle, item.genre, item.creator].join(' ').toLocaleLowerCase().indexOf(term) !== -1;
    });
    setHeading('SEARCH RESULTS', 'Search', matches.length);
    setGrid(matches.map(function (item) { return card(item); }).join(''), 'No results found.');
  }
  function render() {
    setNav();
    if (searchTerm) return renderSearch();
    if (currentView === 'movies') return renderMovies();
    if (currentView === 'favorites') return renderFavorites();
    if (currentView === 'series' || currentView === 'series-detail') return renderSeries();
    if (currentView === 'other-media') return renderOtherMedia();
    return renderHome();
  }
  function itemById(id) {
    for (var i = 0; i < allItems.length; i++) if (String(allItems[i].id) === String(id)) return allItems[i];
    return null;
  }
  function showById(id) {
    for (var i = 0; i < (catalog.series || []).length; i++) if (catalog.series[i].id === id) return catalog.series[i];
    return null;
  }
  function openShow(show) { if (!show) return; selectedShowId = show.id; selectedSeason = null; currentView = 'series-detail'; render(); window.scrollTo(0, 0); }
  function preferredVariant(item) {
    var variants = item.variants || [], preference = catalog.defaultResolution || 'highest';
    if (!variants.length || preference === 'highest' || preference === 'auto') return 0;
    var target = Number(String(preference).replace(/[^0-9]/g, '')) || 0;
    var values = variants.map(function (v) { var m = String(v.label || '').match(/(2160|1440|1080|720|576|480|360)/i); return m ? Number(m[1]) : 0; });
    for (var i = 0; i < values.length; i++) if (values[i] === target) return i;
    var best = -1;
    for (var j = 0; j < values.length; j++) if (values[j] > 0 && values[j] <= target && (best < 0 || values[j] > values[best])) best = j;
    return best >= 0 ? best : 0;
  }
  function setSource(index, autoplay) {
    if (!activeItem || !activeItem.variants || !activeItem.variants[index]) return;
    var time = video.currentTime || 0, wasPlaying = !video.paused;
    currentVariant = index; video.pause(); video.src = activeItem.variants[index].url; video.load();
    quality.value = String(index); showLoading(true);
    video.onloadedmetadata = function () {
      if (time > 0 && time < video.duration - 1) video.currentTime = time;
      showLoading(false);
      if (autoplay || wasPlaying) video.play().catch(function () { $('playerHint').textContent = 'Press play if automatic playback is blocked by this browser.'; });
      updateTime();
    };
  }
  function openPlayer(item, resume) {
    if (!item || !item.variants || !item.variants.length) return;
    if (activeItem) saveProgress(true);
    clearExternalSubtitle();
    activeItem = item; currentVariant = preferredVariant(item); lastProgressSave = 0;
    $('playerTitle').textContent = item.kind === 'episode' ? item.showTitle : item.title;
    $('playerSubtitle').textContent = item.kind === 'episode'
      ? uiText('Season') + ' ' + item.season + ' · ' + uiText('Episode') + ' ' + item.episode + ' — ' + item.title
      : item.kind === 'other-media' ? item.genre + ' · ' + item.creator
      : item.kind === 'movie' ? uiText('Movie') : '';
    quality.innerHTML = item.variants.map(function (variant, index) { return '<option value="' + index + '">' + safeText(variant.label || ('Version ' + (index + 1))) + '</option>'; }).join('');
    var p = progressFor(item);
    var startAt = resume && !p.completed ? Math.max(0, p.positionMs / 1000) : 0;
    $('playerOverlay').classList.remove('hidden'); document.body.classList.add('player-open');
    var next = nextEpisode(item); $('nextEpisode').classList.toggle('hidden', !next);
    $('playerHint').textContent = '';
    setSource(currentVariant, true);
    if (startAt > 0) {
      video.addEventListener('loadedmetadata', function once() { video.removeEventListener('loadedmetadata', once); if (startAt < video.duration - 1) video.currentTime = startAt; }, {once:true});
    }
    showLoading(true); scheduleHide();
  }
  function showLoading(show) { $('playerLoading').classList.toggle('hidden', !show); }
  function updateTime() {
    var current = video.currentTime || 0, total = video.duration || 0;
    $('currentTime').textContent = fmt(current); $('durationTime').textContent = fmt(total);
    $('seekBar').value = String(total ? Math.round(current / total * 1000) : 0);
    $('seekBar').style.setProperty('--seek', (total ? current / total * 100 : 0) + '%');
  }
  function saveProgress(force) {
    if (!activeItem || !video.duration || !isFinite(video.duration)) return;
    var now = Date.now();
    if (!force && now - lastProgressSave < 10000) return;
    lastProgressSave = now;
    var position = Math.max(0, Math.floor(video.currentTime * 1000));
    var durationMs = Math.floor(video.duration * 1000);
    activeItem.progress = {positionMs:position, durationMs:durationMs, completed:position >= durationMs * .92, fraction:durationMs ? position / durationMs : 0, updatedAt:now / 1000};
    postJSON('/api/progress', {id:activeItem.id, variant:currentVariant, positionMs:position, durationMs:durationMs}, function () {});
  }
  function closePlayer() {
    saveProgress(true); clearTimeout(hideTimer); clearExternalSubtitle(); player.classList.add('hidden'); player.classList.remove('idle');
    document.body.classList.remove('player-open'); video.pause(); video.removeAttribute('src'); video.load();
    activeItem = null;
    if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(function () {});
  }
  function togglePlay() { if (!activeItem) return; if (video.paused) video.play().catch(function () {}); else video.pause(); scheduleHide(); }
  function seek(seconds) { if (!isFinite(video.duration)) return; video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + seconds)); saveProgress(true); scheduleHide(); }
  function nextEpisode(item) {
    if (!item || item.kind !== 'episode') return null;
    var show = null;
    (catalog.series || []).some(function (entry) { if (String(entry.title).toLowerCase() === String(item.showTitle).toLowerCase()) { show = entry; return true; } return false; });
    if (!show) return null;
    var episodes = [];
    (show.seasons || []).forEach(function (season) { (season.episodes || []).forEach(function (episode) { episodes.push(episode); }); });
    episodes.sort(function (a,b) { return (Number(a.season)-Number(b.season)) || (Number(a.episode)-Number(b.episode)); });
    for (var i = 0; i < episodes.length - 1; i++) if (episodes[i].id === item.id) return episodes[i+1];
    return null;
  }
  function populateSubtitles() {
    var tracks = video.textTracks, options = '<option value="-1">Off</option>';
    if (tracks) for (var i = 0; i < tracks.length; i++) options += '<option value="' + i + '">' + safeText(tracks[i].label || tracks[i].language || ('Subtitle ' + (i + 1))) + '</option>';
    $('subtitleSelect').innerHTML = options;
  }
  function clearExternalSubtitle() {
    Array.prototype.forEach.call(video.querySelectorAll('track[data-streambox-external="1"]'), function (track) { track.remove(); });
    if (externalSubtitleUrl) { URL.revokeObjectURL(externalSubtitleUrl); externalSubtitleUrl = null; }
    if (subtitleFile) subtitleFile.value = '';
  }
  function loadExternalSubtitle(file) {
    if (!file) return;
    var reader = new FileReader();
    reader.onerror = function () { $('playerHint').textContent = 'The subtitle file could not be read.'; };
    reader.onload = function () {
      var content = String(reader.result || '');
      if (/\.srt$/i.test(file.name)) content = 'WEBVTT\n\n' + content.replace(/(\d{2}:\d{2}:\d{2}),(\d{3})/g, '$1.$2');
      else if (!/^WEBVTT/m.test(content)) content = 'WEBVTT\n\n' + content;
      clearExternalSubtitle();
      var blob = new Blob([content], {type:'text/vtt'});
      externalSubtitleUrl = URL.createObjectURL(blob);
      var track = document.createElement('track');
      track.kind = 'subtitles'; track.label = file.name; track.srclang = 'und'; track.src = externalSubtitleUrl;
      track.setAttribute('data-streambox-external', '1');
      track.addEventListener('load', function () {
        populateSubtitles();
        var index = video.textTracks.length - 1;
        if (index >= 0) { video.textTracks[index].mode = 'showing'; $('subtitleSelect').value = String(index); }
      }, {once:true});
      video.appendChild(track);
      $('playerHint').textContent = 'Subtitle loaded: ' + file.name;
    };
    reader.readAsText(file);
  }
  function populateAudioTracks() {
    var tracks = video.audioTracks;
    if (!tracks || tracks.length < 2) {
      audioWrap.classList.add('hidden');
      audioSelect.innerHTML = '';
      return;
    }
    audioSelect.innerHTML = Array.prototype.map.call(tracks, function (track, index) {
      var label = track.label || track.language || ('Audio ' + (index + 1));
      return '<option value="' + index + '"' + (track.enabled ? ' selected' : '') + '>' + safeText(label) + '</option>';
    }).join('');
    audioWrap.classList.remove('hidden');
  }
  function scheduleHide() {
    player.classList.remove('idle'); clearTimeout(hideTimer);
    hideTimer = setTimeout(function () { if (!player.classList.contains('hidden')) player.classList.add('idle'); }, 2600);
  }
  function cardAction(target) {
    var action = target.getAttribute('data-action');
    if (action === 'play-item') {
      var item = itemById(target.getAttribute('data-id')); if (item) openPlayer(item, !!(progressFor(item).positionMs > 30000 && !progressFor(item).completed));
    } else if (action === 'choose-series') openShow(showById(target.getAttribute('data-id')));
    else if (action === 'choose-season') { selectedSeason = Number(target.getAttribute('data-season')); render(); }
    else if (action === 'back-series') { selectedShowId = null; selectedSeason = null; currentView='series'; render(); }
    else if (action === 'choose-genre') { selectedGenre = target.getAttribute('data-name'); selectedCreator = null; currentView='other-media'; render(); }
    else if (action === 'choose-creator') { selectedCreator = target.getAttribute('data-name'); currentView='other-media'; render(); }
    else if (action === 'back-genres') { selectedGenre = null; selectedCreator = null; currentView='other-media'; render(); }
    else if (action === 'back-creators') { selectedCreator = null; currentView='other-media'; render(); }
    else if (action === 'random-creator-video') {
      var genre = (catalog.otherMedia || []).find(function (entry) { return entry.name === selectedGenre; });
      var creator = genre && (genre.creators || []).find(function (entry) { return entry.name === selectedCreator; });
      var items = creator ? creator.items || [] : [];
      if (items.length) openPlayer(items[Math.floor(Math.random() * items.length)], false);
    }
  }

  document.querySelectorAll('[data-view]').forEach(function (button) { button.addEventListener('click', function () { setView(button.getAttribute('data-view')); }); });
  $('brandHome').addEventListener('click', function (event) { event.preventDefault(); setView('home'); });
  grid.addEventListener('click', function (event) { var target = event.target.closest('[data-action]'); if (target) cardAction(target); });
  grid.addEventListener('keydown', function (event) { if (event.key === 'Enter' || event.key === ' ') { var target = event.target.closest('[data-action]'); if (target) { event.preventDefault(); cardAction(target); } } });
  $('breadcrumbs').addEventListener('click', function (event) { var target = event.target.closest('[data-action]'); if (target) cardAction(target); });
  search.addEventListener('input', function () { searchTerm = search.value.trim(); render(); });
  $('closePlayer').addEventListener('click', closePlayer);
  $('backLibrary').addEventListener('click', closePlayer);
  $('playPause').addEventListener('click', togglePlay); $('centerPlay').addEventListener('click', togglePlay);
  $('skipBack').addEventListener('click', function () { seek(-10); }); $('skipForward').addEventListener('click', function () { seek(10); });
  $('nextEpisode').addEventListener('click', function () { var next = nextEpisode(activeItem); if (next) openPlayer(next, false); });
  $('fullscreenButton').addEventListener('click', function () {
    if (!document.fullscreenElement && stage.requestFullscreen) stage.requestFullscreen().catch(function () {});
    else if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(function () {});
    else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen();
    scheduleHide();
  });
  $('volumeBar').addEventListener('input', function () { video.volume = Number($('volumeBar').value); video.muted = false; scheduleHide(); });
  $('seekBar').addEventListener('input', function () { if (video.duration) { video.currentTime = Number($('seekBar').value) / 1000 * video.duration; updateTime(); } scheduleHide(); });
  quality.addEventListener('change', function () { var wasPlaying = !video.paused, time = video.currentTime || 0; setSource(Number(quality.value), wasPlaying); if (time > 0) video.addEventListener('loadedmetadata', function once() { video.removeEventListener('loadedmetadata', once); if (time < video.duration - 1) video.currentTime = time; }, {once:true}); scheduleHide(); });
  $('subtitleSelect').addEventListener('change', function () { var selected = Number($('subtitleSelect').value); if (video.textTracks) for (var i=0;i<video.textTracks.length;i++) video.textTracks[i].mode = i === selected ? 'showing' : 'disabled'; scheduleHide(); });
  subtitleFile.addEventListener('change', function () { if (subtitleFile.files && subtitleFile.files[0]) loadExternalSubtitle(subtitleFile.files[0]); scheduleHide(); });
  audioSelect.addEventListener('change', function () {
    if (!video.audioTracks) return;
    Array.prototype.forEach.call(video.audioTracks, function (track, index) { track.enabled = index === Number(audioSelect.value); });
    scheduleHide();
  });
  video.addEventListener('click', togglePlay);
  video.addEventListener('dblclick', function (event) { var rect = video.getBoundingClientRect(); seek(event.clientX < rect.left + rect.width / 2 ? -10 : 10); });
  video.addEventListener('loadedmetadata', function () { showLoading(false); populateSubtitles(); populateAudioTracks(); updateTime(); });
  if (video.audioTracks && video.audioTracks.addEventListener) {
    video.audioTracks.addEventListener('addtrack', populateAudioTracks);
    video.audioTracks.addEventListener('removetrack', populateAudioTracks);
  }
  video.addEventListener('waiting', function () { showLoading(true); scheduleHide(); });
  video.addEventListener('playing', function () { showLoading(false); $('playPause').textContent = 'Ⅱ'; $('centerPlay').textContent = 'Ⅱ'; scheduleHide(); });
  video.addEventListener('pause', function () { $('playPause').textContent = '▶'; $('centerPlay').textContent = '▶'; saveProgress(true); scheduleHide(); });
  video.addEventListener('timeupdate', function () { updateTime(); saveProgress(false); });
  video.addEventListener('ended', function () { saveProgress(true); var next = nextEpisode(activeItem); if (next) openPlayer(next, false); else closePlayer(); });
  video.addEventListener('error', function () { showLoading(false); $('playerHint').textContent = 'This video format may not be supported by this browser. H.264/AAC MP4 is recommended.'; });
  player.addEventListener('pointermove', scheduleHide, {passive:true});
  player.addEventListener('mousemove', scheduleHide, {passive:true});
  player.addEventListener('touchstart', scheduleHide, {passive:true});
  player.addEventListener('mouseleave', function () {
    // Leave the normal idle timer in charge; controls and cursor also disappear
    // when playback is paused, not only while the video is moving.
    scheduleHide();
  });
  document.addEventListener('keydown', function (event) {
    if (player.classList.contains('hidden')) return;
    if (/INPUT|SELECT|TEXTAREA/.test(event.target.tagName) && event.target.id !== 'seekBar') return;
    if (event.key === 'Escape') { if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(function () {}); else closePlayer(); }
    else if (event.key === ' ' || event.key.toLowerCase() === 'k') { event.preventDefault(); togglePlay(); }
    else if (event.key === 'ArrowLeft') { event.preventDefault(); seek(-10); }
    else if (event.key === 'ArrowRight') { event.preventDefault(); seek(10); }
    else if (event.key.toLowerCase() === 'f') { $('fullscreenButton').click(); }
    else if (event.key.toLowerCase() === 'm') { video.muted = !video.muted; }
    scheduleHide();
  });
  window.addEventListener('beforeunload', function () { saveProgress(true); });

  requestJSON('/api/catalog', function (error, payload) {
    if (error) {
      status.className = 'status-card error'; status.textContent = error.message + ' Make sure Browser access is enabled in StreamBox settings.';
      $('heroDescription').textContent = error.message; return;
    }
    catalog = payload || {};
    catalog.movies = catalog.movies || []; catalog.series = catalog.series || []; catalog.otherMedia = catalog.otherMedia || [];
    flattenCatalog();
    if (window.StreamBoxI18n) window.StreamBoxI18n.setLanguage(catalog.language || 'en');
    render();
  });
})();
