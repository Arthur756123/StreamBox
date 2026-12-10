/* StreamBox bilingual UI. English is the built-in default; Dutch is optional. */
(function () {
  'use strict';
  var language = 'en';
  // Pairs are always [English, Dutch]. Keeping one canonical source string makes
  // runtime language changes reversible, including text added after navigation.
  var pairs = [
    ['Home','Startpagina'], ['Movies','Films'], ['Series','Series'], ['Other media','Andere media'],
    ['My list','Mijn lijst'], ['Search titles…','Titels zoeken…'], ['Search media…','Zoek media…'],
    ['Your personal video library','JOUW PERSOONLIJKE VIDEOTHEEK'],
    ['Everything you love to watch.','Alles wat je graag kijkt.'], ['All in one place.','Op één plek.'],
    ['Choose the folder containing','Koppel de map waarin je'], ['and optionally','en eventueel'],
    ['StreamBox automatically recognizes your genres, creators, posters and videos.','StreamBox herkent je genres, makers, posters en video’s automatisch.'],
    ['Choose library','Bibliotheek kiezen'], ['Your movies. Your series. Your media. Local.','Jouw films. Jouw series. Jouw media. Lokaal.'],
    ['Local library','Lokale bibliotheek'], ['Your entertainment.','Jouw entertainment.'],
    ['StreamBox is starting…','StreamBox wordt voorbereid…'], ['Preparing','Voorbereiden'], ['Loading library','Bibliotheek laden'], ['Finishing','Afronden'],
    ['The first startup may take a little longer when your films and series are stored on an HDD.','De eerste start kan iets langer duren wanneer je films en series op een HDD staan.'],
    ['Personal settings','PERSOONLIJKE INSTELLINGEN'], ['Settings','Instellingen'], ['Close','Sluiten'],
    ['Appearance & playback','Weergave en afspelen'], ['Choose how StreamBox looks and starts playing your media.','Kies hoe StreamBox eruitziet en je media afspeelt.'],
    ['App language','App-taal'], ['Applies to the desktop app and the browser portal.','Geldt voor de desktopapp en de browserportal.'],
    ['English','Engels'], ['Nederlands','Nederlands'], ['Default playback resolution','Standaard afspeelresolutie'],
    ['Used when a title has multiple local versions. Network streaming quality remains separately configurable.','Wordt gebruikt wanneer een titel meerdere lokale versies heeft. De kwaliteit van netwerkstreams blijft afzonderlijk instelbaar.'],
    ['Highest available','Hoogst beschikbaar'], ['Automatic','Automatisch'], ['GPU-accelerated interface','GPU-versnelde interface'],
    ['Use hardware acceleration for the StreamBox interface. A restart is required to apply changes.','Gebruik hardwareversnelling voor de StreamBox-interface. Start StreamBox opnieuw om wijzigingen toe te passen.'],
    ['Save preferences','Voorkeuren opslaan'], ['GPU acceleration changes take effect after restarting StreamBox.','Wijzigingen aan GPU-versnelling gelden na het opnieuw starten van StreamBox.'],
    ['Manage the local folders StreamBox scans for movies, series and other media.','Beheer de lokale mappen die StreamBox scant voor films, series en andere media.'],
    ['Choose the parent folder containing','Kies de hoofdmap met'], ['and optionally','en eventueel'],
    ['Your watch history and preferences remain saved on this computer.','Je kijkgeschiedenis en voorkeuren blijven op deze computer bewaard.'],
    ['Current location','HUIDIGE LOCATIE'], ['No folder selected','Nog geen map geselecteerd'], ['Change','Wijzigen'],
    ['Episodes','Afleveringen'], ['Rescan library','Bibliotheek vernieuwen'],
    ['Network sharing','Netwerk delen'], ['Share media with other StreamBox devices or ordinary browsers on your private home network.','Deel media met andere StreamBox-apparaten of gewone browsers op je privénetwerk.'],
    ['Share with StreamBox devices','Delen met StreamBox-apparaten'], ['Discover other StreamBox installations on your private network. Shared catalogs, images and videos are accessible to devices on that network. There is no end-to-end encryption or device pairing.','Ontdek andere StreamBox-installaties op je privénetwerk. Gedeelde catalogi, afbeeldingen en video’s zijn toegankelijk voor apparaten op dat netwerk. Er is geen end-to-end-versleuteling of apparaatkoppeling.'],
    ['Only trusted private networks should be used. Windows may ask you to allow StreamBox on private networks.','Gebruik alleen vertrouwde privénetwerken. Windows kan vragen om StreamBox toe te staan op privénetwerken.'],
    ['Incoming stream quality','Kwaliteit van binnenkomende streams'], ['High','Hoog'], ['Medium','Gemiddeld'], ['Low','Laag'],
    ['Devices on your network','Apparaten op je netwerk'], ['Media sharing is off.','Media delen staat uit.'], ['Save network settings','Netwerkinstellingen opslaan'],
    ['Browser access (TV, phone, tablet)','Browsertoegang (tv, telefoon, tablet)'], ['Open your local library in a regular web browser on devices without StreamBox. The browser portal is for watching only.','Open je lokale bibliotheek in een gewone browser op apparaten zonder StreamBox. De browserportal is alleen bedoeld om te kijken.'],
    ['Open StreamBox on your other device','OPEN STREAMBOX OP JE ANDERE APPARAAT'], ['Alternative IP address','Alternatief IP-adres'], ['Not available','Niet beschikbaar'], ['Copy address','Adres kopiëren'],
    ['Browser sharing is off by default. Use only on a trusted home network. Some smart-TV browsers do not support .local addresses; use the IP address instead. Do not configure port forwarding.','Browserdeling staat standaard uit. Gebruik dit alleen op een vertrouwd thuisnetwerk. Sommige smart-tv-browsers ondersteunen geen .local-adressen; gebruik dan het IP-adres. Stel geen port forwarding in.'],
    ['Save browser settings','Browserinstellingen opslaan'], ['Storage & cache','Opslag en cache'], ['Control the temporary SSD cache used for images and video buffering.','Beheer de tijdelijke SSD-cache voor afbeeldingen en videobuffering.'],
    ['Temporary cache','Tijdelijke cache'], ['Helps load images and video segments from slower hard drives.','Helpt afbeeldingen en videofragmenten vanaf tragere harde schijven te laden.'],
    ['Maximum size','Maximale grootte'], ['MB','MB'], ['User cache folder','Cachemap in gebruikersprofiel'], ['Save cache settings','Cache-instellingen opslaan'], ['Clear now','Nu leegmaken'],
    ['The cache is cleared at startup. Its maximum size is enforced; least-recently-used data is removed first when space is needed.','De cache wordt bij het opstarten geleegd. De maximale grootte wordt bewaakt; minst recent gebruikte gegevens worden als eerste verwijderd wanneer ruimte nodig is.'],
    ['About StreamBox','Over StreamBox'], ['Application information and local data.','Applicatiegegevens en lokale data.'], ['STREAMBOX VERSION','STREAMBOX-VERSIE'], ['StreamBox never modifies your original media files.','StreamBox past niets aan je originele mediabestanden aan.'],
    ['Back','Terug'], ['Back to library','Terug naar bibliotheek'], ['Library','Bibliotheek'], ['Play','Afspelen'], ['Pause','Pauzeren'], ['Quality','Kwaliteit'], ['Subtitles','Ondertiteling'], ['Off','Uit'], ['Audio','Audio'], ['Next episode','Volgende aflevering'], ['Loading…','Even laden…'],
    ['Your library.','Je bibliotheek.'], ['Available everywhere.','Overal beschikbaar.'], ['Choose something to watch on this device.','Kies iets om te bekijken op dit apparaat.'],
    ['Your collection','JOUW COLLECTIE'], ['Your library.','Jouw bibliotheek.'], ['Browse all','Alles bekijken'],
    ['SERIES','SERIE'], ['OTHER MEDIA','ANDERE MEDIA'], ['MOVIE','FILM'],
    ['Open home','Startpagina openen'], ['Search titles…','Titels zoeken…'], ['Search media…','Zoek media…'],
    ['The library is empty. Add media to the StreamBox computer.','De bibliotheek is leeg. Voeg media toe aan de StreamBox-computer.'],
    ['No titles found. Try a different search term.','Geen titels gevonden. Probeer een andere zoekterm.'],
    ['Video completed.','Video voltooid.'], ['Movie completed.','Film voltooid.'], ['Episode completed.','Aflevering voltooid.'],
    ['Press Play to start the video.','Druk op afspelen om de video te starten.'],
    ['Playback could not be started.','Afspelen is niet gelukt.'], ['Could not change fullscreen mode.','Volledig scherm kon niet worden gewijzigd.'],
    ['The video could not be opened. Check the MP4 file and codecs.','De video kon niet worden geopend. Controleer het MP4-bestand en de codecs.'],
    ['This subtitle file could not be read.','Dit ondertitelbestand kon niet worden gelezen.'], ['Subtitle loaded:','Ondertiteling geladen:'], ['Next episode:','Volgende aflevering:'],
    ['Library updated.','Bibliotheek bijgewerkt.'], ['Scanning library on your HDD…','Bibliotheek op je HDD doorzoeken…'], ['Scanning the new library on your HDD…','Nieuwe bibliotheek op je HDD doorzoeken…'],
    ['Choose a cache size between 64 and 16384 MB.','Kies een cachegrootte tussen 64 en 16384 MB.'], ['Cache disabled','Cache volledig uitgeschakeld'], ['Temporary cache cleared.','Tijdelijke cache is leeggemaakt.'],
    ['Browser address copied.','Browseradres gekopieerd.'], ['No browser address is available yet.','Er is nog geen browseradres beschikbaar.'],
    ['No address found. Check your network connection.','Geen adres gevonden. Controleer je netwerkverbinding.'], ['Disabled','Uitgeschakeld'],
    ['The folder picker is available when StreamBox is running as a desktop app.','De mapkiezer is beschikbaar wanneer StreamBox als desktopapp is gestart.'],
    ['Copy failed.','Kopiëren is niet gelukt.'], ['Could not change browser sharing:','Browserdeling kon niet worden aangepast:'],
    ['No videos found yet. Check the library folder in Settings.','Nog geen video’s gevonden. Controleer de bibliotheekmap via Instellingen.'],
    ['Watch episode','Aflevering bekijken'], ['Open series','Open serie'], ['Local movie','Lokale film'], ['Explore your library','Ontdek je bibliotheek'],
    ['Continue where you left off','Ga verder waar je gebleven was'], ['Your recently played titles','Je laatst afgespeelde titels'], ['Saved to watch later','Opgeslagen om later te bekijken'],
    ['No genres found yet. Create genre folders under Other media and rescan your library.','Nog geen genres gevonden. Maak genre-mappen aan onder Andere media en vernieuw je bibliotheek.'],
    ['No creators or videos found in this genre yet.','In dit genre zijn nog geen creators of video’s gevonden.'],
    ['More information','Meer informatie'], ['In my list','In mijn lijst'], ['From your own collection.','Vanuit je eigen collectie.'], ['This creator','Deze maker'],
    ['Nothing here yet.','Hier staat nog niets.'], ['Your saved titles','Je opgeslagen titels'], ['Resume from','Verder vanaf'],
    ['Your list is empty. Add favorites in the StreamBox desktop app.','Je lijst is leeg. Voeg favorieten toe in de StreamBox-desktopapp.'],
    ['The folder could not be scanned.','De map kon niet worden doorzocht.'], ['Choose a valid library folder.','Kies een geldige bibliotheekmap.'],
    ['The library scan failed.','Het doorzoeken van de bibliotheek is mislukt.'], ['Could not save your settings.','Je instellingen konden niet worden opgeslagen.'],
    ['Search results','Zoekresultaten'], ['Saved titles','Opgeslagen titels'], ['Back to overview','Terug naar overzicht'],
    ['Series · StreamBox Library','Serie · StreamBox-bibliotheek'], ['Episodes','Afleveringen'], ['Local movie','Lokale film'],
    ['Watch episode','Aflevering bekijken'], ['Open series','Open serie'], ['Dive back into','Duik opnieuw in'],
    ['All your seasons and episodes are ready in your personal library.','Al je seizoenen en afleveringen staan klaar in je persoonlijke bibliotheek.'],
    ['Watch','Bekijk'], ['Your own collection','Je eigen collectie'], ['In this genre, no creators or videos were found yet.','In dit genre zijn nog geen creators of video’s gevonden.'],
    ['This creator has no videos yet.','Deze creator heeft nog geen video’s.'], ['No library','Geen bibliotheek'],
    ['Subtitle file','Ondertitelbestand'], ['Choose subtitle file','Ondertitelbestand kiezen'],
    ['Network sharing enabled. Looking for other StreamBox devices.','Media delen ingeschakeld. Andere StreamBox-apparaten worden gezocht.'],
    ['Network sharing disabled. Network media will be hidden.','Media delen uitgeschakeld. Netwerkmedia worden verborgen.'],
    ['Browser sharing enabled. Open the address shown on your TV or phone.','Browserdeling ingeschakeld. Open het getoonde adres op je tv of telefoon.'],
    ['Browser sharing disabled. The web server is closed.','Browserdeling uitgeschakeld. De webserver is gesloten.'],
    ['Preferences saved.','Voorkeuren opgeslagen.'], ['Fullscreen could not be changed.','Volledig scherm kon niet worden gewijzigd.'],
    ['Subtitle file loaded:','Ondertiteling geladen:'], ['Choose a folder first.','Kies eerst een map.'],
    ['Your media library','Je mediabibliotheek'], ['Your movies. Your series. Your media. Local.','Jouw films. Jouw series. Jouw media. Lokaal.'],
    ['Scanning your HDD library…','Je HDD-bibliotheek opnieuw doorzoeken…'], ['Video is complete.','De video is voltooid.'],
    ['Resume watching','Verder kijken'], ['Watch from beginning','Vanaf het begin bekijken'],
    ['Season episodes','Afleveringen van het seizoen'], ['Add to My List','Toevoegen aan Mijn lijst'],
    ['Remove from My List','Verwijderen uit Mijn lijst']
  ];
  var enToNl = Object.create(null), nlToEn = Object.create(null);
  pairs.forEach(function (pair) { enToNl[pair[0]] = pair[1]; nlToEn[pair[1]] = pair[0]; });

  var enTerms = [
    [/\bAndere media\b/g, 'Other media'], [/\bandere media\b/g, 'other media'],
    [/\bAfleveringen\b/g, 'Episodes'], [/\bafleveringen\b/g, 'episodes'],
    [/\bAflevering\b/g, 'Episode'], [/\baflevering\b/g, 'episode'],
    [/\bSeizoenen\b/g, 'Seasons'], [/\bseizoenen\b/g, 'seasons'],
    [/\bSeizoen\b/g, 'Season'], [/\bseizoen\b/g, 'season'],
    [/\bvideo’s\b/g, 'videos'], [/\bvideo's\b/g, 'videos'], [/\bVideo’s\b/g, 'Videos'],
    [/\bmakers\b/g, 'creators'], [/\bmaker\b/g, 'creator'], [/\bbekeken\b/g, 'watched'],
    [/\bFilms\b/g, 'Movies'], [/\bfilm\b/g, 'movie'], [/\bFilm\b/g, 'Movie'],
    [/\bMijn lijst\b/g, 'My list'], [/\bVerder kijken\b/g, 'Continue watching'],
    [/\bRecent bekeken\b/g, 'Recently watched'], [/\bWillekeurige video\b/g, 'Random video'],
    [/\bAfspelen\b/g, 'Play'], [/\bNu afspelen\b/g, 'Play now'], [/\bInstellingen\b/g, 'Settings'],
    [/\bBibliotheek\b/g, 'Library'], [/\bbibliotheek\b/g, 'library'], [/\bBekeken\b/g, 'Watched'],
    [/\bterug naar overzicht\b/gi, 'back to overview'], [/\bTerug\b/g, 'Back'],
    [/\bCreators\b/g, 'Creators'], [/\bcreator\b/g, 'creator'], [/\bVideo’s\b/g, 'Videos'],
    [/\bvideo’s\b/g, 'videos'], [/\bWillekeurige\b/g, 'Random'], [/\bVolgende\b/g, 'Next'],
    [/\bOndertiteling\b/g, 'Subtitles'], [/\bKwaliteit\b/g, 'Quality'], [/\bPauzeren\b/g, 'Pause'],
    [/\bToegevoegd\b/g, 'Added'], [/\bVerwijderd\b/g, 'Removed'], [/\bOpgeslagen\b/g, 'Saved'],
    [/\bZoeken\b/g, 'Search'], [/\bVernieuwen\b/g, 'Rescan'], [/\bLokale\b/g, 'Local'],
    [/\bBekijk\b/g, 'Watch'], [/\bmaker\b/g, 'creator'],
    [/Duik opnieuw in/g, 'Dive back into'], [/Al je seizoenen en afleveringen staan klaar in je persoonlijke bibliotheek\./g, 'All your seasons and episodes are ready in your personal library.'],
    [/vanuit je eigen collectie\./g, 'from your own collection.'], [/in mijn lijst/g, 'in my list'], [/\bJouw lijst is leeg\./g, 'Your list is empty.'],
    [/\bNog geen video’s gevonden\./g, 'No videos found yet.'], [/\bNog geen genres gevonden\./g, 'No genres found yet.']
  ];
  var nlTerms = [
    [/\bOther media\b/g, 'Andere media'], [/\bother media\b/g, 'andere media'],
    [/\bEpisodes\b/g, 'Afleveringen'], [/\bepisodes\b/g, 'afleveringen'],
    [/\bEpisode\b/g, 'Aflevering'], [/\bepisode\b/g, 'aflevering'],
    [/\bSeasons\b/g, 'Seizoenen'], [/\bseasons\b/g, 'seizoenen'],
    [/\bSeason\b/g, 'Seizoen'], [/\bseason\b/g, 'seizoen'],
    [/\bvideos\b/g, 'video’s'], [/\bVideos\b/g, 'Video’s'], [/\bcreators\b/g, 'creators'],
    [/\bwatched\b/g, 'bekeken'], [/\bMovies\b/g, 'Films'], [/\bmovie\b/g, 'film'], [/\bMovie\b/g, 'Film'],
    [/\bMy list\b/g, 'Mijn lijst'], [/\bContinue watching\b/g, 'Verder kijken'],
    [/\bRecently watched\b/g, 'Recent bekeken'], [/\bRandom video\b/g, 'Willekeurige video'],
    [/\bPlay now\b/g, 'Nu afspelen'], [/\bPlay\b/g, 'Afspelen'],
    [/\bLibrary\b/g, 'Bibliotheek'], [/\blibrary\b/g, 'bibliotheek'], [/\bWatched\b/g, 'Bekeken'],
    [/\bback to overview\b/gi, 'terug naar overzicht'], [/\bBack\b/g, 'Terug'],
    [/\bVideos\b/g, 'Video’s'], [/\bvideos\b/g, 'video’s'], [/\bRandom\b/g, 'Willekeurige'],
    [/\bNext\b/g, 'Volgende'], [/\bSubtitles\b/g, 'Ondertiteling'], [/\bQuality\b/g, 'Kwaliteit'],
    [/\bPause\b/g, 'Pauzeren'], [/\bAdded\b/g, 'Toegevoegd'], [/\bRemoved\b/g, 'Verwijderd'],
    [/\bSaved\b/g, 'Opgeslagen'], [/\bSearch\b/g, 'Zoeken'], [/\bRescan\b/g, 'Vernieuwen'],
    [/\bLocal\b/g, 'Lokale'], [/\bWatch\b/g, 'Bekijk'], [/\bcreator\b/g, 'creator']
  ];
  function mapText(source) {
    var raw = String(source == null ? '' : source);
    var leading = (raw.match(/^\s*/) || [''])[0];
    var trailing = (raw.match(/\s*$/) || [''])[0];
    var core = raw.slice(leading.length, raw.length - trailing.length || undefined);
    if (!core) return raw;
    var exact = language === 'en' ? nlToEn[core] : enToNl[core];
    if (exact) return leading + exact + trailing;
    var output = core;
    (language === 'en' ? enTerms : nlTerms).forEach(function (entry) { output = output.replace(entry[0], entry[1]); });
    return leading + output + trailing;
  }
  function isDynamicMediaText(element) {
    try {
      // Preserve actual user media names, but translate UI metadata such as
      // episode counts, genres labels and creator/video counts.
      return !!element.closest('.media-title,.collection-title,.episode-title,.detail-title,#heroTitle,#playerTitle,#playerSubtitle,.breadcrumbs strong');
    } catch (_) { return false; }
  }
  function translateNode(node) {
    if (!node || node.nodeType !== 3) return;
    var parent = node.parentElement;
    if (!parent || /^(SCRIPT|STYLE|TEXTAREA|INPUT|SELECT)$/i.test(parent.tagName) || isDynamicMediaText(parent)) return;
    if (node.__streamboxSourceText === undefined) node.__streamboxSourceText = node.nodeValue;
    var translated = mapText(node.__streamboxSourceText);
    if (node.nodeValue !== translated) node.nodeValue = translated;
  }
  function translateElement(element) {
    if (!element || element.nodeType !== 1) return;
    var walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    var node;
    while ((node = walker.nextNode())) translateNode(node);
    ['placeholder', 'title', 'aria-label'].forEach(function (attribute) {
      if (!element.hasAttribute(attribute)) return;
      if (!element.__streamboxSourceAttributes) element.__streamboxSourceAttributes = {};
      if (element.__streamboxSourceAttributes[attribute] === undefined) element.__streamboxSourceAttributes[attribute] = element.getAttribute(attribute);
      var source = element.__streamboxSourceAttributes[attribute];
      var translated = mapText(source);
      if (element.getAttribute(attribute) !== translated) element.setAttribute(attribute, translated);
    });
  }
  function apply(root) {
    if (!document.documentElement) return;
    document.documentElement.lang = language;
    var container = root || document.body;
    if (container && container.nodeType === 1) translateElement(container);
    if (container && container.querySelectorAll) container.querySelectorAll('*').forEach(translateElement);
  }
  function setLanguage(next) {
    language = next === 'nl' ? 'nl' : 'en';
    try { document.documentElement.lang = language; } catch (_) {}
    apply(document.body);
    window.dispatchEvent(new CustomEvent('streambox-language-changed', {detail: {language: language}}));
  }
  window.StreamBoxI18n = {
    setLanguage: setLanguage,
    getLanguage: function () { return language; },
    translate: mapText,
    apply: apply
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { apply(document.body); });
  else apply(document.body);
  if (window.MutationObserver && document.documentElement) {
    var observer = new MutationObserver(function (mutations) {
      mutations.forEach(function (mutation) {
        if (mutation.type === 'characterData') translateNode(mutation.target);
        else mutation.addedNodes.forEach(function (node) {
          if (node.nodeType === 3) translateNode(node);
          else if (node.nodeType === 1) translateElement(node);
        });
      });
    });
    observer.observe(document.documentElement, {subtree: true, childList: true, characterData: true});
  }
  setLanguage('en');
})();
