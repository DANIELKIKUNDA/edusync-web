"""Short-lived signed links: the only way a browser reads a stored document."""
from __future__ import annotations

import base64
import hashlib
import hmac
import time


def _link_key(settings) -> bytes:
    secret = settings.document_link_secret or ("edusync-document-links:" + settings.jwt_secret)
    return hashlib.sha256(secret.encode("utf-8")).digest()


def sign_link(settings, *, document_id: str, school_id: str, user_id: str, now: float | None = None) -> tuple[str, int]:
    exp = int((now or time.time()) + settings.document_link_seconds)
    payload = f"{document_id}.{school_id}.{user_id}.{exp}"
    mac = hmac.new(_link_key(settings), payload.encode(), hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=") + "." + base64.urlsafe_b64encode(mac).decode().rstrip("=")
    return token, exp


def verify_link(settings, token: str, *, now: float | None = None) -> dict[str, str]:
    try:
        body, mac = token.split(".", 1)
        payload = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode()
        given = base64.urlsafe_b64decode(mac + "=" * (-len(mac) % 4))
        document_id, school_id, user_id, exp = payload.split(".")
    except Exception as exc:  # noqa: BLE001
        raise PermissionError("Lien invalide") from exc
    expected = hmac.new(_link_key(settings), payload.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(given, expected):
        raise PermissionError("Lien invalide")
    if int(exp) < int(now or time.time()):
        raise PermissionError("Lien expiré")
    return {"document_id": document_id, "school_id": school_id, "user_id": user_id}
