"""What a browser may know to receive notifications."""
from __future__ import annotations

import json

from edusync.bootstrap.settings import is_protected_env


def public_push_config(settings) -> dict:
    """Public configuration for the browser: Firebase web app config + VAPID public key (never the service account)."""
    kind = (settings.push_provider or "disabled").lower()
    try:
        web = json.loads(settings.fcm_web_config_json) if settings.fcm_web_config_json else None
    except json.JSONDecodeError:
        web = None
    public_keys = {"apiKey", "authDomain", "projectId", "storageBucket", "messagingSenderId", "appId", "measurementId"}
    return {"provider": "fcm" if kind == "fcm" else ("fake" if kind in {"fake", "mock"} and not is_protected_env(settings.env) else "disabled"),
            "web_config": {k: v for k, v in (web or {}).items() if k in public_keys} or None,
            "vapid_public_key": settings.fcm_vapid_public_key or None}
