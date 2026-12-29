"""The bell of the teachers and of the direction, for the reminders of the pedagogy module."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_phone_ring import ring
from edusync.adapters.postgres_school_alerts import school_alerts
from edusync.modules.alerts.domain.alerts import Alert, holders_of
from edusync.shared.infrastructure.realtime import note_inbox_changed


class PostgresPedagogyBell:
    def __init__(self, connection, school_id):
        self.connection, self.school_id = connection, school_id

    def tell(self, user_id, title, body, *, not_again_within_days):
        params = {"s": str(self.school_id), "u": str(user_id), "t": title[:180], "b": body[:2000]}
        if self.connection.execute(text("""SELECT 1 FROM notifications WHERE school_id=:s AND user_id=:u AND category='PEDAGOGIE' AND title=:t AND body=:b
                AND created_at > now() - make_interval(days => :d) LIMIT 1"""), {**params, "d": not_again_within_days}).first():
            return False
        self.connection.execute(text("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
            VALUES(:s,:u,'PEDAGOGIE','INFO',:t,:b,'/pedagogie')"""), params)
        ring(self.connection, self.school_id, user_id, title, "/pedagogie")
        note_inbox_changed(str(user_id), self.school_id)
        return True

    def tell_direction(self, section_code, title, body, *, right, key):
        return school_alerts(self.connection).tell(self.school_id, Alert(holders_of(right, "SECTION", section_code), title, body, f"procl:{self.school_id}:{key}", "/pedagogie"))
