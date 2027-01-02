"""D7 Networks SMS API adapter (SMS_D7_INTEGRATION.md).

Contract read in D7 Networks' public documentation (d7networks.com/docs: Send SMS, Get Status, Receive SMS postback,
2027-01-02), not reconstructed from memory:
  * Base URL https://api.d7networks.com ; "Authorization: Bearer <api token>" created by the account owner in the D7
    portal (self-service, 10 free test SMS for a new account).
  * Send: POST {base}/messages/v1/send, JSON {"messages": [{"channel": "sms", "recipients": ["+243..."],
    "content": "...", "msg_type": "text", "data_coding": "auto"}], "message_globals": {"originator": "EDUSYNC",
    "report_url": "...", "tag": "..."}} -> 200 {"request_id": <uuid>, "status": "accepted", "created_at": ...}.
    EduSync sends one recipient per request, so request_id identifies the SMS (the delivery report carries it too).
  * Errors: 401 token refused (ACCESS_TOKEN_SIGNATURE_VERIFICATION_FAILED), 402 INSUFFICIENT_CREDIT, 403 no access,
    422 validation error (detail: [{loc, msg, type}]), 400 invalid parameters.
  * Status: GET {base}/report/v1/message-log/{request_id}; an unknown id answers 404 MESSAGE_LOG_NOT_EXISTS.
  * Delivery reports: D7 POSTs {"request_id", "msg_id", "recipient", "originator", "status", "tag"} to report_url
    (documented as form data, example in JSON: both are accepted) and expects HTTP 200. Statuses: delivered, sent,
    scheduled, un_delivered (the status read also lists not_reachable, spam_content, insufficient_credit).
    D7 documents no signature: the callback is protected like Orange's, by an unguessable path secret.
D7 documents no Idempotency-Key: the delivery key goes in "tag" so that a doubtful send can be matched in D7's logs.
Known point to check at the first real test: D7 says a custom sender id must be registered through its support
(4 to 10 days) and that local DR Congo traffic requires it.
The API token never appears in an error code, a log line or an API response.
"""
from __future__ import annotations

import json

import httpx

from edusync.shared.messaging.ports import (INVALID_DESTINATION, PERMANENT, RETRYABLE, SENT, DeliveryReceipt,
                                            SendResult, safe_error)
from edusync.shared.messaging.sender_id import sender_problem

DEFAULT_API_BASE = "https://api.d7networks.com"
FINAL_DELIVERED = {"delivered"}
FINAL_FAILED = {"un_delivered", "undelivered", "not_reachable", "spam_content", "insufficient_credit"}


class D7ConfigurationError(RuntimeError):
    pass


