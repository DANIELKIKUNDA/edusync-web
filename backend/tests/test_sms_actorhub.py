"""ACTOR Hub SMS adapter (SMS_ACTORHUB_INTEGRATION.md): documented contract with a simulated HTTP transport (no network,
no real key, no SMS sent), outcome classification, sandbox keys refused outside development, signed delivery receipts."""
import asyncio
import hashlib
import hmac
import json
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from edusync.shared.messaging.sms_actorhub import (ActorHubConfigurationError, ActorHubSmsProvider, parse_delivery_receipt,
                                                   validate_sender_id, verify_signature)

LIVE = "ahk_live_testkey0000000000000000"      # format only: not a real key
TEST = "ahk_test_testkey0000000000000000"
SRC = Path(__file__).resolve().parents[1] / "src/edusync"


def run(coro):
    return asyncio.run(coro)


def provider(handler, key=LIVE, **kw):
    return ActorHubSmsProvider(api_key=key, sender_id=kw.pop("sender_id", "EDUSYNC"), api_base="https://api.actorhub.test/v1",
                               transport=httpx.MockTransport(handler), **kw)


def test_send_follows_the_documented_contract():
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        assert request.method == "POST" and request.url.path == "/v1/sms/send"
        assert request.headers["Authorization"] == f"Bearer {LIVE}"
        assert request.headers["Idempotency-Key"] == "edusync-delivery-42"
        assert json.loads(request.content) == {"to": "+243810001234", "message": "Bonjour", "from": "EDUSYNC"}
        return httpx.Response(201, json={"id": "0d6f2c0e-8b8a-4f5a-9f4e-1f2a3b4c5d6e", "platformMessageId": "p-1",
                                         "status": "SUBMITTED", "segments": 1, "encoding": "GSM7"})

    r = run(provider(handler).send_sms(to_e164="+243810001234", body="Bonjour", idempotency_key="edusync-delivery-42"))
    assert (r.outcome, r.provider_message_id) == ("SENT", "0d6f2c0e-8b8a-4f5a-9f4e-1f2a3b4c5d6e") and len(seen) == 1


def test_the_worker_gives_one_stable_idempotency_key_per_delivery():
    w = (SRC / "modules/communications/worker.py").read_text(encoding="utf-8")
    assert "idempotency_key=f\"edusync-delivery-{row['id']}\"" in w        # same key on every retry of one delivery


@pytest.mark.parametrize("status,payload,headers,outcome,code", [
    (429, {}, {"Retry-After": "12"}, "RETRYABLE", "PROVIDER_RATE_LIMITED"),
    (503, {}, {}, "RETRYABLE", "PROVIDER_HTTP_503"),
    (500, {}, {}, "RETRYABLE", "PROVIDER_HTTP_500"),
    (400, {"statusCode": 400, "code": "VALIDATION_ERROR"}, {}, "PERMANENT", "PROVIDER_HTTP_400_VALIDATION_ERROR"),
    (401, {"statusCode": 401}, {}, "PERMANENT", "PROVIDER_CREDENTIALS"),
    (402, {"statusCode": 402, "code": "SMS_NO_RATE"}, {}, "INVALID_DESTINATION", "INVALID_DESTINATION"),
    (402, {"statusCode": 402, "code": "SMS_RATE_CURRENCY_MISMATCH"}, {}, "PERMANENT", "PROVIDER_HTTP_402_SMS_RATE_CURRENCY_MISMATCH"),
    (403, {"statusCode": 403}, {}, "PERMANENT", "PROVIDER_HTTP_403"),
    (409, {"statusCode": 409}, {}, "PERMANENT", "IDEMPOTENCY_CONFLICT"),
    (201, {"status": "SUBMITTED"}, {}, "RETRYABLE", "NO_PROVIDER_PROOF"),
])
def test_error_classification(status, payload, headers, outcome, code):
    r = run(provider(lambda request: httpx.Response(status, json=payload, headers=headers)).send_sms(to_e164="+243810001234", body="x"))
    assert (r.outcome, r.error_code) == (outcome, code)
    if status == 429:
        assert r.retry_after_seconds == 12
    assert LIVE not in json.dumps(r.__dict__)


def test_network_failures_are_retryable_and_bad_inputs_never_reach_the_provider():
    def timeout(request):
        raise httpx.ConnectTimeout("t")

    def network(request):
        raise httpx.ConnectError("down")

    assert run(provider(timeout).send_sms(to_e164="+243810001234", body="x")).error_code == "PROVIDER_TIMEOUT"
    assert run(provider(network).send_sms(to_e164="+243810001234", body="x")).error_code == "PROVIDER_NETWORK"
    for to in ("0810001234", "+24381000123456789", "+243 81"):
        assert run(provider(timeout).send_sms(to_e164=to, body="x")).outcome == "INVALID_DESTINATION"
    assert run(provider(timeout).send_sms(to_e164="+243810001234", body="x" * 1601)).error_code == "MESSAGE_TOO_LONG"
    assert run(provider(timeout).send_sms(to_e164="+243810001234", body="  ")).error_code == "EMPTY_MESSAGE"


