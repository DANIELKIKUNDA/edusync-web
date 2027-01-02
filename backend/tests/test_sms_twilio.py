"""Twilio SMS adapter (SMS_TWILIO_INTEGRATION.md): documented contract with a simulated HTTP transport (no network,
no real credentials, no SMS sent), outcome classification, signed status callbacks."""
import asyncio
import base64
import hashlib
import hmac
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode

import httpx
import pytest

from edusync.shared.messaging.sms_twilio import (TwilioConfigurationError, TwilioSmsProvider, expected_signature,
                                                 parse_delivery_receipt, verify_signature)

ACCOUNT = "AC" + "0" * 32                      # format only: not a real account
TOKEN = "auth-token-0000000000000000"
SID = "SM" + "a" * 32
CALLBACK = "https://app.test/api/v1/webhooks/twilio/sms-status"
SRC = Path(__file__).resolve().parents[1] / "src/edusync"


def run(coro):
    return asyncio.run(coro)


def provider(handler, **kw):
    return TwilioSmsProvider(account_sid=kw.pop("account_sid", ACCOUNT), auth_token=kw.pop("auth_token", TOKEN),
                             sender_id=kw.pop("sender_id", "EDUSYNC"), api_base="https://api.twilio.test",
                             transport=httpx.MockTransport(handler), **kw)


def test_send_follows_the_documented_contract():
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        assert request.method == "POST" and request.url.path == f"/2010-04-01/Accounts/{ACCOUNT}/Messages.json"
        assert request.headers["Authorization"] == "Basic " + base64.b64encode(f"{ACCOUNT}:{TOKEN}".encode()).decode()
        assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
        assert {k: v[0] for k, v in parse_qs(request.content.decode()).items()} == {
            "To": "+243810001234", "From": "EDUSYNC", "Body": "Bonjour é", "StatusCallback": CALLBACK}
        return httpx.Response(201, json={"sid": SID, "status": "queued", "error_code": None})

    r = run(provider(handler, status_callback_url=CALLBACK).send_sms(to_e164="+243810001234", body="Bonjour é",
                                                                      idempotency_key="edusync-delivery-42"))
    assert (r.outcome, r.provider_message_id) == ("SENT", SID) and len(seen) == 1


@pytest.mark.parametrize("status,payload,headers,outcome,code", [
    (201, {"status": "queued"}, {}, "RETRYABLE", "NO_PROVIDER_PROOF"),
    (201, {"sid": SID, "status": "failed", "error_code": 30007}, {}, "PERMANENT", "PROVIDER_30007"),
    (429, {"code": 20429, "status": 429}, {"Retry-After": "12"}, "RETRYABLE", "PROVIDER_RATE_LIMITED"),
    (503, {}, {}, "RETRYABLE", "PROVIDER_HTTP_503"),
    (401, {"code": 20003, "status": 401}, {}, "PERMANENT", "PROVIDER_CREDENTIALS"),
    (400, {"code": 21211, "status": 400}, {}, "INVALID_DESTINATION", "INVALID_DESTINATION"),
    (400, {"code": 21614, "status": 400}, {}, "INVALID_DESTINATION", "INVALID_DESTINATION"),
    (400, {"code": 21408, "status": 400}, {}, "PERMANENT", "PROVIDER_COUNTRY_NOT_ENABLED"),
    (400, {"code": 21606, "status": 400}, {}, "PERMANENT", "PROVIDER_HTTP_400_21606"),
    (403, {}, {}, "PERMANENT", "PROVIDER_HTTP_403"),
])
def test_error_classification(status, payload, headers, outcome, code):
    r = run(provider(lambda req: httpx.Response(status, json=payload, headers=headers)).send_sms(to_e164="+243810001234", body="x"))
    assert (r.outcome, r.error_code) == (outcome, code)
    assert TOKEN not in (r.error_detail or "")
    if status == 429:
        assert r.retry_after_seconds == 12


