from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_player_hides_pointer_and_controls_after_idle_even_when_paused():
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert ".player.idle,.player.idle *{cursor:none!important}" in css
    assert "hideControlsTimer = setTimeout(() => player.classList.add('idle'), 2600)" in js


def test_seekbar_keeps_keyboard_shortcuts_available():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "event.target.matches('input,select,textarea') && event.target !== $('#seekBar')" in js
    assert "else if (event.key === 'ArrowLeft') { event.preventDefault(); seekBy(-10); }" in js
    assert "else if (event.key === 'ArrowRight') { event.preventDefault(); seekBy(10); }" in js
    assert "event.preventDefault(); togglePlayback();" in js


def test_home_navigation_renders_home_instead_of_favorites():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "if (destination === 'home')" in js
    assert "renderHome();" in js


def test_pywebview_window_reference_is_private_to_prevent_accessibility_recursion():
    import ast

    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    bridge = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "NativeBridge")
    self_attributes = {
        node.attr for node in ast.walk(bridge)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    }
    assert "_window" in self_attributes
    assert "window" not in self_attributes


def test_startup_splash_and_cache_settings_are_included_in_web_ui():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    assert 'id="startupSplash"' in html
    assert 'id="startupProgressBar"' in html
    assert 'id="cacheEnabled"' in html
    assert 'id="cacheMaxMb"' in html
    assert "updateStartupSplash(startupState)" in js
    assert ".startup-splash" in css


def test_app_does_not_set_unsupported_pywebview_settings_key():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "JS_API_MAX_DEPTH" not in source


def test_desktop_close_button_only_reveals_near_top_right_corner():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    assert "event.clientX >= window.innerWidth - revealWidth && event.clientY <= revealHeight" in js
    assert "document.body.classList.toggle('close-zone', nearTopRight)" in js
    assert "body.close-zone .app-close-button" in css
    assert "body:hover .app-close-button" not in css


def test_startup_splash_has_a_minimum_visible_duration():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "const MIN_STARTUP_SPLASH_MS = 2400" in js
    assert "if (elapsed < MIN_STARTUP_SPLASH_MS) await delay(MIN_STARTUP_SPLASH_MS - elapsed)" in js


def test_other_media_navigation_home_rows_and_search_are_wired():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    assert 'data-view="other-media">Andere media' in html
    assert 'id="otherMediaCount"' in html
    assert "state.otherMediaItems" in js
    assert "function renderOtherMediaListing()" in js
    assert "kind === 'other-media'" in js
    assert "renderListing(destination)" in js
    assert ".collection-grid" in css


def test_other_media_progress_is_not_treated_as_episode_sequence():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "if (!item || item.kind !== 'episode') return null;" in js
    assert "otherMediaItems" in js


def test_other_media_does_not_show_next_episode_and_gets_generic_completion_message():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "if (!item || item.kind !== 'episode') return null;" in js
    assert "playerItem.kind === 'other-media' ? 'Video voltooid.'" in js
    assert "$('#nextEpisode').classList.toggle('hidden', !findNextEpisode(item));" in js


def test_other_media_has_sequential_genre_creator_and_video_views():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "function renderOtherMediaListing()" in js
    assert "action: 'select-other-genre'" in js
    assert "action: 'select-other-creator'" in js
    assert 'data-action="other-back-to-genres"' in js
    assert 'data-action="other-back-to-creators"' in js
    assert "selectedOtherGenre" in js and "selectedOtherCreator" in js


def test_other_media_uses_genre_and_creator_artwork():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    assert "artwork: genre.artwork" in js
    assert "artwork: creator.artwork" in js
    assert '.collection-art>img' in css and 'object-fit:cover' in css
    assert ".creator-feature-art" in css
    assert '<strong>x0.3.3</strong>' in html
    assert '<html lang="en">' in html
    assert '.settings-version' in css



def test_creator_page_has_random_video_action():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert 'data-action="random-other-media"' in js
    assert "items[Math.floor(Math.random() * items.length)]" in js


def test_runtime_duration_badges_exist_for_posters_and_episode_thumbnails():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "item.durationMs > 0" in js
    assert "episode.durationMs > 0" in js
    assert 'class="duration-badge"' in js


