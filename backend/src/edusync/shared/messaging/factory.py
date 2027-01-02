"""Builds the configured provider of each channel. Returns None when the channel is disabled or not configured:
deliveries then fail cleanly (PROVIDER_NOT_CONFIGURED) instead of being reported as sent. Fake providers are
refused in every protected environment (staging, production), whatever the configuration says."""
from __future__ import annotations

import logging

from edusync.bootstrap.settings import is_protected_env

log = logging.getLogger("edusync.messaging")
BUILD_ERRORS: dict[str, str] = {}     # last configuration error per channel (code only, never a value) — for the diagnosis


def _kind(value: str | None) -> str:
    return (value or "disabled").strip().lower()


def build_sms_provider(cfg):
    kind = _kind(cfg.sms_provider)
    if kind in {"fake", "mock", "sandbox"}:
        if is_protected_env(cfg.env):
            return None
        from edusync.shared.messaging.fakes import FakeSmsProvider
        return FakeSmsProvider(cfg.redis_url)
    if kind == "orange":
        from edusync.shared.messaging.sms_orange import OrangeConfigurationError, OrangeSmsProvider
        try:
            return OrangeSmsProvider(client_id=cfg.orange_sms_client_id, client_secret=cfg.orange_sms_client_secret,
                                     sender_address=cfg.orange_sms_sender_address, sender_name=cfg.orange_sms_sender_name,
                                     api_base=cfg.orange_sms_api_base, redis_url=cfg.redis_url)
        except OrangeConfigurationError as exc:
            log.warning("sms provider not configured: %s", exc)
    if kind == "actorhub":
        from edusync.shared.messaging.sms_actorhub import ActorHubConfigurationError, ActorHubSmsProvider, is_sandbox_key
        protected = is_protected_env(cfg.env)
        try:
            return ActorHubSmsProvider(api_key=getattr(cfg, "actorhub_sms_api_key", ""), sender_id=getattr(cfg, "actorhub_sms_sender_id", ""),
                                       api_base=getattr(cfg, "actorhub_sms_api_base", "") or "https://api.actorhub.cloud/v1",
                                       allow_sandbox=not protected)
        except ActorHubConfigurationError as exc:
            sandbox = protected and is_sandbox_key(getattr(cfg, "actorhub_sms_api_key", ""))
            BUILD_ERRORS["sms"] = "ACTORHUB_SANDBOX_KEY_REFUSED" if sandbox else "ACTORHUB_CONFIGURATION"
            log.warning("sms provider not configured: %s", BUILD_ERRORS["sms"])
    if kind == "d7":
        from edusync.shared.messaging.sms_d7 import D7ConfigurationError, D7SmsProvider
        protected = is_protected_env(cfg.env)
        try:
            return D7SmsProvider(api_token=getattr(cfg, "d7_sms_api_token", ""), originator=getattr(cfg, "d7_sms_originator", ""),
                                 api_base=getattr(cfg, "d7_sms_api_base", "") or "https://api.d7networks.com",
                                 report_url=d7_report_url(cfg), require_https_report=protected)
        except D7ConfigurationError:
            BUILD_ERRORS["sms"] = "D7_CONFIGURATION"
            log.warning("sms provider not configured: %s", BUILD_ERRORS["sms"])
    if kind == "twilio":
        from edusync.shared.messaging.sms_twilio import TwilioConfigurationError, TwilioSmsProvider
        try:
            return TwilioSmsProvider(account_sid=getattr(cfg, "twilio_sms_account_sid", ""), auth_token=getattr(cfg, "twilio_sms_auth_token", ""),
                                     sender_id=getattr(cfg, "twilio_sms_sender_id", ""),
                                     api_base=getattr(cfg, "twilio_sms_api_base", "") or "https://api.twilio.com",
                                     status_callback_url=twilio_status_callback_url(cfg), require_https_callback=is_protected_env(cfg.env))
        except TwilioConfigurationError:
            BUILD_ERRORS["sms"] = "TWILIO_CONFIGURATION"
            log.warning("sms provider not configured: %s", BUILD_ERRORS["sms"])
    return None


def twilio_status_callback_url(cfg) -> str:
    """Exact status-callback address sent with each Twilio message. The API rebuilds the SAME string to check
    X-Twilio-Signature (Twilio signs the URL it called), so both sides take it from here. Empty = no receipts."""
    base = (getattr(cfg, "public_app_url", "") or "").strip().rstrip("/")
    if not base or not (getattr(cfg, "twilio_sms_receipts", True)):
        return ""
    return f"{base}/api/v1/webhooks/twilio/sms-status"


def d7_report_url(cfg) -> str:
    """Delivery-report address sent with each D7 message: D7 documents no signature, so the path carries the
    unguessable EDUSYNC_D7_SMS_DR_SECRET (checked in constant time by the API). Empty = no delivery report asked."""
    secret = (getattr(cfg, "d7_sms_dr_secret", "") or "").strip()
    base = (getattr(cfg, "public_app_url", "") or "").strip().rstrip("/")
    if len(secret) < 24 or not base:
        return ""
    return f"{base}/api/v1/webhooks/d7/sms-dr/{secret}"


