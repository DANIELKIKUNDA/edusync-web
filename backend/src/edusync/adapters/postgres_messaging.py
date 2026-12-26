"""Sending a message: the audience, the SMS wallet and the outbox on PostgreSQL."""
from __future__ import annotations

import json
from uuid import uuid4

from sqlalchemy import text

from edusync.modules.communications.application.messaging import AudienceQueries, PreviewQueries, RequestMessageHandler
from edusync.modules.communications.domain.outbound import Credit, Message, SenderReach, e164

_SECTIONS = {"SECTION": "SELECT upper(code) AS section_code FROM school_sections WHERE school_id=:sid AND id=:ref",
                  "CLASS": """SELECT upper(sec.code) AS section_code FROM school_classes c JOIN school_sections sec ON sec.id=c.section_id AND sec.school_id=c.school_id
                              WHERE c.school_id=:sid AND c.id=:ref""",
                  "INDIVIDUAL": """SELECT upper(sec.code) AS section_code FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id AND y.status='ACTIVE'
                                   JOIN school_classes c ON c.id=e.class_id AND c.school_id=e.school_id JOIN school_sections sec ON sec.id=c.section_id AND sec.school_id=c.school_id
                                   WHERE e.school_id=:sid AND e.student_id=:ref AND e.status='VALIDATED'"""}
_WHERE = {"INDIVIDUAL": "AND s.id=:ref", "CLASS": "AND e.class_id=:ref", "SECTION": "AND c.section_id=:ref", "SCHOOL": ""}
_WALLET = text("""SELECT * FROM school_sms_wallet_apply(
    CAST(:school AS uuid), CAST(:movement AS text), CAST(:quantity AS integer), CAST(:key AS text), CAST(:actor AS uuid),
    CAST(:source_type AS text), CAST(:source_id AS uuid), CAST(:reference AS text), CAST(:reason AS text),
    CAST(:provider_message_id AS text), CAST(:direction AS text), CAST(:provider_cost AS numeric), CAST(:provider_cost_currency AS text),
    CAST(:commercial_price AS numeric), CAST(:commercial_currency AS text))""")


def _id(value):
    return str(value) if value else None


class PostgresAudienceReader:
    def __init__(self, connection):
        self.connection = connection

    def _rows(self, sql, school_id, ref):
        return self.connection.execute(text(sql), {"sid": str(school_id), **({"ref": str(ref)} if ref else {})}).mappings().all()

    def sections_of(self, school_id, kind, ref):
        return [r["section_code"] for r in self._rows(_SECTIONS[kind], school_id, ref)]

    def guardians(self, school_id, kind, ref):
        return self._rows(f"""
        SELECT g.id, g.full_name, coalesce(g.normalized_phone, g.phone) AS phone, g.email,
               min(sec.code) AS section_code, array_agg(DISTINCT sec.code) AS section_codes
        FROM students s
        JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id AND e.status='VALIDATED'
        JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id AND y.status='ACTIVE'
        JOIN school_classes c ON c.id=e.class_id AND c.school_id=e.school_id
        JOIN school_sections sec ON sec.id=c.section_id AND sec.school_id=c.school_id
        JOIN family_guardians fg ON fg.family_id=s.family_id AND fg.school_id=s.school_id AND fg.is_primary AND fg.active
        JOIN guardians g ON g.id=fg.guardian_id AND g.school_id=fg.school_id
        WHERE s.school_id=:sid AND s.status='ACTIVE' {_WHERE[kind]}
        GROUP BY g.id, g.full_name, g.normalized_phone, g.phone, g.email
        ORDER BY g.id""", school_id, ref)


class PostgresSmsWallet:
    """Every movement goes through the database function school_sms_wallet_apply."""
    def __init__(self, connection):
        self.connection = connection

    def credit(self, school_id):
        row = self.connection.execute(text("SELECT balance, reserved FROM school_sms_wallets WHERE school_id=:s"), {"s": str(school_id)}).mappings().first()
        return Credit(row["balance"], row["reserved"]) if row else Credit()

    def apply(self, *, school_id, movement, quantity, key, actor=None, source_type=None, source_id=None, reference=None, reason=None, provider_message_id=None,
              direction=None, provider_cost=None, provider_cost_currency=None, commercial_price=None, commercial_currency=None):
        return dict(self.connection.execute(_WALLET, {
            "school": str(school_id), "movement": movement, "quantity": int(quantity), "key": key, "actor": _id(actor), "source_type": source_type, "source_id": _id(source_id),
            "reference": reference, "reason": reason, "provider_message_id": provider_message_id, "direction": direction, "provider_cost": provider_cost,
            "provider_cost_currency": provider_cost_currency, "commercial_price": commercial_price, "commercial_currency": commercial_currency}).mappings().one())