def test_network_settings_and_auto_quality_fallback_are_wired():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert 'id="mediaShareEnabled"' in html
    assert 'id="streamQuality"' in html
    assert "function chooseRemoteVariant(item)" in js
    assert "scheduleAutoQualityDownshift()" in js
    assert "Netwerkbuffer aanpassen" in js


def test_network_warning_explains_private_lan_sharing():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "private home network" in html.lower()
    assert "trusted private network" in html.lower()
    assert "media sharing" in html.lower()



def test_auto_quality_can_downshift_on_buffer_and_upshift_when_stable():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "function scheduleAutoQualityDownshift()" in js
    assert "function scheduleAutoQualityUpshift()" in js
    assert "bitrate * 1.8 > bandwidthKbps" in js
    assert "playerItem.peerBandwidthMbps = currentPeer.bandwidthMbps" in js


def test_default_playback_uses_highest_local_or_receiver_quality_variant():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "function defaultVariantIndex(item)" in js
    assert "if (item?.isRemote) return chooseRemoteVariant(item);" in js
    assert "const preference = state?.ui?.defaultResolution || 'highest';" in js
    assert "return values.reduce((best, value, index) => value > values[best] ? index : best, 0);" in js
    assert "openPlayer(item, defaultVariantIndex(item)" in js
    assert "openPlayer(selected, defaultVariantIndex(selected), false)" in js


def test_settings_workspace_is_grouped_searchable_and_scrollable():
    root = Path(__file__).resolve().parents[1]
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    js = (root / "web" / "app.js").read_text(encoding="utf-8")
    css = (root / "web" / "styles.css").read_text(encoding="utf-8")
    for section in ("general", "library", "network", "storage", "about"):
        assert f'data-settings-section="{section}"' in html
        assert f'data-settings-tab="{section}"' in html
    assert 'id="settingsSearch"' in html
    assert "function filterSettings(query)" in js
    assert ".settings-content{min-height:0;overflow-y:auto" in css


def test_english_is_default_and_language_gpu_resolution_are_configurable():
    root = Path(__file__).resolve().parents[1]
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    js = (root / "web" / "app.js").read_text(encoding="utf-8")
    backend = (root / "backend.py").read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert '<option value="en">English</option>' in html
    assert '<option value="nl">Nederlands</option>' in html
    assert 'id="gpuAcceleration"' in html and 'id="defaultResolution"' in html
    assert "api('/api/ui/settings', 'POST'" in js
    assert "set_ui_preferences" in backend and "ui_language" in backend


def test_browser_images_show_real_artwork_and_only_use_fallback_when_missing():
    root = Path(__file__).resolve().parents[1]
    css = (root / "web" / "browser" / "portal.css").read_text(encoding="utf-8")
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    assert ".media-art:not(.no-image) .art-fallback{display:none}" in css
    assert ".collection-art:not(.no-image) .collection-fallback{display:none}" in css
    assert ".episode-art:not(.no-image) .art-fallback{display:none}" in css
    assert "object-fit:cover" in css
    assert "this.parentNode.classList.add(\\'no-image\\')" in js


def test_browser_home_other_media_section_displays_genres_not_all_creator_videos():
    root = Path(__file__).resolve().parents[1]
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    app_js = (root / "web" / "app.js").read_text(encoding="utf-8")
    assert "collectionCard({name:genre.name, artwork:genre.artwork}, 'choose-genre'" in js
    assert "home-genre-grid" in app_js
    assert "state.otherMedia.map(genre => otherCollectionCard" in app_js


def test_version_is_consistent_across_app_api_and_windows_exe_metadata():
    root = Path(__file__).resolve().parents[1]
    version = (root / "VERSION.txt").read_text(encoding="utf-8").strip()
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    api = (root / "web_server.py").read_text(encoding="utf-8")
    peer = (root / "peer_network.py").read_text(encoding="utf-8")
    winmeta = (root / "assets" / "version_info.txt").read_text(encoding="utf-8")
    assert version == "x0.3.3"
    assert '<strong>x0.3.3</strong>' in html
    assert '"version": "x0.3.3"' in api
    assert 'StreamBox/0.3.3' in peer
    assert 'filevers=(0, 3, 3, 0)' in winmeta
    assert 'prodvers=(0, 3, 3, 0)' in winmeta
    assert "x0.3.2" not in html + api + peer + winmeta