def sms_max_tps(cfg) -> float:
    """Sending pace of one worker process for the configured SMS provider."""
    if _kind(cfg.sms_provider) == "actorhub":
        return float(getattr(cfg, "actorhub_sms_max_tps", 5.0) or 5.0)
    if _kind(cfg.sms_provider) == "d7":
        return float(getattr(cfg, "d7_sms_max_tps", 5.0) or 5.0)
    if _kind(cfg.sms_provider) == "twilio":
        return float(getattr(cfg, "twilio_sms_max_tps", 5.0) or 5.0)
    return float(getattr(cfg, "orange_sms_max_tps", 5.0) or 5.0)


def _sms_status(cfg, kind: str) -> tuple[bool, bool, bool]:
    """(configured, sender name configured, delivery receipts) judged on the NON-secret settings the API holds."""
    if kind == "actorhub":
        sender = bool(getattr(cfg, "actorhub_sms_sender_id", ""))
        return sender, sender, bool(getattr(cfg, "actorhub_sms_webhook_secret", ""))
    if kind == "d7":
        sender = bool(getattr(cfg, "d7_sms_originator", ""))
        return sender, sender, len((getattr(cfg, "d7_sms_dr_secret", "") or "").strip()) >= 24
    if kind == "twilio":
        sender = bool(getattr(cfg, "twilio_sms_sender_id", ""))
        return sender, sender, bool(getattr(cfg, "twilio_sms_auth_token", "")) and bool(twilio_status_callback_url(cfg))
    return (bool(cfg.orange_sms_client_id and cfg.orange_sms_sender_address), bool(cfg.orange_sms_sender_name),
            bool(cfg.orange_sms_dr_secret))


def build_email_provider(cfg):
    kind = _kind(cfg.email_provider)
    if kind == "fake":
        if is_protected_env(cfg.env):
            return None
        from edusync.shared.messaging.fakes import FakeEmailProvider
        return FakeEmailProvider(cfg.redis_url)
    if kind == "smtp":
        from edusync.shared.messaging.email_smtp import SmtpConfigurationError, SmtpEmailProvider
        try:
            return SmtpEmailProvider(host=cfg.smtp_host, port=cfg.smtp_port, username=cfg.smtp_username, password=cfg.smtp_password,
                                     from_email=cfg.smtp_from_email, from_name=cfg.smtp_from_name, security=cfg.smtp_security,
                                     timeout_seconds=cfg.smtp_timeout_seconds, allow_plaintext=not is_protected_env(cfg.env))
        except SmtpConfigurationError as exc:
            BUILD_ERRORS["email"] = "SMTP_CONFIGURATION"
            log.warning("email provider not configured: %s", exc)
    return None


def build_push_provider(cfg):
    kind = _kind(cfg.push_provider)
    if kind in {"fake", "mock"}:
        if is_protected_env(cfg.env):
            return None
        from edusync.shared.messaging.fakes import FakePushProvider
        return FakePushProvider(cfg.redis_url)
    if kind == "fcm":
        from edusync.shared.messaging.push_fcm import FcmConfigurationError, FcmPushProvider
        try:
            return FcmPushProvider(service_account_file=cfg.fcm_service_account_file, service_account_json=cfg.fcm_service_account_json)
        except (FcmConfigurationError, ValueError, OSError) as exc:
            BUILD_ERRORS["push"] = str(exc) if isinstance(exc, FcmConfigurationError) and str(exc).startswith("PUSH_") else type(exc).__name__
            log.warning("push provider not configured: %s", BUILD_ERRORS["push"])
    return None


def channel_status(cfg) -> dict[str, dict]:
    """Operational status of each channel for Atelier Pro / school settings: never a credential, never a token.
    Judged on NON-secret identifiers, because provider secrets live only with the communications worker (the API never
    holds them): a missing worker secret shows up as PROVIDER_NOT_CONFIGURED deliveries, visible in history / Atelier Pro."""
    def state(kind: str, configured: bool) -> str:
        if kind == "disabled":
            return "DISABLED"
        if kind in {"fake", "mock", "sandbox"}:
            return "SIMULATED" if not is_protected_env(cfg.env) else "REFUSED"
        return "CONFIGURED" if configured else "INCOMPLETE"
    sms, email, push = _kind(cfg.sms_provider), _kind(cfg.email_provider), _kind(cfg.push_provider)
    sms_ok, sms_sender, sms_receipts = _sms_status(cfg, sms)
    return {
        "sms": {"provider": sms, "state": state(sms, sms_ok), "sender_name_configured": sms_sender, "delivery_receipts": sms_receipts},
        "email": {"provider": email, "state": state(email, bool(cfg.smtp_host and cfg.smtp_from_email)), "from_email": cfg.smtp_from_email or None},
        "push": {"provider": push, "state": state(push, bool(cfg.fcm_web_config_json and cfg.fcm_vapid_public_key)),
                 "web_config": bool(cfg.fcm_web_config_json and cfg.fcm_vapid_public_key)},
    }
