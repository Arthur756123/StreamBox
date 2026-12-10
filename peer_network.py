"""Opt-in LAN discovery for StreamBox peer-to-peer media sharing.

Only devices that explicitly enable Media delen advertise themselves and expose
catalog/media endpoints. Discovery uses a small UDP beacon; media data remains on
the sender and is requested over HTTP byte ranges by the receiving device.
"""
from __future__ import annotations

import ipaddress
import json
import socket
import threading
import time
import urllib.error
import urllib.request
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Callable

DISCOVERY_PORT = 48393
BEACON_MAGIC = "STREAMBOX_LAN_MEDIA_V1"
BEACON_INTERVAL = 3.0
PEER_TIMEOUT = 12.0


def is_private_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
        return address.is_private or address.is_loopback
    except ValueError:
        return False


@dataclass
class PeerRecord:
    device_id: str
    name: str
    address: str
    port: int
    last_seen: float
    catalog: list[dict[str, Any]] = field(default_factory=list)
    bandwidth_mbps: float = 0.0


class PeerRegistry:
    """Thread-safe peer table with expiry; kept separate for deterministic tests."""
    def __init__(self, timeout: float = PEER_TIMEOUT):
        self.timeout = float(timeout)
        self._lock = threading.RLock()
        self._peers: dict[str, PeerRecord] = {}

    def touch(self, device_id: str, name: str, address: str, port: int, now: float | None = None) -> bool:
        if not device_id or not is_private_address(address) or not (1 <= int(port) <= 65535):
            return False
        stamp = time.monotonic() if now is None else float(now)
        with self._lock:
            old = self._peers.get(device_id)
            if old and old.address == address and old.port == int(port):
                old.name = str(name or old.name)
                old.last_seen = stamp
            else:
                self._peers[device_id] = PeerRecord(device_id, str(name or "StreamBox-apparaat"),
                                                     address, int(port), stamp)
        return True

    def update_catalog(self, device_id: str, catalog: list[dict[str, Any]],
                       bandwidth_mbps: float | None = None) -> bool:
        with self._lock:
            peer = self._peers.get(device_id)
            if not peer:
                return False
            peer.catalog = list(catalog or [])
            if bandwidth_mbps is not None and bandwidth_mbps > 0:
                peer.bandwidth_mbps = float(bandwidth_mbps)
            return True

    def expire(self, now: float | None = None) -> list[str]:
        stamp = time.monotonic() if now is None else float(now)
        with self._lock:
            expired = [key for key, peer in self._peers.items()
                       if stamp - peer.last_seen > self.timeout]
            for key in expired:
                self._peers.pop(key, None)
            return expired

    def clear(self) -> None:
        with self._lock:
            self._peers.clear()

    def snapshots(self, now: float | None = None) -> list[dict[str, Any]]:
        self.expire(now)
        with self._lock:
            return [
                {"deviceId": p.device_id, "name": p.name, "address": p.address,
                 "port": p.port, "lastSeen": p.last_seen, "catalog": list(p.catalog),
                 "bandwidthMbps": p.bandwidth_mbps, "mediaCount": len(p.catalog)}
                for p in self._peers.values()
            ]


class PeerDiscovery:
    def __init__(self, service, port: int, device_id: str, device_name: str,
                 enabled: Callable[[], bool]):
        self.service = service
        self.port = int(port)
        self.device_id = device_id
        self.device_name = device_name
        self.enabled = enabled
        self.registry = PeerRegistry()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._fetching: set[str] = set()
        self._last_fetch: dict[str, float] = {}
        self._fetch_lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="StreamBoxPeerDiscovery", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self.registry.clear()

    def peers(self) -> list[dict[str, Any]]:
        return self.registry.snapshots()

    def _fetch_catalog(self, device_id: str, address: str, port: int) -> None:
        try:
            url = f"http://{address}:{port}/peer/catalog"
            request = urllib.request.Request(url, headers={"User-Agent": "StreamBox/0.3.3"})
            with urllib.request.urlopen(request, timeout=3.0) as response:
                payload = json.loads(response.read(8 * 1024 * 1024).decode("utf-8"))
            if payload.get("deviceId") != device_id:
                return
            items = payload.get("items", [])
            if not isinstance(items, list):
                return
            # A bounded 256 KiB range probe estimates link capacity, never downloads a whole title.
            bandwidth = self._measure_bandwidth(address, port, items)
            self.registry.update_catalog(device_id, items, bandwidth)
        except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError):
            return
        finally:
            with self._fetch_lock:
                self._fetching.discard(device_id)

    @staticmethod
    def _measure_bandwidth(address: str, port: int, items: list[dict[str, Any]]) -> float:
        sample = next((item for item in items if item.get("variants")), None)
        if not sample:
            return 0.0
        source_id = urllib.parse.quote(str(sample.get("id", "")), safe="")
        url = f"http://{address}:{port}/peer/media/{source_id}/0"
        request = urllib.request.Request(url, headers={"Range": "bytes=0-262143"})
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=3.0) as response:
                data = response.read(262144)
            elapsed = max(0.05, time.monotonic() - started)
            return (len(data) * 8 / 1_000_000) / elapsed
        except (OSError, urllib.error.URLError):
            return 0.0

    def _run(self) -> None:
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            receiver.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            receiver.bind(("", DISCOVERY_PORT))
            receiver.settimeout(0.5)
            sender.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            next_beacon = 0.0
            while not self._stop.is_set():
                now = time.monotonic()
                if self.enabled() and now >= next_beacon:
                    beacon = json.dumps({
                        "magic": BEACON_MAGIC, "deviceId": self.device_id,
                        "name": self.device_name, "port": self.port, "version": "x0.3.3",
                    }).encode("utf-8")
                    try:
                        sender.sendto(beacon, ("255.255.255.255", DISCOVERY_PORT))
                    except OSError:
                        pass
                    next_beacon = now + BEACON_INTERVAL
                try:
                    raw, address = receiver.recvfrom(4096)
                    packet = json.loads(raw.decode("utf-8"))
                    if packet.get("magic") != BEACON_MAGIC or packet.get("deviceId") == self.device_id:
                        continue
                    if not self.enabled() or not is_private_address(address[0]):
                        continue
                    device_id = str(packet.get("deviceId", ""))
                    port = int(packet.get("port", 0))
                    if not self.registry.touch(device_id, str(packet.get("name", "")), address[0], port):
                        continue
                    with self._fetch_lock:
                        last_fetch = self._last_fetch.get(device_id, 0.0)
                        if device_id not in self._fetching and time.monotonic() - last_fetch >= 20.0:
                            self._fetching.add(device_id)
                            self._last_fetch[device_id] = time.monotonic()
                            threading.Thread(
                                target=self._fetch_catalog, args=(device_id, address[0], port),
                                name=f"StreamBoxPeer-{device_id[:8]}", daemon=True,
                            ).start()
                except socket.timeout:
                    pass
                except (OSError, ValueError, TypeError, json.JSONDecodeError):
                    pass
                expired = self.registry.expire()
                if expired:
                    with self._fetch_lock:
                        for peer_id in expired:
                            self._last_fetch.pop(peer_id, None)
                    # Exclusive remote titles disappear from the next state poll.
        except OSError:
            # Sharing remains a usable local feature if UDP discovery is unavailable.
            return
        finally:
            receiver.close()
            sender.close()