class D7SmsProvider:
    code = "d7"

    def __init__(self, *, api_token: str, originator: str, api_base: str = DEFAULT_API_BASE, report_url: str = "",
                 require_https_report: bool = True, timeout_seconds: float = 15.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        token = (api_token or "").strip()
        if len(token) < 20 or any(ch.isspace() for ch in token):
            raise D7ConfigurationError("D7 Networks : jeton d'API absent ou au mauvais format")
        problem = sender_problem(originator)
        if problem:
            raise D7ConfigurationError(f"D7 Networks : {problem}")
        base = (api_base or DEFAULT_API_BASE).strip().rstrip("/")
        if not base.startswith("https://"):
            raise D7ConfigurationError("D7 Networks : l'adresse de l'API doit commencer par https://")
        report = (report_url or "").strip()
        if report and require_https_report and not report.startswith("https://"):
            raise D7ConfigurationError("D7 Networks : l'adresse des accusés de réception doit commencer par https://")
        self._token = token
        self.originator = originator.strip()
        self.api_base = base
        self._report_url = report
        self._timeout = timeout_seconds
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}", "Accept": "application/json", "Content-Type": "application/json"}

    async def health_check(self) -> dict:
        """Authenticated status read of a request id that cannot exist (no SMS sent, nothing debited): 404 proves the
        token is accepted; 401 / 403 mean a refused token."""
        async with httpx.AsyncClient(timeout=20, transport=self._transport) as client:
            r = await client.get(f"{self.api_base}/report/v1/message-log/00000000-0000-0000-0000-000000000000",
                                 headers=self._headers())
        if r.status_code in (404, 200):
            return {}
        exc = RuntimeError(f"D7 Networks HTTP {r.status_code}")
        exc.health_code = "D7_TOKEN_REFUSED" if r.status_code in (401, 403) else f"D7_HTTP_{r.status_code}"   # type: ignore[attr-defined]
        exc.health_detail = f"HTTP {r.status_code}"                                                             # type: ignore[attr-defined]
        raise exc

    async def send_sms(self, *, to_e164: str, body: str, idempotency_key: str | None = None) -> SendResult:
        digits = to_e164[1:] if to_e164.startswith("+") else ""
        if not (digits.isdigit() and 8 <= len(digits) <= 15):
            return SendResult(INVALID_DESTINATION, error_code="INVALID_DESTINATION")
        if not (body or "").strip():
            return SendResult(PERMANENT, error_code="EMPTY_MESSAGE")
        message_globals: dict[str, str] = {"originator": self.originator}
        if self._report_url:
            message_globals["report_url"] = self._report_url
        if idempotency_key:
            message_globals["tag"] = idempotency_key[:100]
        payload = {"messages": [{"channel": "sms", "recipients": [to_e164], "content": body, "msg_type": "text",
                                 "data_coding": "auto"}], "message_globals": message_globals}
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                r = await client.post(f"{self.api_base}/messages/v1/send", json=payload, headers=self._headers())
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


def _detail_code(data: dict) -> str:
    detail = data.get("detail")
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        detail = detail[0]
    if isinstance(detail, dict):
        return str(detail.get("code") or "").strip()
    return ""


def classify_send_response(r: httpx.Response) -> SendResult:
    status = r.status_code
    data = _json(r)
    detail = f"HTTP {status}"
    if status in (200, 201, 202):
        request_id = str(data.get("request_id") or "").strip()
        if not request_id or len(request_id) > 180:
            return SendResult(RETRYABLE, error_code="NO_PROVIDER_PROOF", error_detail=detail)
        return SendResult(SENT, provider_message_id=request_id)
    code = _detail_code(data)
    if code:
        detail = f"HTTP {status} {safe_error(code)}"
    retry_after = int(r.headers["Retry-After"]) if r.headers.get("Retry-After", "").isdigit() else None
    if status == 429:
        return SendResult(RETRYABLE, error_code="PROVIDER_RATE_LIMITED", retry_after_seconds=retry_after or 30, error_detail=detail)
    if status in (408, 500, 502, 503, 504):
        return SendResult(RETRYABLE, error_code=f"PROVIDER_HTTP_{status}", retry_after_seconds=retry_after, error_detail=detail)
    if status == 401:
        return SendResult(PERMANENT, error_code="PROVIDER_CREDENTIALS", error_detail=detail)
    if status == 402:
        return SendResult(PERMANENT, error_code="PROVIDER_INSUFFICIENT_CREDIT", error_detail=detail)
    if 400 <= status < 500:
        return SendResult(PERMANENT, error_code=safe_error(f"PROVIDER_HTTP_{status}_{code}".rstrip("_")), error_detail=detail)
    return SendResult(RETRYABLE, error_code=f"PROVIDER_HTTP_{status}", error_detail=detail)


def parse_delivery_receipt(payload: dict) -> DeliveryReceipt | None:
    """D7 postback -> receipt, keyed by request_id (what the send returned). delivered proves delivery; un_delivered and
    the other final failures are FAILED; sent / scheduled stay PENDING (SENT)."""
    message_id = str((payload or {}).get("request_id") or "").strip()
    status = str((payload or {}).get("status") or "").strip().lower()
    if not message_id or len(message_id) > 180 or not status:
        return None
    if status in FINAL_DELIVERED:
        return DeliveryReceipt(message_id, "DELIVERED", status)
    if status in FINAL_FAILED:
        return DeliveryReceipt(message_id, "FAILED", status, "UNDELIVERABLE")
    return DeliveryReceipt(message_id, "PENDING", safe_error(status))
