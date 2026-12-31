"""ACTOR Hub SMS API adapter (SMS_ACTORHUB_INTEGRATION.md).

Contract read in ACTOR Hub's public developer documentation (actorhub.cloud/developpeurs and the SMS migration guide,
2026-12-31), not reconstructed from memory:
  * Base URL https://api.actorhub.cloud/v1 ; fixed API key sent as "Authorization: Bearer ahk_live_..." (or X-Api-Key).
    Keys "ahk_test_..." run in a sandbox: same checks, no SMS sent, nothing debited. A key only reaches the routes of its
    scopes (sms:send to send, sms:read to read a message back).
  * Send: POST {base}/sms/send, JSON {"to": "+243...", "message": <1 600 characters max>, "from": <approved sender id>},
    header Idempotency-Key (the same request replayed within 24 h returns the first answer, no new SMS) ->
    201 {"id", "platformMessageId", "status": "SUBMITTED", "segments", "encoding"}; sandbox ids start with "sbx_" and the
    body carries "sandbox": true.
  * Errors {"statusCode", "error", "message", "code", ...}: 400 VALIDATION_ERROR, 401 key refused, 402 SMS_NO_RATE
    (destination not covered: only +243 today) / SMS_RATE_CURRENCY_MISMATCH, 403 scope, blocklist, content filter or
    sender id not allowed, 409 Idempotency-Key reused with another body, 429 rate limit (Retry-After), 503 operator
    unavailable (retry with the same Idempotency-Key).
  * Delivery receipts: signed webhooks. Header X-ActorHub-Signature "t=<unix>,v1=<hex>" (several v1 during a secret
    rotation), HMAC-SHA256 of "<t>.<raw body>" with the whsec_ secret, timestamps older than 5 minutes rejected. Body
    {"id", "status": SUBMITTED|DELIVERED|UNDELIVERED|EXPIRED, "errorCode", ...}. Sandbox receipts carry "simulated": true.
Known limits stated by ACTOR Hub (to check at the first real test): on the DR Congo route the sender id shown on the
phone is not guaranteed yet, and real messages stay SUBMITTED (no operator receipt yet).
The API key never appears in an error code, a log line or an API response.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time

import httpx

from edusync.shared.messaging.ports import (INVALID_DESTINATION, PERMANENT, RETRYABLE, SENT, DeliveryReceipt,
                                            SendResult, safe_error)

DEFAULT_API_BASE = "https://api.actorhub.cloud/v1"
MAX_MESSAGE_CHARS = 1600                         # documented limit of the "message" field
SIGNATURE_TOLERANCE_SECONDS = 300                # documented: reject timestamps older than 5 minutes
_KEY_RX = re.compile(r"ahk_(live|test)_[A-Za-z0-9_\-]{8,}")
_SENDER_RX = re.compile(r"[A-Za-z0-9]{3,11}")
# Sender ids that operators usually refuse as too generic (and Airtel does not deliver numeric senders).
GENERIC_SENDERS = frozenset({"INFO", "SMS", "TEST", "ALERT", "ALERTE", "NOTIF", "NOREPLY"})
FINAL_DELIVERED = {"DELIVERED"}
FINAL_FAILED = {"UNDELIVERED", "EXPIRED"}


class ActorHubConfigurationError(RuntimeError):
    pass


def is_sandbox_key(api_key: str | None) -> bool:
    return (api_key or "").strip().startswith("ahk_test_")


def validate_sender_id(sender_id: str) -> str:
    """Alphanumeric sender id (3 to 11 characters, at least one letter, not a generic word): Airtel does not deliver
    SMS sent from a number, and the sender must be approved by ACTOR Hub before a live send."""
    s = (sender_id or "").strip()
    if not _SENDER_RX.fullmatch(s) or s.isdigit():
        raise ActorHubConfigurationError("ACTOR Hub : nom d'expéditeur de 3 à 11 lettres ou chiffres, avec au moins une lettre")
    if s.upper() in GENERIC_SENDERS:
        raise ActorHubConfigurationError("ACTOR Hub : nom d'expéditeur trop générique (choisir par exemple EDUSYNC)")
    return s


class ActorHubSmsProvider:
    code = "actorhub"

    def __init__(self, *, api_key: str, sender_id: str, api_base: str = DEFAULT_API_BASE, allow_sandbox: bool = False,
                 timeout_seconds: float = 15.0, transport: httpx.AsyncBaseTransport | None = None):
        key = (api_key or "").strip()
        if not _KEY_RX.fullmatch(key):
            raise ActorHubConfigurationError("ACTOR Hub : clé API absente ou au mauvais format (ahk_live_… ou ahk_test_…)")
        if is_sandbox_key(key) and not allow_sandbox:
            raise ActorHubConfigurationError("ACTOR Hub : clé de test (sandbox) refusée hors développement")
        base = (api_base or DEFAULT_API_BASE).strip().rstrip("/")
        if not base.startswith("https://"):
            raise ActorHubConfigurationError("ACTOR Hub : l'adresse de l'API doit commencer par https://")
        self._api_key = key
        self.sender_id = validate_sender_id(sender_id)
        self.api_base = base
        self.sandbox = is_sandbox_key(key)
        self._allow_sandbox = allow_sandbox
        self._timeout = timeout_seconds
        self._transport = transport

    def _headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        h = {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}
        if idempotency_key:
            h["Idempotency-Key"] = idempotency_key[:200]
        return h

    async def health_check(self) -> dict:
        """Authenticated read of a message id that cannot exist (no SMS sent, nothing debited): 400 / 404 prove the key
        is accepted; 401 / 403 mean a refused key or a missing sms:read scope."""
        async with httpx.AsyncClient(timeout=20, transport=self._transport) as client:
            r = await client.get(f"{self.api_base}/sms/00000000-0000-0000-0000-000000000000", headers=self._headers())
        if r.status_code in (400, 404, 200):
            return {"sandbox": self.sandbox}
        exc = RuntimeError(f"ACTOR Hub HTTP {r.status_code}")
        exc.health_code = "ACTORHUB_KEY_REFUSED" if r.status_code in (401, 403) else f"ACTORHUB_HTTP_{r.status_code}"   # type: ignore[attr-defined]
        exc.health_detail = f"HTTP {r.status_code}"                                                                         # type: ignore[attr-defined]
        raise exc

    async def send_sms(self, *, to_e164: str, body: str, idempotency_key: str | None = None) -> SendResult:
        digits = to_e164[1:] if to_e164.startswith("+") else ""
        if not (digits.isdigit() and 6 <= len(digits) <= 15):
            return SendResult(INVALID_DESTINATION, error_code="INVALID_DESTINATION")
        if not (body or "").strip():
            return SendResult(PERMANENT, error_code="EMPTY_MESSAGE")
        if len(body) > MAX_MESSAGE_CHARS:
            return SendResult(PERMANENT, error_code="MESSAGE_TOO_LONG")
        payload = {"to": to_e164, "message": body, "from": self.sender_id}
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                r = await client.post(f"{self.api_base}/sms/send", json=payload, headers=self._headers(idempotency_key))
        except httpx.TimeoutException:
            return SendResult(RETRYABLE, error_code="PROVIDER_TIMEOUT")
        except httpx.HTTPError:
            return SendResult(RETRYABLE, error_code="PROVIDER_NETWORK")
        return classify_send_response(r, allow_sandbox=self._allow_sandbox)


def _json(r: httpx.Response) -> dict:
    try:
        data = r.json()
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, ValueError):
        return {}


def classify_send_response(r: httpx.Response, *, allow_sandbox: bool = False) -> SendResult:
    status = r.status_code
    data = _json(r)
    detail = f"HTTP {status}"
    if status in (200, 201):
        message_id = str(data.get("id") or "").strip()
        if not message_id or len(message_id) > 180:
            return SendResult(RETRYABLE, error_code="NO_PROVIDER_PROOF", error_detail=detail)
        if (data.get("sandbox") is True or message_id.startswith("sbx_")) and not allow_sandbox:
            # A sandbox answer sends nothing: it must never be recorded as a real SMS (nor consume a school's credits).
            return SendResult(PERMANENT, error_code="SANDBOX_RESPONSE_REFUSED", error_detail=detail)
        return SendResult(SENT, provider_message_id=message_id)
    code = str(data.get("code") or "").strip()
    if code:
        detail = f"HTTP {status} {safe_error(code)}"
    retry_after = None
    if r.headers.get("Retry-After", "").isdigit():
        retry_after = int(r.headers["Retry-After"])
    if status == 429:
        return SendResult(RETRYABLE, error_code="PROVIDER_RATE_LIMITED", retry_after_seconds=retry_after or 30, error_detail=detail)
    if status in (408, 500, 502, 503, 504):
        return SendResult(RETRYABLE, error_code=f"PROVIDER_HTTP_{status}", retry_after_seconds=retry_after, error_detail=detail)
    if status == 402 and code == "SMS_NO_RATE":
        return SendResult(INVALID_DESTINATION, error_code="INVALID_DESTINATION", error_detail=detail)   # destination not covered
    if status == 401:
        return SendResult(PERMANENT, error_code="PROVIDER_CREDENTIALS", error_detail=detail)
    if status == 409:
        return SendResult(PERMANENT, error_code="IDEMPOTENCY_CONFLICT", error_detail=detail)
    if 400 <= status < 500:
        return SendResult(PERMANENT, error_code=safe_error(f"PROVIDER_HTTP_{status}_{code}".rstrip("_")), error_detail=detail)
    return SendResult(RETRYABLE, error_code=f"PROVIDER_HTTP_{status}", error_detail=detail)


# ------------------------------------------------------------------ delivery receipts (signed webhook)
def verify_signature(header: str | None, raw_body: bytes, secret: str, *, now: float | None = None,
                     tolerance: int = SIGNATURE_TOLERANCE_SECONDS) -> bool:
    """X-ActorHub-Signature "t=<unix>,v1=<hex>[,v1=<hex>]": HMAC-SHA256 of "<t>.<raw body>" with the webhook secret,
    compared in constant time; one matching v1 is enough (secret rotation); old or future timestamps are refused."""
    if not header or not secret:
        return False
    stamp, signatures = None, []
    for part in header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            stamp = value.strip()
        elif key == "v1" and value.strip():
            signatures.append(value.strip())
    if not stamp or not stamp.isdigit() or not signatures:
        return False
    current = time.time() if now is None else now
    if abs(current - int(stamp)) > tolerance:
        return False
    expected = hmac.new(secret.encode(), stamp.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s.lower()) for s in signatures)


def parse_delivery_receipt(payload: dict) -> DeliveryReceipt | None:
    """ACTOR Hub webhook body -> receipt. DELIVERED proves delivery; UNDELIVERED and EXPIRED are failures;
    SUBMITTED stays PENDING (SENT)."""
    message_id = str((payload or {}).get("id") or "").strip()
    status = str((payload or {}).get("status") or "").strip().upper()
    if not message_id or len(message_id) > 180 or not status:
        return None
    if status in FINAL_DELIVERED:
        return DeliveryReceipt(message_id, "DELIVERED", status)
    if status in FINAL_FAILED:
        return DeliveryReceipt(message_id, "FAILED", status, "UNDELIVERABLE")
    return DeliveryReceipt(message_id, "PENDING", safe_error(status))
