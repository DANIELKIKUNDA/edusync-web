"""Durable communications worker. PostgreSQL remains source of truth; Redis is only a wake-up hint.
Provider failure never rolls back a business transaction: the business commit already happened, this worker only
reads what the use case recorded (message + recipients + COMMUNICATION_REQUESTED outbox event).

Pipeline (EXTERNAL_MESSAGING_ARCHITECTURE.md):
  1. dispatch: outbox event COMMUNICATION_REQUESTED -> NotificationPolicy -> one delivery per (message, channel,
     destination). Idempotent (unique key + dispatched_at), SMS credits not used by the policy are released.
  2. deliver: claim a due delivery (QUEUED / FAILED_RETRYABLE, expired lease) with SKIP LOCKED, call the provider
     port OUTSIDE any lock, then record the outcome. SENT needs a provider proof; DELIVERED only comes from receipts.
  3. wallet: SMS credits reserved at confirmation are CONSUMED when the provider accepts, RELEASED on a permanent
     failure or a cancellation. Every movement has an idempotency key derived from the delivery id.
Retries: exponential backoff with jitter, bounded (MAX_ATTEMPTS), then FAILED_PERMANENT (dead letter, visible).
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from uuid import uuid4

import redis
from sqlalchemy import create_engine

from edusync.adapters.organisation_ringer import ring_organisations
from edusync.adapters.postgres_delivery_queue import PostgresDeliveryQueue
from edusync.adapters.postgres_messaging import PostgresSmsWallet
from edusync.bootstrap.settings import Settings, worker_url
from edusync.modules.communications.domain.email_templates import render as render_email
from edusync.modules.communications.domain.outbound import sms_units
from edusync.modules.communications.domain.policy import RING_NOW, decide
from edusync.modules.communications.parents import tell_parents
from edusync.shared.infrastructure.heartbeat import beat
from edusync.shared.messaging import health as provider_health
from edusync.shared.messaging import ports
from edusync.shared.messaging.factory import build_email_provider, build_push_provider, build_sms_provider
from edusync.shared.messaging.sealing import DELIVERY_SECRET, PUSH_TOKEN, cipher

QUEUE = 'edusync:communications'
MAX_ATTEMPTS = 6
LEASE_SECONDS = 90
DISPATCH_BATCH = 20
log = logging.getLogger('edusync.communications_worker')


def backoff_seconds(attempt: int, retry_after: int | None = None) -> int:
    """30 s, 60 s, 120 s ... capped at 1 h, +/-20 % jitter so a provider outage does not create retry storms."""
    base = min(3600, 30 * (2 ** max(0, attempt - 1)))
    if retry_after:
        base = max(base, min(3600, int(retry_after)))
    return max(1, int(base * random.uniform(0.8, 1.2)))


# ================================================================================================ 1. dispatch
def dispatch_pending(cfg, engine, limit: int = DISPATCH_BATCH) -> int:
    done = 0
    for _ in range(limit):
        with engine.begin() as c:
            ev = PostgresDeliveryQueue(c).next_message_to_dispatch()
            if not ev:
                return done
            settings = None
            if ev['school_id']:
                settings = PostgresDeliveryQueue(c).school_settings({'s': str(ev['school_id'])})
                settings = dict(settings) if settings else None
            recipients = PostgresDeliveryQueue(c).recipients({'m': str(ev['id'])})
            units_each = 0
            sms_recipients = 0
            seen: set[str] = set()
            for r in recipients:
                devices = []
                if 'PUSH' in ev['channels'] and r['user_id']:
                    devices = [str(x[0]) for x in PostgresDeliveryQueue(c).push_devices({'u': str(r['user_id']), 's': str(ev['school_id'] or r['target_school_id']) if (ev['school_id'] or r['target_school_id']) else None})]
                decisions = decide(channels=list(ev['channels']), kind=ev['kind'], settings=settings, phone=r['phone_e164'],
                                   email=r['email'], sms_reserved=ev['sms_segments_reserved'] > 0, push_devices=devices, seen_phones=seen)
                for d in decisions:
                    if d.channel == 'SMS' and d.send:
                        sms_recipients += 1
                    PostgresDeliveryQueue(c).add_delivery({'s': str(ev['school_id']) if ev['school_id'] else None, 'm': str(ev['id']), 'r': str(r['id']), 'ch': d.channel,
                         'ref': str(r['recipient_ref']), 'dest': d.destination or f"skip:{r['id']}", 'st': 'QUEUED' if d.send else 'CANCELLED',
                         'seg': None, 'ws': None, 'err': d.reason, 'cancel': None if d.send else 'now'})
            if sms_recipients:
                units_each = sms_units(ev['body'])
                PostgresDeliveryQueue(c).reserve_sms({'u': units_each, 'm': str(ev['id'])})
            # Credits reserved but not used by the policy (setting switched off, duplicate, invalid number) go back.
            unused = ev['sms_segments_reserved'] - units_each * sms_recipients
            if unused > 0 and ev['school_id']:
                PostgresSmsWallet(c).apply(school_id=ev['school_id'], movement='RELEASE', quantity=unused, key=f"release-dispatch:{ev['id']}",
                             source_type='communication_message', source_id=ev['id'], reason="Crédits non utilisés par la politique d'envoi")
            PostgresDeliveryQueue(c).mark_dispatched({'m': str(ev['id'])})
            done += 1
    return done


# ================================================================================================ 2. deliver
def _claim(engine, delivery_id=None):
    token = str(uuid4())
    with engine.begin() as c:
        params = {'token': token, 'lease': LEASE_SECONDS}
        extra = ''
        if delivery_id:
            extra = ' AND d.id=:did'
            params['did'] = delivery_id
        row = PostgresDeliveryQueue(c).next_due_delivery(params, extra=extra)
        if not row:
            return None
        PostgresDeliveryQueue(c).lease({'token': token, 'lease': LEASE_SECONDS, 'id': row['id']})
        school = None
        school_ref = row['school_id'] or row.get('target_school_id')
        if school_ref:
            school = PostgresDeliveryQueue(c).school_name({'s': str(school_ref)})
        out = dict(row)
        out['school_name'] = school
        return out, token


def _channel_enabled(row) -> bool:
    if row['kind'] in ('ACCOUNT', 'PLATFORM'):
        return row['channel'] in ('EMAIL', 'PUSH')
    if not row.get('enabled'):
        return False
    return {'SMS': bool(row.get('sms_enabled')), 'EMAIL': bool(row.get('email_enabled')), 'PUSH': row.get('push_enabled') is not False}.get(row['channel'], False)


async def _send(cfg, engine, row) -> ports.SendResult | None:
    """Calls the provider port. External I/O happens outside the PostgreSQL transaction / row lock."""
    ch = row['channel']
    if ch == 'SMS':
        p = build_sms_provider(cfg)
        row['_provider'] = getattr(p, 'code', None)
        return await p.send_sms(to_e164=row['destination'], body=row['body']) if p else None
    if ch == 'EMAIL':
        p = build_email_provider(cfg)
        row['_provider'] = getattr(p, 'code', None)
        if not p:
            return None
        link = None
        if row.get('secret_ciphertext'):
            link = cipher(cfg, DELIVERY_SECRET).decrypt(row['secret_ciphertext'], owner=str(row['recipient_id']))
        ttl = (f"{cfg.invitation_ttl_hours} heures" if row['template_code'] == 'ACCOUNT_INVITATION'
               else f"{cfg.password_reset_ttl_minutes} minutes" if row['template_code'] == 'ACCOUNT_PASSWORD_RESET' else None)
        content = render_email(row['template_code'], recipient_name=row.get('display_name'), school_name=row.get('school_name'),
                               subject=row.get('subject'), body=row['body'], link=link, ttl_label=ttl)
        with engine.begin() as c:
            files = [(r[0], r[1], bytes(r[2])) for r in PostgresDeliveryQueue(c).attachments({'m': str(row['message_id'])})]
        if files:
            from dataclasses import replace as _replace
            content = _replace(content, attachments=files)
        return await p.send_email(to=row['destination'], content=content)
    if ch == 'PUSH':
        p = build_push_provider(cfg)
        row['_provider'] = getattr(p, 'code', None)
        if not p:
            return None
        with engine.begin() as c:
            sub = PostgresDeliveryQueue(c).push_token({'id': row['destination']})
        if not sub or not sub['token_ciphertext']:
            return ports.SendResult(ports.INVALID_TOKEN, error_code='PUSH_DEVICE_REVOKED')
        token = cipher(cfg, PUSH_TOKEN).decrypt(sub['token_ciphertext'], owner=str(sub['id']))
        # N1 rule: a push carries a title and an internal link, never the message body or personal data (lock screens).
        title = (row.get('subject') or row.get('school_name') or 'EduSync')[:120]
        text_ = 'Cet appareil recevra les notifications de votre école.' if row['kind'] == 'PUSH_TEST' else 'Ouvrez EduSync pour lire le message.'
        return await p.send_push(token=token, title=title, body=text_, link=row.get('link_path') or '/',
                                 data={'message_id': str(row['message_id']), **({'urgent': '1'} if row['template_code'] in RING_NOW else {})})
    return ports.SendResult(ports.PERMANENT, error_code='CHANNEL_UNSUPPORTED')


def _wallet(c, row, movement: str, quantity: int | None) -> None:
    if row['channel'] != 'SMS' or row.get('wallet_state') != 'RESERVED' or not row['school_id'] or not quantity:
        return
    PostgresSmsWallet(c).apply(school_id=row['school_id'], movement=movement, quantity=quantity, key=f"{movement.lower()}:{row['id']}",
                 source_type='communication_delivery', source_id=row['id'], provider_message_id=row.get('provider_message_id'))
    PostgresDeliveryQueue(c).set_wallet_state({'w': 'CONSUMED' if movement == 'CONSUMPTION' else 'RELEASED', 'id': row['id']})


def _wipe_secret_if_final(c, row) -> None:
    if row.get('recipient_id') and row.get('secret_ciphertext'):
        PostgresDeliveryQueue(c).wipe_secret({'r': str(row['recipient_id'])})


def _finish(engine, row, token, result) -> str:
    attempts = int(row['attempts']) + 1
    with engine.begin() as c:
        if result is not None and result.outcome == ports.SENT:
            row = {**row, 'provider_message_id': result.provider_message_id}
            n = PostgresDeliveryQueue(c).mark_sent({'a': attempts, 'pm': result.provider_message_id, 'pc': row['channel'].lower(), 'id': row['id'], 't': token})
            if n:
                _wallet(c, row, 'CONSUMPTION', row.get('estimated_segments'))
                if row['channel'] == 'PUSH':
                    PostgresDeliveryQueue(c).push_used({'id': row['destination']})
                _wipe_secret_if_final(c, row)
            return 'SENT'
        code = 'PROVIDER_NOT_CONFIGURED' if result is None else ports.safe_error(result.error_code or result.outcome)
        detail = None if result is None or not result.error_detail else str(result.error_detail)[:240]
        retryable = result is None or result.outcome == ports.RETRYABLE
        if retryable and attempts < MAX_ATTEMPTS:
            delay = backoff_seconds(attempts, None if result is None else result.retry_after_seconds)
            PostgresDeliveryQueue(c).mark_retryable({'a': attempts, 'd': delay, 'e': code, 'x': detail, 'id': row['id'], 't': token})
            return 'FAILED_RETRYABLE'
        n = PostgresDeliveryQueue(c).mark_failed({'a': attempts, 'e': code, 'x': detail, 'id': row['id'], 't': token})
        if n:
            _wallet(c, row, 'RELEASE', row.get('estimated_segments'))
            if row['channel'] == 'PUSH' and result is not None and result.outcome == ports.INVALID_TOKEN:
                # A token declared invalid by the provider is deactivated; the user's other devices are untouched.
                PostgresDeliveryQueue(c).revoke_push_device({'e': code, 'id': row['destination']})
            _wipe_secret_if_final(c, row)
        return 'FAILED_PERMANENT'


def _cancel(engine, row, token, reason: str) -> str:
    with engine.begin() as c:
        n = PostgresDeliveryQueue(c).cancel({'e': reason, 'id': row['id'], 't': token})
        if n:
            _wallet(c, row, 'RELEASE', row.get('estimated_segments'))
            _wipe_secret_if_final(c, row)
    return 'CANCELLED'


class SmsThrottle:
    """Orange documents 5 SMS per second: at most cfg.orange_sms_max_tps sends per second from one worker process."""
    def __init__(self, tps: float):
        self.interval = 1.0 / max(0.1, tps)
        self.last = 0.0

    def wait(self) -> None:
        delay = self.last + self.interval - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last = time.monotonic()


def run_once(cfg, r, engine, throttle: SmsThrottle | None = None) -> bool:
    # Redis is a hint, never the durable scheduler. If the hint is lost, DB due-row polling recovers it.
    delivery_id = None
    try:
        job = r.brpop('edusync:communications', timeout=1) if r is not None else None
        if job:
            try:
                delivery_id = json.loads(job[1]).get('delivery_id')
            except Exception:
                delivery_id = None
    except redis.RedisError:pass
    claimed = _claim(engine, delivery_id) or (_claim(engine) if delivery_id else None)
    if not claimed:
        return False
    row, token = claimed
    if not _channel_enabled(row):
        _cancel(engine, row, token, 'CHANNEL_DISABLED')
        return True
    if row['channel'] == 'SMS' and throttle is not None:
        throttle.wait()
    try:
        result = asyncio.run(_send(cfg, engine, row))
    except Exception as exc:  # noqa: BLE001 — an adapter bug is a retryable failure, never a lost message
        log.warning('provider call failed channel=%s error=%s', row['channel'], type(exc).__name__)
        result = ports.SendResult(ports.RETRYABLE, error_code='ADAPTER_ERROR')
    state = _finish(engine, row, token, result)
    log_attempt(row, result, state)
    return True


def log_attempt(row, result, state: str) -> None:
    """One structured line per provider attempt (stdout, read with `docker compose logs`). Identifiers and sanitized
    provider codes only: never a push token, an address, a key or a message body. `device_id` is the internal push
    subscription id, not the FCM token."""
    detail = (result.error_detail or '') if result is not None else ''
    http = re.match(r'HTTP (\d{3})', detail)
    fields = {'event': 'delivery_attempt', 'job_id': str(row['id']), 'message_id': str(row['message_id']), 'channel': row['channel'],
              'provider': row.get('_provider') or 'none', 'attempt': int(row['attempts']) + 1, 'result': state,
              'provider_http_status': int(http.group(1)) if http else None,
              'provider_error_code': None if result is None else (result.error_code if result.outcome != ports.SENT else None),
              'provider_error_detail': detail[:160] or None, 'provider_accepted': result is not None and result.outcome == ports.SENT,
              'correlation_id': str(row['correlation_id']) if row.get('correlation_id') else None}
    if row['channel'] == 'PUSH':
        fields['device_id'] = str(row['destination'])
    if result is None:
        fields['provider_error_code'] = 'PROVIDER_NOT_CONFIGURED'
    (log.info if state == 'SENT' else log.warning)(json.dumps(fields, ensure_ascii=False))


# ================================================================================================ receipts
def apply_receipt(engine, provider_code: str, receipt) -> int:
    """SENT -> DELIVERED / FAILED only from a provider receipt; a later DELIVERED receipt can upgrade a receipt failure
    (Orange: DeliveryImpossible may be followed by delivery). Idempotent: replaying the same receipt changes nothing."""
    with engine.begin() as c:
        if receipt.status == 'DELIVERED':
            return PostgresDeliveryQueue(c).receipt_delivered({'p': provider_code, 'm': receipt.provider_message_id})
        if receipt.status == 'FAILED':
            return PostgresDeliveryQueue(c).receipt_failed({'p': provider_code, 'm': receipt.provider_message_id, 'e': receipt.error_code or 'UNDELIVERABLE'})
    return 0


def process_receipts(engine, limit: int = 200) -> int:
    """Applies the receipts stored by the provider webhook (provider_receipts), oldest first, exactly once."""
    from edusync.shared.messaging.ports import DeliveryReceipt
    with engine.begin() as c:
        rows = PostgresDeliveryQueue(c).receipts_to_apply({'n': limit})
        ids = [str(r['id']) for r in rows]
    changed = 0
    for r in rows:
        if r['status'] in ('DELIVERED', 'FAILED'):
            changed += apply_receipt(engine, r['provider_code'], DeliveryReceipt(r['provider_message_id'], r['status'], r['provider_status'],
                                                                                 'UNDELIVERABLE' if r['status'] == 'FAILED' else None))
    if ids:
        with engine.begin() as c:
            PostgresDeliveryQueue(c).receipts_applied({'ids': ids})
    return changed


def run():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    cfg = Settings()
    r = redis.Redis.from_url(cfg.redis_url, decode_responses=True, socket_connect_timeout=3, socket_timeout=3)
    engine = create_engine(worker_url(cfg), pool_pre_ping=True, pool_recycle=1800)
    throttle = SmsThrottle(cfg.orange_sms_max_tps)
    last_receipts = 0.0
    last_health = -1e9
    last_parents = 0.0
    while True:
        try:
            beat(r, 'communications')
            if provider_health.due(r, last_health):
                # Real provider checks (no message sent), every 5 min or on request from the cockpit. A failing check
                # never blocks the deliveries: it is logged and retried at the next interval.
                last_health = time.monotonic()
                try:
                    provider_health.run_and_store(cfg, r)
                except Exception:  # noqa: BLE001
                    log.exception('provider health check failed')
            if time.monotonic() - last_receipts >= 10:
                process_receipts(engine)
                last_receipts = time.monotonic()
            if time.monotonic() - last_parents >= 3:
                last_parents = time.monotonic()
                try:
                    tell_parents(cfg, engine)
                except Exception:  # noqa: BLE001 — the other messages leave whatever happens here
                    log.exception('parents notices failed')
                try:
                    ring_organisations(cfg, engine)
                except Exception:  # noqa: BLE001
                    log.exception('organisation rings failed')
            dispatched = dispatch_pending(cfg, engine)
            if not run_once(cfg, r, engine, throttle) and not dispatched:
                time.sleep(.5)
        except Exception:
            log.exception('communications worker iteration failed')
            time.sleep(2)


if __name__ == '__main__':
    run()
