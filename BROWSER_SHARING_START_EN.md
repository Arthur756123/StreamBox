# StreamBox x0.3.3 — watching on TV, phone, or tablet

1. Start StreamBox on the PC where the media files are stored.
2. Open Settings → Network and enable **Browser access (TV, phone, tablet)**.
3. Save the setting.
4. Open the displayed address on your TV/phone. Try `http://streambox.local`; if that doesn't work, use the displayed IP address and port (if shown).
5. Make sure both devices are on the same trusted private network. Guest Wi-Fi, client isolation, and VPNs can block the connection.

The browser portal supports Movies, Series with seasons/episodes, Other media with genres/creators, Continue Watching, Recently Watched, My List, search, poster and episode thumbnails, duration badges, quality selection, fullscreen, subtitles, and external SRT/VTT subtitles.

Audio track selection appears if the browser being used supports `HTMLMediaElement.audioTracks`. Many smart TV browsers do not support this API.

The browser portal cannot manage local media files or change settings/watch history; however, playback progress is saved on the host. Browser sharing is disabled by default. There is no login or HTTPS; only use this on your trusted home network and do not set up port forwarding.

Smart TV browsers vary by brand and model year. The browser must support the file's codec; MP4 with H.264 video and AAC audio generally has broad support. StreamBox does not convert videos.