def test_network_failures_are_retryable_and_bad_inputs_never_reach_the_provider():
    def boom(exc):
        def handler(request):
            raise exc
        return handler

    assert run(provider(boom(httpx.ReadTimeout("t"))).send_sms(to_e164="+243810001234", body="x")).error_code == "PROVIDER_TIMEOUT"
    assert run(provider(boom(httpx.ConnectError("c"))).send_sms(to_e164="+243810001234", body="x")).error_code == "PROVIDER_NETWORK"
    never = lambda req: pytest.fail("the provider must not be called")   # noqa: E731
    assert run(provider(never).send_sms(to_e164="0810001234", body="x")).outcome == "INVALID_DESTINATION"
    assert run(provider(never).send_sms(to_e164="+243810001234", body=" ")).error_code == "EMPTY_MESSAGE"
    assert run(provider(never).send_sms(to_e164="+243810001234", body="a" * 1601)).error_code == "MESSAGE_TOO_LONG"


def test_configuration_is_checked_before_any_call():
    for kw in ({"account_sid": ""}, {"account_sid": "AC123"}, {"auth_token": ""}, {"sender_id": "INFO"},
               {"sender_id": "12345"}, {"status_callback_url": "http://app.test/x"}):
        with pytest.raises(TwilioConfigurationError):
            provider(lambda r: None, **kw)
    with pytest.raises(TwilioConfigurationError):
        TwilioSmsProvider(account_sid=ACCOUNT, auth_token=TOKEN, sender_id="EDUSYNC", api_base="http://api.twilio.com")
    assert provider(lambda r: None, status_callback_url="http://localhost/x", require_https_callback=False).code == "twilio"


def test_health_check_reads_the_account_without_sending():
    def handler(request):
        assert request.method == "GET" and request.url.path == f"/2010-04-01/Accounts/{ACCOUNT}.json"
        return httpx.Response(200, json={"sid": ACCOUNT, "status": "active"})

    assert run(provider(handler).health_check()) == {}
    with pytest.raises(RuntimeError) as exc:
        run(provider(lambda r: httpx.Response(401, json={"code": 20003})).health_check())
    assert exc.value.health_code == "TWILIO_CREDENTIALS_REFUSED"
    with pytest.raises(RuntimeError) as exc:
        run(provider(lambda r: httpx.Response(200, json={"status": "suspended"})).health_check())
    assert exc.value.health_code == "TWILIO_ACCOUNT_NOT_ACTIVE"


def test_factory_status_and_callback_url():
    from edusync.shared.messaging.factory import BUILD_ERRORS, build_sms_provider, channel_status, sms_max_tps, twilio_status_callback_url
    base = dict(sms_provider="twilio", twilio_sms_account_sid=ACCOUNT, twilio_sms_sender_id="EDUSYNC", twilio_sms_api_base="https://api.twilio.com",
                twilio_sms_receipts=True, twilio_sms_max_tps=4.0, public_app_url="https://app.myeducsync.com/", email_provider="disabled",
                push_provider="disabled", smtp_host="", smtp_from_email="", fcm_web_config_json="", fcm_vapid_public_key="", redis_url=None)
    p = build_sms_provider(SimpleNamespace(env="production", twilio_sms_auth_token=TOKEN, **base))
    assert p.code == "twilio" and p._callback == "https://app.myeducsync.com/api/v1/webhooks/twilio/sms-status"
    assert build_sms_provider(SimpleNamespace(env="production", twilio_sms_auth_token="", **base)) is None
    assert BUILD_ERRORS["sms"] == "TWILIO_CONFIGURATION"
    assert twilio_status_callback_url(SimpleNamespace(**{**base, "twilio_sms_receipts": False})) == ""
    cfg = SimpleNamespace(env="production", twilio_sms_auth_token=TOKEN, **base)
    assert channel_status(cfg)["sms"] == {"provider": "twilio", "state": "CONFIGURED", "sender_name_configured": True,
                                          "delivery_receipts": True}
    assert channel_status(SimpleNamespace(**{**vars(cfg), "twilio_sms_sender_id": ""}))["sms"]["state"] == "INCOMPLETE"
    assert sms_max_tps(cfg) == 4.0


