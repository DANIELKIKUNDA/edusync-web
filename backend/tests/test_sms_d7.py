"""D7 Networks SMS adapter (SMS_D7_INTEGRATION.md): documented contract with a simulated HTTP transport (no network,
no real token, no SMS sent), outcome classification, delivery reports behind an unguessable path secret."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from edusync.shared.messaging.sms_d7 import D7ConfigurationError, D7SmsProvider, parse_delivery_receipt

TOKEN = "d7-test-token-0000000000000000000000"        # format only: not a real token
DR = "dr-secret-000000000000000000000000"
SRC = Path(__file__).resolve().parents[1] / "src/edusync"


def run(coro):
    return asyncio.run(coro)


def provider(handler, **kw):
    return D7SmsProvider(api_token=kw.pop("api_token", TOKEN), originator=kw.pop("originator", "EDUSYNC"),
                         api_base="https://api.d7.test", transport=httpx.MockTransport(handler), **kw)


def test_send_follows_the_documented_contract():
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        assert request.method == "POST" and request.url.path == "/messages/v1/send"
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        assert json.loads(request.content) == {
            "messages": [{"channel": "sms", "recipients": ["+243810001234"], "content": "Bonjour", "msg_type": "text",
                          "data_coding": "auto"}],
            "message_globals": {"originator": "EDUSYNC", "report_url": f"https://app.test/api/v1/webhooks/d7/sms-dr/{DR}",
                                "tag": "edusync-delivery-42"}}
        return httpx.Response(200, json={"request_id": "d9835609-a4e0-10ea-a26a-eeafbe700fef", "status": "accepted",
                                         "created_at": "2027-01-02T07:30:00Z"})

    p = provider(handler, report_url=f"https://app.test/api/v1/webhooks/d7/sms-dr/{DR}")
    r = run(p.send_sms(to_e164="+243810001234", body="Bonjour", idempotency_key="edusync-delivery-42"))
    assert (r.outcome, r.provider_message_id) == ("SENT", "d9835609-a4e0-10ea-a26a-eeafbe700fef") and len(seen) == 1


def test_no_report_url_and_no_tag_when_not_configured():
    def handler(request: httpx.Request):
        assert json.loads(request.content)["message_globals"] == {"originator": "EDUSYNC"}
        return httpx.Response(200, json={"request_id": "r-1", "status": "accepted"})

    assert run(provider(handler).send_sms(to_e164="+243970001234", body="x")).outcome == "SENT"


@pytest.mark.parametrize("status,payload,headers,outcome,code", [
    (200, {"status": "accepted"}, {}, "RETRYABLE", "NO_PROVIDER_PROOF"),
    (429, {}, {"Retry-After": "12"}, "RETRYABLE", "PROVIDER_RATE_LIMITED"),
    (503, {}, {}, "RETRYABLE", "PROVIDER_HTTP_503"),
    (500, {}, {}, "RETRYABLE", "PROVIDER_HTTP_500"),
    (401, {"detail": {"code": "ACCESS_TOKEN_SIGNATURE_VERIFICATION_FAILED", "message": "x"}}, {}, "PERMANENT", "PROVIDER_CREDENTIALS"),
    (402, {"detail": [{"code": "INSUFFICIENT_CREDIT", "message": "x"}]}, {}, "PERMANENT", "PROVIDER_INSUFFICIENT_CREDIT"),
    (403, {}, {}, "PERMANENT", "PROVIDER_HTTP_403"),
    (422, {"detail": [{"loc": ["body"], "msg": "bad", "type": "value_error"}]}, {}, "PERMANENT", "PROVIDER_HTTP_422"),
    (400, {"detail": {"code": "INVALID_ORIGINATOR"}}, {}, "PERMANENT", "PROVIDER_HTTP_400_INVALID_ORIGINATOR"),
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
    assert run(provider(never).send_sms(to_e164="+243810001234", body="  ")).error_code == "EMPTY_MESSAGE"


def test_configuration_is_checked_before_any_call():
    with pytest.raises(D7ConfigurationError):
        provider(lambda r: None, api_token="")
    with pytest.raises(D7ConfigurationError):
        provider(lambda r: None, api_token="short")
    for bad in ("", "12345678", "INFO", "AB", "EDUSYNC-RDC"):
        with pytest.raises(D7ConfigurationError):
            provider(lambda r: None, originator=bad)
    with pytest.raises(D7ConfigurationError):
        D7SmsProvider(api_token=TOKEN, originator="EDUSYNC", api_base="http://api.d7networks.com")
    with pytest.raises(D7ConfigurationError):
        provider(lambda r: None, report_url="http://app.test/x")
    assert provider(lambda r: None, report_url="http://localhost/x", require_https_report=False).code == "d7"


def test_health_check_reads_a_status_without_sending():
    def handler(request):
        assert request.method == "GET" and request.url.path.startswith("/report/v1/message-log/")
        return httpx.Response(404, json={"detail": {"code": "MESSAGE_LOG_NOT_EXISTS"}})

    assert run(provider(handler).health_check()) == {}
    with pytest.raises(RuntimeError) as exc:
        run(provider(lambda r: httpx.Response(401, json={})).health_check())
    assert exc.value.health_code == "D7_TOKEN_REFUSED"


def test_factory_status_and_report_url():
    from edusync.shared.messaging.factory import BUILD_ERRORS, build_sms_provider, channel_status, d7_report_url, sms_max_tps
    base = dict(sms_provider="d7", d7_sms_originator="EDUSYNC", d7_sms_api_base="https://api.d7networks.com", d7_sms_dr_secret=DR,
                d7_sms_max_tps=4.0, public_app_url="https://app.myeducsync.com/", email_provider="disabled", push_provider="disabled",
                smtp_host="", smtp_from_email="", fcm_web_config_json="", fcm_vapid_public_key="", redis_url=None)
    p = build_sms_provider(SimpleNamespace(env="production", d7_sms_api_token=TOKEN, **base))
    assert p.code == "d7" and p._report_url == f"https://app.myeducsync.com/api/v1/webhooks/d7/sms-dr/{DR}"
    assert build_sms_provider(SimpleNamespace(env="production", d7_sms_api_token="", **base)) is None
    assert BUILD_ERRORS["sms"] == "D7_CONFIGURATION"
    assert d7_report_url(SimpleNamespace(**{**base, "d7_sms_dr_secret": "tooshort"})) == ""
    cfg = SimpleNamespace(env="production", d7_sms_api_token="", **base)     # the API never holds the token
    assert channel_status(cfg)["sms"] == {"provider": "d7", "state": "CONFIGURED", "sender_name_configured": True,
                                          "delivery_receipts": True}
    assert channel_status(SimpleNamespace(**{**vars(cfg), "d7_sms_originator": ""}))["sms"]["state"] == "INCOMPLETE"
    assert sms_max_tps(cfg) == 4.0


def test_receipts_follow_the_documented_statuses():
    assert parse_delivery_receipt({"request_id": "abc", "status": "delivered"}).status == "DELIVERED"
    for s in ("un_delivered", "not_reachable", "spam_content", "insufficient_credit"):
        r = parse_delivery_receipt({"request_id": "abc", "status": s})
        assert (r.status, r.error_code, r.provider_status) == ("FAILED", "UNDELIVERABLE", s)
    for s in ("sent", "scheduled"):
        assert parse_delivery_receipt({"request_id": "abc", "status": s}).status == "PENDING"
    assert parse_delivery_receipt({"status": "delivered"}) is None and parse_delivery_receipt({}) is None


def test_webhook_route_is_behind_a_constant_time_path_secret_and_accepts_form_or_json():
    s = (SRC / "modules/communications/api/webhooks.py").read_text(encoding="utf-8")
    route = s.split("@router.post('/d7/sms-dr/{secret}')", 1)[1]
    assert "len(expected) < 24 or not hmac.compare_digest(secret.encode(), expected.encode())" in route
    assert route.index("compare_digest") < route.index("await request.body()")
    assert "json.loads(raw)" in route and "parse_qs(" in route and "insert_provider_receipts" in route
    assert "'d7'" in (SRC / "modules/communications/providers.py").read_text(encoding="utf-8")
