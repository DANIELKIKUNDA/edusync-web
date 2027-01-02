"""Twilio Programmable Messaging adapter (SMS_TWILIO_INTEGRATION.md).

Contract read in Twilio's public documentation (Message resource, webhooks security, DR Congo SMS guidelines,
2027-01-02), not reconstructed from memory:
  * Send: POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Messages.json, form-encoded To (E.164), From
    (alphanumeric sender id, e.g. EDUSYNC), Body (1,600 characters at most), StatusCallback; HTTP Basic authentication
    with the Account SID and the Auth Token shown in the Twilio Console.
    -> 201 {"sid": "SM<32 hex>", "status": "queued", "error_code": null, ...}. The sid is kept as provider_message_id.
  * Errors: {"code": <int>, "message": ..., "status": <http>}; 401 = credentials refused (20003), 429 = too many
    requests (20429), 400 with a numeric code for invalid destinations (21211 invalid To, 21614 landline, 21612 route
    not reachable, 21408 country not enabled in the Geo permissions of the account, 21606 / 21212 invalid From ...).
  * Status callback: Twilio POSTs form data (MessageSid, MessageStatus, ErrorCode, ...) to StatusCallback, signed with
    X-Twilio-Signature = Base64(HMAC-SHA1(Auth Token, <exact callback URL> + every parameter name and value, sorted by
    name)). Statuses: queued, sending, sent, delivered, undelivered, failed.
  * DR Congo guidelines: alphanumeric sender ids are supported without pre-registration and preserved; generic ids
    (INFO, Verify, Notify) must be avoided; Airtel does not deliver numeric senders.
Twilio documents no idempotency key on message creation: the adapter sends once per attempt; a timeout stays RETRYABLE
as for Orange. Credentials never appear in an error code, a log line or an API response.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re

import httpx

from edusync.shared.messaging.ports import (INVALID_DESTINATION, PERMANENT, RETRYABLE, SENT, DeliveryReceipt,
                                            SendResult, safe_error)
from edusync.shared.messaging.sender_id import sender_problem

DEFAULT_API_BASE = "https://api.twilio.com"
_ACCOUNT_RX = re.compile(r"AC[0-9a-fA-F]{32}")
_SID_RX = re.compile(r"(SM|MM)[0-9a-fA-F]{32}")
MAX_BODY = 1600
INVALID_DESTINATION_CODES = {21211, 21214, 21217, 21407, 21612, 21614, 21610}
FINAL_DELIVERED = {"delivered"}
FINAL_FAILED = {"undelivered", "failed"}


class TwilioConfigurationError(RuntimeError):
    pass


def validate_account_sid(account_sid: str) -> str:
    sid = (account_sid or "").strip()
    if not _ACCOUNT_RX.fullmatch(sid):
        raise TwilioConfigurationError("Twilio : Account SID absent ou au mauvais format (AC suivi de 32 caractères)")
    return sid


class TwilioSmsProvider:
    code = "twilio"

    def __init__(self, *, account_sid: str, auth_token: str, sender_id: str, api_base: str = DEFAULT_API_BASE,
                 status_callback_url: str = "", require_https_callback: bool = True, timeout_seconds: float = 15.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.account_sid = validate_account_sid(account_sid)
        token = (auth_token or "").strip()
        if len(token) < 16 or any(ch.isspace() for ch in token):
            raise TwilioConfigurationError("Twilio : Auth Token absent ou au mauvais format")
        problem = sender_problem(sender_id)
        if problem:
            raise TwilioConfigurationError(f"Twilio : {problem}")
        base = (api_base or DEFAULT_API_BASE).strip().rstrip("/")
        if not base.startswith("https://"):
            raise TwilioConfigurationError("Twilio : l'adresse de l'API doit commencer par https://")
        callback = (status_callback_url or "").strip()
        if callback and require_https_callback and not callback.startswith("https://"):
            raise TwilioConfigurationError("Twilio : l'adresse des accusés de réception doit commencer par https://")
        self._token = token
        self.sender_id = sender_id.strip()
        self.api_base = base
        self._callback = callback
        self._timeout = timeout_seconds
        self._transport = transport

    def _auth(self) -> httpx.BasicAuth:
        return httpx.BasicAuth(self.account_sid, self._token)

    async def health_check(self) -> dict:
        """Authenticated read of the account itself (no SMS sent, nothing debited): 200 = credentials accepted."""
        async with httpx.AsyncClient(timeout=20, transport=self._transport) as client:
            r = await client.get(f"{self.api_base}/2010-04-01/Accounts/{self.account_sid}.json", auth=self._auth())
        if r.status_code == 200:
            status = str((_json(r).get("status") or "")).lower()
            if status and status != "active":
                exc = RuntimeError("Twilio account not active")
                exc.health_code = "TWILIO_ACCOUNT_NOT_ACTIVE"          # type: ignore[attr-defined]
                exc.health_detail = safe_error(status)                  # type: ignore[attr-defined]
                raise exc
            return {}
        exc = RuntimeError(f"Twilio HTTP {r.status_code}")
        exc.health_code = "TWILIO_CREDENTIALS_REFUSED" if r.status_code in (401, 403) else f"TWILIO_HTTP_{r.status_code}"   # type: ignore[attr-defined]
        exc.health_detail = f"HTTP {r.status_code}"                                                                          # type: ignore[attr-defined]
        raise exc

    async def send_sms(self, *, to_e164: str, body: str, idempotency_key: str | None = None) -> SendResult:
        digits = to_e164[1:] if to_e164.startswith("+") else ""
        if not (digits.isdigit() and 8 <= len(digits) <= 15):
            return SendResult(INVALID_DESTINATION, error_code="INVALID_DESTINATION")
        if not (body or "").strip():
            return SendResult(PERMANENT, error_code="EMPTY_MESSAGE")
        if len(body) > MAX_BODY:
            return SendResult(PERMANENT, error_code="MESSAGE_TOO_LONG")
        form = {"To": to_e164, "From": self.sender_id, "Body": body}
        if self._callback:
            form["StatusCallback"] = self._callback
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                r = await client.post(f"{self.api_base}/2010-04-01/Accounts/{self.account_sid}/Messages.json",
                                      data=form, auth=self._auth(), headers={"Accept": "application/json"})
        except httpx.TimeoutException:
            return SendResult(RETRYABLE, error_code="PROVIDER_TIMEOUT")
        except httpx.HTTPError:
            return SendResult(RETRYABLE, error_code="PROVIDER_NETWORK")
        return classify_send_response(r)


def _json(r: httpx.Response) -> dict:
    try:
        data = r.json()
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, ValueError):
        return {}


def classify_send_response(r: httpx.Response) -> SendResult:
    status = r.status_code
    data = _json(r)
    if status in (200, 201):
        sid = str(data.get("sid") or "").strip()
        if not _SID_RX.fullmatch(sid):
            return SendResult(RETRYABLE, error_code="NO_PROVIDER_PROOF", error_detail=f"HTTP {status}")
        if str(data.get("status") or "").lower() == "failed":
            return SendResult(PERMANENT, error_code=safe_error(f"PROVIDER_{data.get('error_code') or 'FAILED'}"), error_detail=f"HTTP {status}")
        return SendResult(SENT, provider_message_id=sid)
    code = data.get("code") if isinstance(data.get("code"), int) else None
    detail = f"HTTP {status}" + (f" {code}" if code else "")
    retry_after = int(r.headers["Retry-After"]) if r.headers.get("Retry-After", "").isdigit() else None
    if status == 429 or code == 20429:
        return SendResult(RETRYABLE, error_code="PROVIDER_RATE_LIMITED", retry_after_seconds=retry_after or 30, error_detail=detail)
    if status in (408, 500, 502, 503, 504):
        return SendResult(RETRYABLE, error_code=f"PROVIDER_HTTP_{status}", retry_after_seconds=retry_after, error_detail=detail)
    if status == 401 or code == 20003:
        return SendResult(PERMANENT, error_code="PROVIDER_CREDENTIALS", error_detail=detail)
    if code in INVALID_DESTINATION_CODES:
        return SendResult(INVALID_DESTINATION, error_code="INVALID_DESTINATION", error_detail=detail)
    if code == 21408:
        return SendResult(PERMANENT, error_code="PROVIDER_COUNTRY_NOT_ENABLED", error_detail=detail)
    if 400 <= status < 500:
        return SendResult(PERMANENT, error_code=safe_error(f"PROVIDER_HTTP_{status}_{code or ''}".rstrip("_")), error_detail=detail)
    return SendResult(RETRYABLE, error_code=f"PROVIDER_HTTP_{status}", error_detail=detail)


def expected_signature(url: str, params: dict[str, str], auth_token: str) -> str:
    """Twilio's documented scheme: exact URL + every parameter name and value, sorted by name, HMAC-SHA1, Base64."""
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    return base64.b64encode(hmac.new(auth_token.encode(), data.encode("utf-8"), hashlib.sha1).digest()).decode()


def verify_signature(header: str | None, url: str, params: dict[str, str], auth_token: str) -> bool:
    if not header or not auth_token or not url:
        return False
    return hmac.compare_digest(header.strip().encode(), expected_signature(url, params, auth_token).encode())


def parse_delivery_receipt(params: dict) -> DeliveryReceipt | None:
    """Status callback -> receipt keyed by MessageSid. delivered proves delivery; undelivered / failed are FAILED;
    queued / sending / sent stay PENDING (SENT)."""
    sid = str((params or {}).get("MessageSid") or (params or {}).get("SmsSid") or "").strip()
    status = str((params or {}).get("MessageStatus") or (params or {}).get("SmsStatus") or "").strip().lower()
    if not _SID_RX.fullmatch(sid) or not status:
        return None
    if status in FINAL_DELIVERED:
        return DeliveryReceipt(sid, "DELIVERED", status)
    if status in FINAL_FAILED:
        code = safe_error(str((params or {}).get("ErrorCode") or ""))
        return DeliveryReceipt(sid, "FAILED", f"{status} {code}".strip()[:64], "UNDELIVERABLE")
    return DeliveryReceipt(sid, "PENDING", safe_error(status))
