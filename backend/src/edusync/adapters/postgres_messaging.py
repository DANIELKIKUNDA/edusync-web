"""SQL of messaging.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresMessagingDesk:
    def __init__(self, connection):
        self.connection = connection

    def audience_sections(self, params, *, audience_type):
        target = {"SECTION": "SELECT upper(code) AS section_code FROM school_sections WHERE school_id=:sid AND id=:ref",
                  "CLASS": """SELECT upper(sec.code) AS section_code FROM school_classes c JOIN school_sections sec ON sec.id=c.section_id AND sec.school_id=c.school_id
                              WHERE c.school_id=:sid AND c.id=:ref""",
                  "INDIVIDUAL": """SELECT upper(sec.code) AS section_code FROM enrollments e JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id AND y.status='ACTIVE'
                                   JOIN school_classes c ON c.id=e.class_id AND c.school_id=e.school_id JOIN school_sections sec ON sec.id=c.section_id AND sec.school_id=c.school_id
                                   WHERE e.school_id=:sid AND e.student_id=:ref AND e.status='VALIDATED'"""}[audience_type]
        return self.connection.execute(text(target), params).mappings().all()

    def select_students(self, params, *, where):
        return self.connection.execute(text(f"""
        SELECT g.id, g.full_name, coalesce(g.normalized_phone, g.phone) AS phone, g.email,
               min(sec.code) AS section_code, array_agg(DISTINCT sec.code) AS section_codes
        FROM students s
        JOIN enrollments e ON e.student_id=s.id AND e.school_id=s.school_id AND e.status='VALIDATED'
        JOIN academic_years y ON y.id=e.academic_year_id AND y.school_id=e.school_id AND y.status='ACTIVE'
        JOIN school_classes c ON c.id=e.class_id AND c.school_id=e.school_id
        JOIN school_sections sec ON sec.id=c.section_id AND sec.school_id=c.school_id
        JOIN family_guardians fg ON fg.family_id=s.family_id AND fg.school_id=s.school_id AND fg.is_primary AND fg.active
        JOIN guardians g ON g.id=fg.guardian_id AND g.school_id=fg.school_id
        WHERE s.school_id=:sid AND s.status='ACTIVE' {('AND ' + ' AND '.join(where)) if where else ''}
        GROUP BY g.id, g.full_name, g.normalized_phone, g.phone, g.email
        ORDER BY g.id"""), params).mappings().all()

    def select_school_sms_wallets(self, params):
        return self.connection.execute(text("SELECT balance, reserved FROM school_sms_wallets WHERE school_id=:s"), params).mappings().first()

    def select_communication_messages(self, params):
        return self.connection.execute(text("""SELECT id, sms_segments_reserved, recipient_count FROM communication_messages
        WHERE idempotency_key=:k AND school_id IS NOT DISTINCT FROM :s"""), params).mappings().first()

    def insert_communication_messages(self, params):
        return self.connection.execute(text("""INSERT INTO communication_messages(id, school_id, kind, audience_type, audience_ref, subject, body, created_by,
            idempotency_key, channels, template_code, link_path, recipient_count, sms_segments_reserved)
        VALUES (:id, :s, :kind, :aud, :ref, :sub, :body, :by, :key, :ch, :tpl, :link, :n, :units)"""), params)

    def insert_communication_attachments(self, params):
        return self.connection.execute(text("""INSERT INTO communication_attachments(school_id, message_id, file_name, content_type, byte_size, data)
            VALUES (:s, :m, :n, :t, :b, :d)"""), params)

    def insert_communication_recipients(self, params):
        return self.connection.execute(text("""INSERT INTO communication_recipients(id, school_id, message_id, recipient_kind, recipient_ref, user_id,
                phone_e164, email, display_name, secret_ciphertext, target_school_id)
            VALUES (:id, :s, :m, :k, :ref, :u, :p, :e, :n, :sec, :ts) ON CONFLICT (message_id, recipient_kind, recipient_ref) DO NOTHING"""), params)

    def insert_outbox_events(self, params):
        return self.connection.execute(text("""INSERT INTO outbox_events(school_id, event_type, aggregate_type, aggregate_id, payload, deduplication_key)
        VALUES (:s, 'COMMUNICATION_REQUESTED', 'communication_message', :m, CAST(:p AS jsonb), :d)"""), params)
