"""HTTP server for the local StreamBox WebView, including byte-range video streaming."""
from __future__ import annotations

import json
import mimetypes
import ipaddress
import socket
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import threading
from urllib.parse import parse_qs, unquote, urlparse

from backend import StreamBoxService


class StreamBoxHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, service: StreamBoxService, web_root: Path,
                 *, portal_root: Path | None = None, browser_portal: bool = False):
        self.service = service
        self.web_root = web_root.resolve()
        self.portal_root = Path(portal_root).resolve() if portal_root else None
        self.browser_portal = bool(browser_portal)
        super().__init__(address, StreamBoxRequestHandler)


class StreamBoxRequestHandler(BaseHTTPRequestHandler):
    server: StreamBoxHTTPServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # Keep the launched app's console quiet.
        pass

    def _json(self, value, status=200):
        raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _body(self):
        length = min(int(self.headers.get("Content-Length", "0")), 2_000_000)
        return json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

    def _remote_client(self) -> bool:
        try:
            return not ipaddress.ip_address(self.client_address[0].split("%", 1)[0]).is_loopback
        except ValueError:
            return True

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if self.server.browser_portal:
            return self._browser_portal_get(path)
        remote_client = self._remote_client()
        if remote_client:
            try:
                address = ipaddress.ip_address(self.client_address[0].split("%", 1)[0])
            except ValueError:
                return self._json({"error": "Niet toegestaan."}, 403)
            if not address.is_private or not self.server.service.media_sharing_enabled:
                return self._json({"error": "Media delen is niet beschikbaar."}, 403)
            if not (path.startswith("/peer/") or path.startswith("/asset/")):
                return self._json({"error": "Alleen gedeelde media is beschikbaar op het netwerk."}, 403)

        if path == "/api/state":
            return self._json(self.server.service.state())
        if path == "/peer/health":
            if not self.server.service.media_sharing_enabled:
                return self._json({"error": "Media delen staat uit."}, 403)
            return self._json({"deviceId": self.server.service.device_id, "enabled": True})
        if path == "/peer/catalog":
            try:
                return self._json(self.server.service.peer_catalog())
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
        if path.startswith("/peer/media/"):
            if not self.server.service.media_sharing_enabled:
                return self._json({"error": "Media delen staat uit."}, 403)
            parts = path.split("/")
            if len(parts) == 5:
                try:
                    media_id, variant = parts[3], int(parts[4])
                except ValueError:
                    return self._json({"error": "Ongeldige gedeelde videokeuze."}, 400)
                return self._send_file(self.server.service.video_path(media_id, variant), ranged=True)
            return self._json({"error": "Ongeldige gedeelde mediaverwijzing."}, 404)
        if path.startswith("/peer/asset/"):
            if not self.server.service.media_sharing_enabled:
                return self._json({"error": "Media delen staat uit."}, 403)
            key = path.split("/", 3)[3] if len(path.split("/")) > 3 else ""
            return self._send_file(self.server.service.asset_path(key), cache=True)
        if path.startswith("/remote/"):
            parts = path.split("/")
            if len(parts) == 4:
                try:
                    media_id, variant = parts[2], int(parts[3])
                except ValueError:
                    return self._json({"error": "Ongeldige netwerkvideokeuze."}, 400)
                return self._send_remote_file(media_id, variant)
            return self._json({"error": "Ongeldige netwerkmediaverwijzing."}, 404)
        if path.startswith("/asset/"):
            return self._send_file(self.server.service.asset_path(path.split("/", 2)[2]), cache=True)
        if path.startswith("/media/"):
            parts = path.split("/")
            if len(parts) == 4:
                try:
                    media_id, variant = parts[2], int(parts[3])
                except ValueError:
                    return self._json({"error": "Ongeldige videokeuze."}, 400)
                return self._send_file(self.server.service.video_path(media_id, variant), ranged=True)
        return self._static(path)

    def _browser_portal_get(self, path: str):
        """Serve a read-only, browser-friendly portal; never expose local controls."""
        if not self.server.service.browser_sharing_enabled:
            return self._json({"error": "Browserdeling staat uit."}, 403)
        if self._remote_client():
            try:
                address = ipaddress.ip_address(self.client_address[0].split("%", 1)[0])
            except ValueError:
                return self._json({"error": "Niet toegestaan."}, 403)
            if not address.is_private:
                return self._json({"error": "Alleen privé-netwerken zijn toegestaan."}, 403)

        if path == "/api/health":
            return self._json({"ok": True, "version": "x0.3.3"})
        if path == "/api/catalog":
            try:
                return self._json(self.server.service.browser_catalog())
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
        if path.startswith("/api/asset/"):
            key = path.split("/", 3)[3] if len(path.split("/")) > 3 else ""
            return self._send_file(self.server.service.asset_path(key), cache=True)
        if path.startswith("/api/media/"):
            parts = path.split("/")
            if len(parts) == 5:
                try:
                    media_id, variant = parts[3], int(parts[4])
                except ValueError:
                    return self._json({"error": "Ongeldige videokeuze."}, 400)
                return self._send_file(self.server.service.video_path(media_id, variant), ranged=True)
            return self._json({"error": "Ongeldige mediaverwijzing."}, 404)
        return self._portal_static(path)

    def _portal_static(self, url_path: str):
        if not self.server.portal_root:
            return self._json({"error": "Browserinterface ontbreekt."}, 503)
        relative = "index.html" if url_path in ("", "/") else url_path.lstrip("/")
        target = (self.server.portal_root / relative).resolve()
        if target != self.server.portal_root and self.server.portal_root not in target.parents:
            return self._json({"error": "Niet toegestaan."}, 403)
        if not target.is_file():
            return self._json({"error": "Niet gevonden."}, 404)
        return self._send_file(target, cache=target.suffix in {".css", ".js", ".svg"})

    def _send_remote_file(self, media_id: str, variant: int):
        info = self.server.service.remote_variant_info(media_id, variant)
        if not info:
            return self._json({"error": "Het andere apparaat is niet meer beschikbaar."}, 404)
        source_id = urllib.parse.quote(info["sourceId"], safe="")
        upstream_url = f"http://{info['address']}:{info['port']}/peer/media/{source_id}/{variant}"
        range_header = self.headers.get("Range")
        try:
            if range_header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
                if not match:
                    return self._json({"error": "Ongeldige byte-range."}, 416)
                left, right = match.groups()
                total_size = int(info["variant"].get("size") or 0)
                if left:
                    start = int(left)
                    end = int(right) if right else total_size - 1
                elif right:
                    suffix_length = int(right)
                    start = max(0, total_size - suffix_length)
                    end = total_size - 1
                else:
                    return self._json({"error": "Lege byte-range."}, 416)
                if total_size <= 0 or start >= total_size or end < start:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                end = min(end, total_size - 1)
                length = end - start + 1
                request = urllib.request.Request(
                    upstream_url, headers={"Range": f"bytes={start}-{end}"}
                )
                def fetch():
                    with urllib.request.urlopen(request, timeout=30.0) as response:
                        if response.status != 206:
                            raise OSError(f"Bronapparaat antwoordde met HTTP {response.status}")
                        return response.read(length + 1)
                remote_key = f"{info['peerId']}:{info['sourceId']}:{variant}"
                # Cache normal browser-sized ranges only. Large ranges stream
                # directly to avoid unbounded memory or cache allocations.
                if length <= 4 * 1024 * 1024:
                    with self.server.service.cache.open_remote_range(
                        remote_key, start, length, fetch
                    ) as stream:
                        data = stream.read(length + 1)
                    if len(data) != length:
                        return self._json({"error": "De netwerkbron leverde een onvolledige videobuffer."}, 502)
                    self.send_response(206)
                    self.send_header("Content-Type", info["variant"].get("mimeType") or "application/octet-stream")
                    self.send_header("Content-Length", str(length))
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(data)
                    return
                # Large ranges are relayed in bounded chunks instead of being
                # accumulated in RAM or written beyond the configured cache cap.
                with urllib.request.urlopen(request, timeout=30.0) as response:
                    if response.status != 206:
                        return self._json({"error": f"Bronapparaat antwoordde met HTTP {response.status}"}, 502)
                    self.send_response(206)
                    self.send_header("Content-Type", info["variant"].get("mimeType") or "application/octet-stream")
                    self.send_header("Content-Length", str(length))
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    if self.command != "HEAD":
                        remaining = length
                        while remaining:
                            chunk = response.read(min(512 * 1024, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                return
            request = urllib.request.Request(upstream_url)
            with urllib.request.urlopen(request, timeout=15.0) as response:
                self.send_response(response.status)
                for header in ("Content-Type", "Content-Length", "Accept-Ranges", "Content-Range"):
                    value = response.headers.get(header)
                    if value:
                        self.send_header(header, value)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if self.command != "HEAD":
                    while True:
                        chunk = response.read(512 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
        except (OSError, urllib.error.URLError, BrokenPipeError, ConnectionResetError) as exc:
            try:
                self._json({"error": f"Netwerkstream onderbroken: {exc}"}, 502)
            except OSError:
                pass

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        if self.server.browser_portal:
            if not self.server.service.browser_sharing_enabled:
                return self._json({"error": "Browser sharing is disabled."}, 403)
            if self._remote_client():
                try:
                    address = ipaddress.ip_address(self.client_address[0].split("%", 1)[0])
                except ValueError:
                    return self._json({"error": "Not allowed."}, 403)
                if not address.is_private:
                    return self._json({"error": "Private networks only."}, 403)
            path = urlparse(self.path).path
            if path == "/api/progress":
                try:
                    return self._json(self.server.service.save_browser_progress(self._body()))
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    return self._json({"error": str(exc)}, 400)
            return self._json({"error": "The browser portal is read-only except playback progress."}, 405)
        # LAN peers may only read the explicitly shared catalog/assets/media.
        # The local control API (library, settings, progress, favorites) is loopback-only.
        if self._remote_client():
            return self._json({"error": "De lokale StreamBox-bediening is alleen beschikbaar op dit apparaat."}, 403)
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/library":
                return self._json(self.server.service.set_library(body.get("root", "")))
            if path == "/api/progress":
                return self._json(self.server.service.save_progress(body))
            if path == "/api/favorite":
                return self._json({"favorite": self.server.service.toggle_favorite(str(body.get("id", "")))})
            if path == "/api/watched":
                self.server.service.mark_watched(str(body.get("id", "")))
                return self._json({"ok": True})
            if path == "/api/network/settings":
                return self._json(self.server.service.set_network_settings(
                    bool(body.get("enabled", False)), str(body.get("quality", "auto"))
                ))
            if path == "/api/browser-share/settings":
                return self._json(self.server.service.set_browser_sharing(
                    bool(body.get("enabled", False))
                ))
            if path == "/api/ui/settings":
                return self._json(self.server.service.set_ui_preferences(
                    str(body.get("language", "en")),
                    str(body.get("defaultResolution", "highest")),
                    bool(body.get("gpuAcceleration", True)),
                ))
            if path == "/api/cache/settings":
                result = self.server.service.set_cache_settings(
                    bool(body.get("enabled", True)), int(body.get("maxMb", 512))
                )
                return self._json(result)
            if path == "/api/cache/clear":
                self.server.service.cache.clear()
                return self._json(self.server.service.cache.stats())
            if path == "/api/rescan":
                root = self.server.service.root
                if not root:
                    return self._json({"error": "Kies eerst een bibliotheekmap."}, 400)
                return self._json(self.server.service.set_library(root))
            return self._json({"error": "Niet gevonden."}, 404)
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            return self._json({"error": str(exc)}, 400)
        except Exception as exc:  # return useful diagnostics instead of leaving UI stuck
            return self._json({"error": f"Interne fout: {exc}"}, 500)

    def _send_file(self, file_path: Path | None, *, ranged=False, cache=False):
        if not file_path or not file_path.is_file():
            return self._json({"error": "Bestand niet gevonden."}, 404)
        try:
            size = file_path.stat().st_size
            start, end, status = 0, max(0, size - 1), 200
            range_header = self.headers.get("Range") if ranged else None
            if range_header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
                if not match:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                left, right = match.groups()
                if left:
                    start = int(left)
                    end = int(right) if right else end
                elif right:
                    length = int(right)
                    start = max(0, size - length)
                if start >= size or end < start:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                end = min(end, size - 1)
                status = 206
            length = max(0, end - start + 1) if size else 0
            content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            if ranged:
                self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Cache-Control", "public, max-age=3600" if cache else "no-store")
            self.end_headers()
            if self.command == "HEAD" or not length:
                return
            if ranged:
                for chunk in self.server.service.cache.iter_range(file_path, start, length):
                    self.wfile.write(chunk)
            else:
                cache_context = self.server.service.cache.open_file(file_path) if cache else file_path.open("rb")
                with cache_context as stream:
                    remaining = length
                    while remaining:
                        chunk = stream.read(min(512 * 1024, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _static(self, url_path: str):
        relative = "index.html" if url_path in ("", "/") else url_path.lstrip("/")
        target = (self.server.web_root / relative).resolve()
        if target != self.server.web_root and self.server.web_root not in target.parents:
            return self._json({"error": "Niet toegestaan."}, 403)
        if not target.is_file():
            return self._json({"error": "Niet gevonden."}, 404)
        return self._send_file(target, cache=target.suffix in {".css", ".js", ".svg"})


def start_server(service: StreamBoxService, web_root: Path):
    # The listener is LAN-reachable for peer streaming; the request handler
    # strictly limits non-loopback clients to explicit /peer and /asset routes.
    server = StreamBoxHTTPServer(("0.0.0.0", 0), service, web_root)
    thread = threading.Thread(target=server.serve_forever, name="StreamBoxLocalServer", daemon=True)
    thread.start()
    service.start_network(server.server_port)
    portal_root = Path(web_root) / "browser"
    browser_host = BrowserShareHost(service, web_root, portal_root)
    service.attach_browser_share_host(browser_host)
    return server, f"http://127.0.0.1:{server.server_port}/"


def _best_lan_ipv4() -> str | None:
    """Return the active private IPv4 address without sending network traffic."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
        parsed = ipaddress.ip_address(address)
        if parsed.is_private and not parsed.is_loopback and not parsed.is_link_local:
            return address
    except OSError:
        pass
    finally:
        probe.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM):
            address = info[4][0]
            parsed = ipaddress.ip_address(address)
            if parsed.is_private and not parsed.is_loopback and not parsed.is_link_local:
                return address
    except OSError:
        pass
    return None


class BrowserShareHost:
    """Optional LAN HTTP host for TVs and phones without the StreamBox app."""

    def __init__(self, service: StreamBoxService, web_root: Path, portal_root: Path,
                 *, port_candidates=(80, 8765, 0), advertise_mdns: bool = True):
        self.service = service
        self.web_root = Path(web_root)
        self.portal_root = Path(portal_root)
        self.port_candidates = tuple(port_candidates)
        self.advertise_mdns = bool(advertise_mdns)
        self._server: StreamBoxHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._zeroconf = None
        self._service_info = None
        self._lock = threading.RLock()
        self._port: int | None = None
        self._ip: str | None = None
        self._hostname: str | None = None
        self._mdns_available = False

    def start(self) -> dict:
        with self._lock:
            if self._server:
                return self.state()
            last_error = None
            for candidate in self.port_candidates:
                try:
                    server = StreamBoxHTTPServer(
                        ("0.0.0.0", int(candidate)), self.service, self.web_root,
                        portal_root=self.portal_root, browser_portal=True,
                    )
                    break
                except OSError as exc:
                    last_error = exc
            else:
                raise OSError(f"Browserserver kon niet starten: {last_error}")
            self._server = server
            self._port = int(server.server_port)
            self._ip = _best_lan_ipv4()
            self._thread = threading.Thread(
                target=server.serve_forever, name="StreamBoxBrowserPortal", daemon=True
            )
            self._thread.start()
            self._register_mdns()
            return self.state()

    def _register_mdns(self) -> None:
        if not self.advertise_mdns or not self._ip or not self._port:
            return
        try:
            from zeroconf import ServiceInfo, Zeroconf
            zc = Zeroconf()
            suffix = self.service.device_id.replace("-", "")[:6]
            candidates = ("streambox.local.", f"streambox-{suffix}.local.")
            for host in candidates:
                info = ServiceInfo(
                    "_http._tcp.local.",
                    f"StreamBox Browser {suffix}._http._tcp.local.",
                    addresses=[socket.inet_aton(self._ip)],
                    port=self._port,
                    properties={"path": b"/", "application": b"StreamBox"},
                    server=host,
                )
                try:
                    zc.register_service(info)
                    self._zeroconf = zc
                    self._service_info = info
                    self._hostname = host.rstrip(".")
                    self._mdns_available = True
                    return
                except Exception:
                    continue
            zc.close()
        except Exception:
            # Some networks/Windows setups block multicast DNS. The IP URL remains usable.
            self._zeroconf = None
            self._service_info = None
            self._hostname = None
            self._mdns_available = False

    def stop(self) -> None:
        with self._lock:
            server, self._server = self._server, None
            thread, self._thread = self._thread, None
            zc, self._zeroconf = self._zeroconf, None
            info, self._service_info = self._service_info, None
            self._mdns_available = False
            self._hostname = None
            self._port = None
        if zc:
            try:
                if info:
                    zc.unregister_service(info)
                zc.close()
            except Exception:
                pass
        if server:
            server.shutdown()
            server.server_close()
        if thread and thread.is_alive():
            thread.join(timeout=1.5)

    def state(self) -> dict:
        with self._lock:
            port, ip, hostname, mdns = self._port, self._ip, self._hostname, self._mdns_available
            running = self._server is not None
        url = None
        ip_url = None
        if running and port:
            host = hostname or "streambox.local"
            suffix = "" if port == 80 else f":{port}"
            url = f"http://{host}{suffix}/"
            if ip:
                ip_url = f"http://{ip}{suffix}/"
        return {
            "running": running, "url": url if mdns else None, "ipUrl": ip_url,
            "hostname": hostname, "port": port, "mdnsAvailable": mdns,
        }
