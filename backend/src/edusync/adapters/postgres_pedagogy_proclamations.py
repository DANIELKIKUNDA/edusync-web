"""SQL of proclamations.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

SQL_SCHOOL = """SELECT s.id,s.name,s.address,s.city,b.logo_object_key FROM schools s LEFT JOIN school_branding b ON b.school_id=s.id
    WHERE s.id=:s"""
SQL_TITULAR = """SELECT m.user_id FROM pedagogy_class_titulars t JOIN school_memberships m ON m.id=t.membership_id WHERE t.class_id=:c"""
SQL_ACTIVE = """SELECT id,column_code,snapshot,classified,non_classified,proclaimed_by_name,proclaimed_at FROM pedagogy_proclamations
    WHERE school_id=:s AND class_id=:c AND status='PROCLAIMED'"""
SQL_SECTION = """SELECT s.code FROM school_classes c JOIN school_sections s ON s.id=c.section_id WHERE c.id=:c"""
SQL_INSERT = """INSERT INTO pedagogy_proclamations(school_id,academic_year_id,class_id,column_code,snapshot,classified,non_classified,
    proclaimed_by,proclaimed_by_name) VALUES(:s,:y,:c,:col,CAST(:snap AS jsonb),:n,:nc,:m,:who) RETURNING id,proclaimed_at"""
SQL_ONE = """SELECT p.*,c.section_id FROM pedagogy_proclamations p JOIN school_classes c ON c.id=p.class_id WHERE p.id=:i AND p.school_id=:s"""
SQL_CANCEL = """UPDATE pedagogy_proclamations SET status='CANCELLED',cancelled_by=:m,cancelled_at=now(),cancel_reason=:r
    WHERE id=:i AND school_id=:s AND status='PROCLAIMED'"""
SQL_SECTION_CLASSES = """SELECT c.id,c.label,s.label AS section_label,rc.structure FROM school_classes c
    JOIN school_sections s ON s.id=c.section_id
    JOIN pedagogy_class_links lk ON lk.class_id=c.id JOIN ref_classes rc ON rc.code=lk.ref_class_code
    WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled AND upper(s.code)=:sec
      AND EXISTS (SELECT 1 FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
                  AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED')
    ORDER BY rc.level_order, c.label"""
SQL_ROLES = """SELECT r.code,r.label FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id WHERE a.membership_id=:m AND a.active"""


class PostgresProclamationsDesk:
    def __init__(self, connection):
        self.connection = connection

    def school_identity(self, params):
        return self.connection.execute(text(SQL_SCHOOL), params).mappings().first()

    def titular_user(self, params):
        return self.connection.execute(text(SQL_TITULAR), params).scalar_one_or_none()

    def active_proclamations(self, params):
        return self.connection.execute(text(SQL_ACTIVE), params).mappings()

    def section_code(self, params):
        return self.connection.execute(text(SQL_SECTION), params).scalar_one_or_none()

    def record_proclamation(self, params):
        return self.connection.execute(text(SQL_INSERT), params).mappings().one()

    def proclamation(self, params):
        return self.connection.execute(text(SQL_ONE), params).mappings().first()

    def section_of(self, params):
        return self.connection.execute(text("SELECT code FROM school_sections WHERE id=:i"), params).scalar_one_or_none()

    def cancel_proclamation(self, params):
        return self.connection.execute(text(SQL_CANCEL), params).rowcount

    def section_classes(self, params):
        return self.connection.execute(text(SQL_SECTION_CLASSES), params).mappings().all()

    def member_roles(self, params):
        return self.connection.execute(text(SQL_ROLES), params).mappings()