def test_configuration_is_checked_before_any_call():
    for kw in ({"api_key": ""}, {"api_key": "sk_live_x"}, {"sender_id": ""}, {"sender_id": "243810001234"},
               {"sender_id": "INFO"}, {"sender_id": "Nom trop long"}, {"api_base": "http://api.actorhub.cloud/v1"}):
        with pytest.raises(ActorHubConfigurationError):
            ActorHubSmsProvider(**{"api_key": LIVE, "sender_id": "EDUSYNC", **kw})
    assert validate_sender_id("EDUSYNC") == "EDUSYNC" and validate_sender_id("CSAPN2") == "CSAPN2"


def test_sandbox_keys_and_answers_never_count_as_real_sms():
    with pytest.raises(ActorHubConfigurationError):
        ActorHubSmsProvider(api_key=TEST, sender_id="EDUSYNC")                  # refused unless development allows it
    sandbox = lambda request: httpx.Response(201, json={"id": "sbx_1", "status": "SUBMITTED", "sandbox": True})  # noqa: E731
    assert run(provider(sandbox, key=TEST, allow_sandbox=True).send_sms(to_e164="+243810001234", body="x")).outcome == "SENT"
    r = run(provider(sandbox).send_sms(to_e164="+243810001234", body="x"))     # a live key that gets a sandbox answer
    assert (r.outcome, r.error_code) == ("PERMANENT", "SANDBOX_RESPONSE_REFUSED")


def test_factory_status_and_runtime_guard():
    from edusync.shared.messaging.factory import BUILD_ERRORS, build_sms_provider, channel_status, sms_max_tps
    base = dict(sms_provider="actorhub", actorhub_sms_sender_id="EDUSYNC", actorhub_sms_api_base="https://api.actorhub.cloud/v1",
                actorhub_sms_webhook_secret="", actorhub_sms_max_tps=3.0, email_provider="disabled", push_provider="disabled",
                smtp_host="", smtp_from_email="", fcm_web_config_json="", fcm_vapid_public_key="", redis_url=None)
    assert build_sms_provider(SimpleNamespace(env="production", actorhub_sms_api_key=LIVE, **base)).code == "actorhub"
    assert build_sms_provider(SimpleNamespace(env="dev", actorhub_sms_api_key=TEST, **base)).sandbox is True
    assert build_sms_provider(SimpleNamespace(env="staging", actorhub_sms_api_key=TEST, **base)) is None
    assert BUILD_ERRORS["sms"] == "ACTORHUB_SANDBOX_KEY_REFUSED"
    cfg = SimpleNamespace(env="production", actorhub_sms_api_key="", **base)     # the API never holds the key
    st = channel_status(cfg)["sms"]
    assert st == {"provider": "actorhub", "state": "CONFIGURED", "sender_name_configured": True, "delivery_receipts": False}
    assert channel_status(SimpleNamespace(**{**vars(cfg), "actorhub_sms_sender_id": ""}))["sms"]["state"] == "INCOMPLETE"
    assert sms_max_tps(cfg) == 3.0
    s = (SRC / "bootstrap/settings.py").read_text(encoding="utf-8")
    assert 'actorhub_sms_api_key or "").strip().startswith("ahk_test_")' in s


# ---------------------------------------------------------------- signed delivery receipts
def sign(body: bytes, secret="whsec_testsecret0000000000", t=None):
    t = int(time.time()) if t is None else t
    return f"t={t},v1=" + hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()


def test_signature_is_checked_on_the_raw_body():
    body = b'{"id":"abc","status":"DELIVERED"}'
    secret = "whsec_testsecret0000000000"
    assert verify_signature(sign(body), body, secret)
    stamp, good = sign(body).split(",v1=")
    rotated = f"{stamp},v1=deadbeef,v1={good}"
    assert verify_signature(rotated, body, secret)                                         # one matching v1 is enough
    assert not verify_signature(sign(body), body + b" ", secret)                           # body changed
    assert not verify_signature(sign(body, secret="whsec_other"), body, secret)            # wrong secret
    assert not verify_signature(sign(body, t=int(time.time()) - 301), body, secret)        # older than 5 minutes
    assert not verify_signature(None, body, secret) and not verify_signature("v1=abc", body, secret)
    assert not verify_signature(sign(body), body, "")


def test_receipts_follow_the_documented_statuses():
    assert parse_delivery_receipt({"id": "abc", "status": "DELIVERED"}).status == "DELIVERED"
    for s in ("UNDELIVERED", "EXPIRED"):
        r = parse_delivery_receipt({"id": "abc", "status": s})
        assert (r.status, r.error_code, r.provider_status) == ("FAILED", "UNDELIVERABLE", s)
    assert parse_delivery_receipt({"id": "abc", "status": "SUBMITTED"}).status == "PENDING"
    assert parse_delivery_receipt({"status": "DELIVERED"}) is None and parse_delivery_receipt({}) is None


def test_webhook_route_is_signed_idempotent_and_ignores_sandbox_receipts_in_production():
    s = (SRC / "modules/communications/api/webhooks.py").read_text(encoding="utf-8")
    route = s.split("@router.post('/actorhub/sms-dr')", 1)[1]
    assert "await request.body()" in route and "verify_signature(request.headers.get('X-ActorHub-Signature'), raw, secret)" in route
    assert route.index("verify_signature") < route.index("json.loads(raw)")             # verified before parsing
    assert "payload.get('simulated') is True and is_protected_env(cfg.env)" in route
    assert "insert_provider_receipts" in route
