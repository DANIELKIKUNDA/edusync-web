"""SQL of calendar.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresCalendarDesk:
    def __init__(self, connection):
        self.connection = connection

    def active_year_row(self, params):
        return self.connection.execute(text("""SELECT id,label,start_date,end_date FROM academic_years WHERE school_id=:s AND status='ACTIVE'"""), params).mappings().first()

    def linked_structures(self, params):
        return self.connection.execute(text("""SELECT DISTINCT rc.structure FROM pedagogy_class_links l JOIN ref_classes rc ON rc.code=l.ref_class_code
        WHERE l.school_id=:s"""), params)

    def calendar_row(self, params):
        return self.connection.execute(text("""SELECT id,status,validated_at,version,updated_at FROM pedagogy_calendars
        WHERE school_id=:s AND academic_year_id=:y AND structure=:t"""), params).mappings().first()

    def stored_periods(self, params):
        return self.connection.execute(text("""SELECT code,starts_on,ends_on,entry_closed_at FROM pedagogy_calendar_periods WHERE calendar_id=:c ORDER BY sort_order"""), params).mappings().all()

    def locked_calendar(self, params):
        return self.connection.execute(text("""SELECT id,status FROM pedagogy_calendars WHERE school_id=:s AND academic_year_id=:y AND structure=:t FOR UPDATE"""), params).mappings().first()

    def create_calendar(self, params):
        return self.connection.execute(text("""INSERT INTO pedagogy_calendars(school_id,academic_year_id,structure,updated_by)
                VALUES(:s,:y,:t,:u) RETURNING id"""), params).scalar()

    def period_dates_text(self, params):
        return self.connection.execute(text("SELECT code,starts_on::text,ends_on::text FROM pedagogy_calendar_periods WHERE calendar_id=:c ORDER BY sort_order"), params).mappings()

    def touch_calendar(self, params):
        return self.connection.execute(text("UPDATE pedagogy_calendars SET updated_by=:u, updated_at=now(), version=version+1 WHERE id=:c"), params)

    def save_period(self, params):
        return self.connection.execute(text("""INSERT INTO pedagogy_calendar_periods(calendar_id,school_id,code,sort_order,starts_on,ends_on)
                VALUES(:c,:s,:code,:o,:a,:b) ON CONFLICT (calendar_id,code) DO UPDATE SET starts_on=EXCLUDED.starts_on, ends_on=EXCLUDED.ends_on"""), params)

    def validate_calendar(self, params):
        return self.connection.execute(text("""UPDATE pedagogy_calendars SET status='VALIDATED', validated_by=:u, validated_at=now(), version=version+1 WHERE id=:c"""), params)

    def set_entry_closed(self, params):
        return self.connection.execute(text("""UPDATE pedagogy_calendar_periods
                SET entry_closed_at=CASE WHEN :close THEN now() END, entry_closed_by=CASE WHEN :close THEN CAST(:u AS uuid) END
                WHERE calendar_id=:c AND code=:code"""), params).rowcount


class PostgresCalendarReader:
    """The saved calendar of a school, as everything that follows the periods reads it."""
    def __init__(self, connection, school_id):
        self.connection, self.school_id = connection, school_id

    def periods(self, year_id, structure):
        row = self.connection.execute(text("""SELECT id,status FROM pedagogy_calendars WHERE school_id=:s AND academic_year_id=:y AND structure=:t"""),
                                      {"s": str(self.school_id), "y": str(year_id), "t": structure}).mappings().first()
        if row is None:
            return None
        return row["status"] == "VALIDATED", self.connection.execute(text("""SELECT code,sort_order,starts_on,ends_on,entry_closed_at FROM pedagogy_calendar_periods
            WHERE calendar_id=:c ORDER BY sort_order"""), {"c": str(row["id"])}).mappings().all()
