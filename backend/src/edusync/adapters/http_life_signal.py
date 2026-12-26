"""The outside watchman reached by HTTPS (Healthchecks.io or any compatible « dead man's switch »): a plain GET when
everything is fine, POST <url>/fail with the reasons otherwise. The address holds a secret identifier: it is never logged."""
from __future__ import annotations

import logging
import urllib.request

log = logging.getLogger("edusync.heartbeat")


def _http(url: str, data: bytes | None) -> None:
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"User-Agent": "edusync-heartbeat", "Content-Type": "text/plain; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=10) as r:   # noqa: S310 — https enforced by http_watchman()
        r.read(256)


class HttpWatchman:
    def __init__(self, url: str, send=_http):
        self._url, self._send = url, send

    def all_is_well(self) -> None:
        self._send(self._url, None)

    def in_trouble(self, message: str) -> None:
        self._send(self._url.rstrip("/") + "/fail", message.encode("utf-8"))


def http_watchman(address: str | None, send=_http) -> HttpWatchman | None:
    """None: no watchman configured, or an address that is not https."""
    url = (address or "").strip()
    if not url:
        return None
    if not url.startswith("https://"):
        log.warning("EDUSYNC_HEARTBEAT_URL ignorée : seule une adresse https est acceptée")
        return None
    return HttpWatchman(url, send)
