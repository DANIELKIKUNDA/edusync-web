"""Provider callbacks (SMS_ORANGE_INTEGRATION.md §Accusés de réception).

Orange delivers SMS delivery receipts to a callback URL declared through its web form; the only protection it
documents is its source IP address (no signature). EduSync therefore requires BOTH an unguessable path secret
(EDUSYNC_ORANGE_SMS_DR_SECRET, compared in constant time) and, when configured, the source IPs given by Orange
(EDUSYNC_ORANGE_SMS_DR_ALLOWED_IPS). The receipt is stored idempotently and applied by the communications worker:
replaying the same receipt changes nothing. Orange expects HTTP 200 to acknowledge.

ACTOR Hub signs its webhooks (SMS_ACTORHUB_INTEGRATION.md): X-ActorHub-Signature "t=<unix>,v1=<hex>", HMAC-SHA256 of
"<t>.<raw body>" with EDUSYNC_ACTORHUB_SMS_WEBHOOK_SECRET, checked on the raw body before any JSON parsing; a timestamp
older than 5 minutes is refused. It expects any 2xx and retries otherwise; the stored receipt is idempotent.

D7 Networks documents no signature on its delivery reports (SMS_D7_INTEGRATION.md): like Orange, the callback path
carries an unguessable secret (EDUSYNC_D7_SMS_DR_SECRET, compared in constant time). D7 documents the report as form
data with a JSON example: both are accepted. It expects HTTP 200.

Twilio signs its status callbacks (SMS_TWILIO_INTEGRATION.md): X-Twilio-Signature = Base64(HMAC-SHA1(Auth Token,
callback URL + sorted form parameters)). The URL is the one EduSync sent with the message (twilio_status_callback_url),
never the one seen behind the reverse proxy; the signature is checked before the receipt is read.
"""
from __future__ import annotations

import hmac
import json
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request

from edusync.adapters.postgres_communications_webhooks import PostgresCommunicationsWebhookDesk
from edusync.bootstrap.dependencies import get_services
from edusync.bootstrap.services import AppServices
from edusync.bootstrap.settings import is_protected_env
from edusync.shared.messaging import sms_actorhub, sms_d7, sms_twilio
from edusync.shared.messaging.factory import twilio_status_callback_url
from edusync.shared.messaging.sms_orange import parse_delivery_receipt

router = APIRouter(tags=['provider-webhooks'])


@router.post('/orange/sms-dr/{secret}')
async def orange_delivery_receipt(secret: str, request: Request, services: AppServices = Depends(get_services)):
    cfg = services.settings
    expected = cfg.orange_sms_dr_secret or ''
    if len(expected) < 24 or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise HTTPException(404, 'Not Found')
    allowed = {ip.strip() for ip in (cfg.orange_sms_dr_allowed_ips or '').split(',') if ip.strip()}
    client = request.client.host if request.client else ''
    if allowed and client not in allowed:
        raise HTTPException(403, 'Forbidden')
    try:
        payload = await request.json()
    except ValueError as exc:
        raise HTTPException(400, 'Invalid JSON') from exc
    receipt = parse_delivery_receipt(payload if isinstance(payload, dict) else {})
    if receipt is None:
        raise HTTPException(400, 'Invalid delivery receipt')
    with services.platform_db.platform_transaction() as c:
        PostgresCommunicationsWebhookDesk(c).insert_provider_receipts({'m': receipt.provider_message_id, 'ps': receipt.provider_status[:64], 'st': receipt.status})
    return {'status': 'accepted'}


@router.post('/actorhub/sms-dr')
async def actorhub_delivery_receipt(request: Request, services: AppServices = Depends(get_services)):
    cfg = services.settings
    secret = getattr(cfg, 'actorhub_sms_webhook_secret', '') or ''
    if len(secret) < 16:
        raise HTTPException(404, 'Not Found')
    raw = await request.body()
    if not sms_actorhub.verify_signature(request.headers.get('X-ActorHub-Signature'), raw, secret):
        raise HTTPException(401, 'Invalid signature')
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(400, 'Invalid JSON') from exc
    if not isinstance(payload, dict):
        raise HTTPException(400, 'Invalid delivery receipt')
    if payload.get('simulated') is True and is_protected_env(cfg.env):
        return {'status': 'ignored'}            # sandbox receipts never change a real delivery
    receipt = sms_actorhub.parse_delivery_receipt(payload)
    if receipt is None:
        raise HTTPException(400, 'Invalid delivery receipt')
    with services.platform_db.platform_transaction() as c:
        PostgresCommunicationsWebhookDesk(c).insert_provider_receipts({'m': receipt.provider_message_id, 'ps': receipt.provider_status[:64], 'st': receipt.status})
    return {'status': 'accepted'}


@router.post('/d7/sms-dr/{secret}')
async def d7_delivery_receipt(secret: str, request: Request, services: AppServices = Depends(get_services)):
    expected = getattr(services.settings, 'd7_sms_dr_secret', '') or ''
    if len(expected) < 24 or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise HTTPException(404, 'Not Found')
    raw = await request.body()
    payload: object
    try:
        payload = json.loads(raw)
    except ValueError:
        try:
            payload = {k: v[0] for k, v in parse_qs(raw.decode('utf-8', 'replace'), max_num_fields=20).items() if v}
        except ValueError as exc:
            raise HTTPException(400, 'Invalid delivery receipt') from exc
    receipt = sms_d7.parse_delivery_receipt(payload if isinstance(payload, dict) else {})
    if receipt is None:
        raise HTTPException(400, 'Invalid delivery receipt')
    with services.platform_db.platform_transaction() as c:
        PostgresCommunicationsWebhookDesk(c).insert_provider_receipts({'m': receipt.provider_message_id, 'ps': receipt.provider_status[:64], 'st': receipt.status})
    return {'status': 'accepted'}


@router.post('/twilio/sms-status')
async def twilio_status_callback(request: Request, services: AppServices = Depends(get_services)):
    cfg = services.settings
    token = getattr(cfg, 'twilio_sms_auth_token', '') or ''
    url = twilio_status_callback_url(cfg)
    if len(token) < 16 or not url:
        raise HTTPException(404, 'Not Found')
    raw = await request.body()
    try:
        params = {k: v[0] for k, v in parse_qs(raw.decode('utf-8', 'replace'), keep_blank_values=True, max_num_fields=60).items()}
    except ValueError as exc:
        raise HTTPException(400, 'Invalid callback') from exc
    if not sms_twilio.verify_signature(request.headers.get('X-Twilio-Signature'), url, params, token):
        raise HTTPException(401, 'Invalid signature')
    receipt = sms_twilio.parse_delivery_receipt(params)
    if receipt is None:
        raise HTTPException(400, 'Invalid delivery receipt')
    with services.platform_db.platform_transaction() as c:
        PostgresCommunicationsWebhookDesk(c).insert_provider_receipts({'m': receipt.provider_message_id, 'ps': receipt.provider_status[:64], 'st': receipt.status})
    return {'status': 'accepted'}