def test_signature_follows_twilios_scheme():
    params = {"MessageSid": SID, "MessageStatus": "delivered", "ErrorCode": "", "To": "+243810001234"}
    data = CALLBACK + "ErrorCode" + "MessageSid" + SID + "MessageStatus" + "delivered" + "To" + "+243810001234"
    manual = base64.b64encode(hmac.new(TOKEN.encode(), data.encode(), hashlib.sha1).digest()).decode()
    assert expected_signature(CALLBACK, params, TOKEN) == manual
    assert verify_signature(manual, CALLBACK, params, TOKEN)
    assert not verify_signature(manual, CALLBACK, {**params, "MessageStatus": "failed"}, TOKEN)
    assert not verify_signature(manual, CALLBACK.replace("https", "http"), params, TOKEN)        # URL seen behind a proxy
    assert not verify_signature(manual, CALLBACK, params, "other-token-000000")
    assert not verify_signature(None, CALLBACK, params, TOKEN) and not verify_signature(manual, CALLBACK, params, "")


def test_receipts_follow_the_documented_statuses():
    assert parse_delivery_receipt({"MessageSid": SID, "MessageStatus": "delivered"}).status == "DELIVERED"
    for s in ("undelivered", "failed"):
        r = parse_delivery_receipt({"MessageSid": SID, "MessageStatus": s, "ErrorCode": "30003"})
        assert (r.status, r.error_code, r.provider_status) == ("FAILED", "UNDELIVERABLE", f"{s} 30003")
    for s in ("queued", "sending", "sent"):
        assert parse_delivery_receipt({"MessageSid": SID, "MessageStatus": s}).status == "PENDING"
    assert parse_delivery_receipt({"MessageSid": "x", "MessageStatus": "delivered"}) is None and parse_delivery_receipt({}) is None


def test_webhook_route_checks_the_signature_on_the_url_edusync_sent():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import edusync.modules.communications.api.webhooks as w
    from edusync.bootstrap.dependencies import get_services
    rows = []

    class Desk:
        def __init__(self, c):
            pass

        def insert_provider_receipts(self, r):
            rows.append(r)

    @contextmanager
    def tx():
        yield None

    cfg = SimpleNamespace(env="production", twilio_sms_auth_token=TOKEN, twilio_sms_receipts=True, public_app_url="https://app.test")
    services = SimpleNamespace(settings=cfg, platform_db=SimpleNamespace(platform_transaction=tx))
    app = FastAPI()
    app.include_router(w.router, prefix="/api/v1/webhooks")
    app.dependency_overrides[get_services] = lambda: services
    original, w.PostgresCommunicationsWebhookDesk = w.PostgresCommunicationsWebhookDesk, Desk
    try:
        client = TestClient(app)          # calls http://testserver/...: the signature must use the URL EduSync sent
        params = {"MessageSid": SID, "MessageStatus": "delivered", "ErrorCode": "", "AccountSid": ACCOUNT}
        body = urlencode(params)
        head = {"Content-Type": "application/x-www-form-urlencoded"}
        ok = client.post("/api/v1/webhooks/twilio/sms-status", content=body,
                         headers={**head, "X-Twilio-Signature": expected_signature(CALLBACK, params, TOKEN)})
        assert ok.status_code == 200 and rows == [{"m": SID, "ps": "delivered", "st": "DELIVERED"}]
        bad = client.post("/api/v1/webhooks/twilio/sms-status", content=body, headers={**head, "X-Twilio-Signature": "AAAA"})
        assert bad.status_code == 401 and len(rows) == 1
        cfg.twilio_sms_auth_token = ""
        assert client.post("/api/v1/webhooks/twilio/sms-status", content=body, headers=head).status_code == 404
    finally:
        w.PostgresCommunicationsWebhookDesk = original
    assert "'twilio'" in (SRC / "modules/communications/providers.py").read_text(encoding="utf-8")
