"""Rings the phones of an organisation, inside the communications worker. Every step in its own short transaction: a slow
provider never holds a row nor a connection."""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import text

from edusync.shared.application.phones import Call, ring_phones
from edusync.shared.messaging import ports
from edusync.shared.messaging.factory import build_push_provider
from edusync.shared.messaging.sealing import PUSH_TOKEN, cipher

AT_ONCE = 40
PAGE = "/?page=alertes"
log = logging.getLogger("edusync.communications_worker")


class PostgresRings:
    def __init__(self, engine):
        self.engine = engine

    def _run(self, sql: str, **params):
        with self.engine.begin() as conn:
            return conn.execute(text(sql), params)

    def take(self) -> Call | None:
        with self.engine.begin() as conn:
            row = conn.execute(text("""UPDATE organisation_rings r SET push_next_at=now()+interval '2 minutes' FROM organisations o
                WHERE o.id=r.organisation_id AND r.id=(SELECT id FROM organisation_rings WHERE push_state='WAITING' AND push_next_at<=now() ORDER BY push_next_at LIMIT 1 FOR UPDATE SKIP LOCKED)
                RETURNING r.id::text AS id,r.organisation_id,r.user_id,r.words,r.push_attempts,o.name""")).mappings().first()
            if row is None:
                return None
            phones = conn.execute(text("""SELECT d.id::text,d.token_ciphertext FROM organisation_devices d JOIN user_device_sessions s ON s.id=d.session_id
                JOIN users u ON u.id=s.user_id AND u.active AND u.version=s.user_version JOIN organisations o ON o.id=s.organisation_id AND o.status='ACTIVE'
                JOIN organisation_members m ON m.organisation_id=o.id AND m.user_id=u.id AND m.withdrawn_at IS NULL
                WHERE d.revoked_at IS NULL AND s.revoked_at IS NULL AND (s.expires_at IS NULL OR s.expires_at>now()) AND s.user_id=:u AND s.organisation_id=:o"""),
                                  {"u": row["user_id"], "o": row["organisation_id"]}).all()
        return Call(row["id"], f"{row['words']} — {row['name']}"[:120], row["push_attempts"], [(p[0], p[1]) for p in phones])

    def settle(self, notice_id, state, retry_in=None):
        self._run("UPDATE organisation_rings SET push_state=:t,push_attempts=push_attempts+1,push_next_at=now()+make_interval(secs=>:r) WHERE id=:i", t=state, r=retry_in or 0, i=notice_id)

    def device_used(self, device_id):
        self._run("UPDATE organisation_devices SET last_used_at=now() WHERE id=:i", i=device_id)

    def forget_device(self, device_id, reason):
        self._run("UPDATE organisation_devices SET revoked_at=now(),revoked_reason=:r WHERE id=:i AND revoked_at IS NULL", i=device_id, r=reason)


def ring_organisations(cfg, engine) -> int:
    provider = build_push_provider(cfg)
    if provider is None:          # not configured here: the page still shows everything
        return 0
    box, rings, rung = cipher(cfg, PUSH_TOKEN), PostgresRings(engine), 0

    def send(device_id: str, sealed: str, notice_id: str, title: str) -> str:
        try:
            token = box.decrypt(sealed, owner=device_id)
            return asyncio.run(provider.send_push(token=token, title=title, body="Ouvrez EduSync pour voir l’école concernée.", link=PAGE, data={"notice_id": notice_id})).outcome
        except Exception as e:  # noqa: BLE001 — never the token nor the provider's words in the log
            log.warning("organisation push failed error=%s", type(e).__name__)
            return ports.RETRYABLE
    while rung < AT_ONCE and (call := rings.take()):
        ring_phones(rings, call, send)
        rung += 1
    return rung