class PostgresMessageBox:
    def __init__(self, connection, seal=None):
        self.connection, self.seal = connection, seal

    def already_asked(self, school_id, key):
        row = self.connection.execute(text("""SELECT id, sms_segments_reserved, recipient_count FROM communication_messages
        WHERE idempotency_key=:k AND school_id IS NOT DISTINCT FROM :s"""), {"k": key, "s": _id(school_id)}).mappings().first()
        return dict(row) if row else None

    def record(self, school_id, message, sms_units):
        message_id = uuid4()
        self.connection.execute(text("""INSERT INTO communication_messages(id, school_id, kind, audience_type, audience_ref, subject, body, created_by,
            idempotency_key, channels, template_code, link_path, recipient_count, sms_segments_reserved)
        VALUES (:id, :s, :kind, :aud, :ref, :sub, :body, :by, :key, :ch, :tpl, :link, :n, :units)"""),
            {"id": str(message_id), "s": _id(school_id), "kind": message.kind, "aud": message.audience_type, "ref": _id(message.audience_ref), "sub": message.subject,
             "body": message.body, "by": _id(message.created_by), "key": message.idempotency_key, "ch": list(message.channels), "tpl": message.template_code,
             "link": message.link_path, "n": len(message.recipients), "units": sms_units})
        return message_id

    def attach(self, school_id, message_id, attachment):
        self.connection.execute(text("""INSERT INTO communication_attachments(school_id, message_id, file_name, content_type, byte_size, data)
            VALUES (:s, :m, :n, :t, :b, :d)"""), {"s": str(school_id), "m": str(message_id), "n": attachment.name[:200], "t": attachment.content_type,
                                                          "b": len(attachment.data), "d": attachment.data})

    def address_to(self, school_id, message_id, recipient, secret):
        if secret and self.seal is None:
            raise ValueError("Un secret à usage unique doit être chiffré (sealer obligatoire)")
        row_id, r = str(uuid4()), recipient
        self.connection.execute(text("""INSERT INTO communication_recipients(id, school_id, message_id, recipient_kind, recipient_ref, user_id,
                phone_e164, email, display_name, secret_ciphertext, target_school_id)
            VALUES (:id, :s, :m, :k, :ref, :u, :p, :e, :n, :sec, :ts) ON CONFLICT (message_id, recipient_kind, recipient_ref) DO NOTHING"""),
            {"id": row_id, "s": _id(school_id), "m": str(message_id), "k": r.kind, "ref": str(r.ref), "u": _id(r.user_id), "p": e164(r.phone), "e": r.address,
             "n": r.display_name, "sec": self.seal(row_id, secret) if secret else None, "ts": _id(r.target_school_id)})

    def announce(self, school_id, message_id, channels):
        self.connection.execute(text("""INSERT INTO outbox_events(school_id, event_type, aggregate_type, aggregate_id, payload, deduplication_key)
        VALUES (:s, 'COMMUNICATION_REQUESTED', 'communication_message', :m, CAST(:p AS jsonb), :d)"""), {"s": _id(school_id), "m": str(message_id), "d": f"communication:{message_id}",
                                                    "p": json.dumps({"message_id": str(message_id), "channels": list(channels)})})


def messages(connection, *, seal=None) -> RequestMessageHandler:
    """seal(recipient row, secret) → encrypted: only needed when the message carries single-use links."""
    return RequestMessageHandler(PostgresMessageBox(connection, seal), PostgresSmsWallet(connection))


def request_message(connection, *, school_id, **fields) -> dict:
    return messages(connection).request(school_id, Message(**fields))


def resolve_audience(connection, actor, school_id, kind, ref, capability):
    """The recipients this actor may reach with this right."""
    reach = SenderReach() if capability is None or getattr(actor, "is_platform_admin", False) else SenderReach.of(actor.scopes_for(capability))
    return AudienceQueries(PostgresAudienceReader(connection)).resolve(school_id, kind, ref, reach)


def preview_message(connection, school_id, recipients, channels, body) -> dict:
    return PreviewQueries(PostgresSmsWallet(connection)).preview(school_id, recipients, channels, body)
