"""Reads behind « Qui voit quoi dans mon école »: the school's choice, the roles held, the classes a person follows."""
from __future__ import annotations

from sqlalchemy import text

SQL_MONEY_FROM_OTHER_ROLES = """
    SELECT DISTINCT rc.code, s.scope_type, s.scope_value
      FROM rbac_assignments a
      JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
      CROSS JOIN LATERAL (
        SELECT x.capability_code AS code FROM rbac_role_capabilities x
         WHERE x.role_id=a.role_id
           AND NOT EXISTS (SELECT 1 FROM rbac_school_role_policies p WHERE p.active AND p.effect='REVOKE' AND p.school_id=a.school_id
                             AND p.role_id=a.role_id AND p.capability_code=x.capability_code)
        UNION SELECT p.capability_code FROM rbac_school_role_policies p
         WHERE p.active AND p.effect='GRANT' AND p.school_id=a.school_id AND p.role_id=a.role_id) rc
      JOIN rbac_assignment_scopes s ON s.assignment_id=a.id
     WHERE a.user_id=:u AND a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
       AND r.code <> ALL(:restricted)
    UNION
    SELECT eg.capability_code, eg.scope_type, eg.scope_value FROM rbac_exception_grants eg
     WHERE eg.user_id=:u AND eg.school_id=:s AND eg.active AND eg.valid_from<=now() AND eg.valid_until>now()"""


class PostgresVisibilityReadModel:
    def __init__(self, connection):
        self.connection = connection

    def chosen_levels(self, school_id) -> dict[str, int]:
        """Only the publics the school has set (no row = not chosen)."""
        return {r[0]: int(r[1]) for r in self.connection.execute(
            text("SELECT audience,level FROM school_visibility_policies WHERE school_id=:s"), {"s": str(school_id)})}

    def holds_one_of(self, school_id, user_id, roles: list[str]) -> bool:
        return self.connection.execute(text("""SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id WHERE a.user_id=:u AND a.school_id=:s
            AND a.active AND r.code = ANY(:restricted) LIMIT 1"""), {"u": str(user_id), "s": str(school_id), "restricted": roles}).first() is not None

    def money_from_other_roles(self, school_id, user_id, restricted: list[str]) -> list[tuple]:
        return [tuple(r) for r in self.connection.execute(text(SQL_MONEY_FROM_OTHER_ROLES),
                                                          {"u": str(user_id), "s": str(school_id), "restricted": restricted})]

    def aliases(self) -> dict[str, str]:
        return {r[0]: r[1] for r in self.connection.execute(text("SELECT code,alias_of FROM capability_catalog WHERE alias_of IS NOT NULL"))}

    def titular_classes(self, school_id, membership_id) -> list[str]:
        """Pedagogy module or personnel file."""
        return [str(r[0]) for r in self.connection.execute(text("""SELECT class_id FROM pedagogy_class_titulars WHERE school_id=:s AND membership_id=:m
            UNION SELECT a.titular_class_id FROM staff_assignments a JOIN staff_access_links l ON l.staff_id=a.staff_id AND l.active
             WHERE a.school_id=:s AND l.membership_id=:m AND a.is_titular AND (a.end_date IS NULL OR a.end_date>=CURRENT_DATE)"""),
            {"s": str(school_id), "m": str(membership_id)}) if r[0]]

    def taught_classes(self, school_id, membership_id) -> list[str]:
        return [str(r[0]) for r in self.connection.execute(
            text("SELECT DISTINCT class_id FROM pedagogy_teaching_assignments WHERE school_id=:s AND membership_id=:m"),
            {"s": str(school_id), "m": str(membership_id)})]

    def classes_by_role(self, school_id, user_id, roles: list[str]) -> list[tuple[str, list[str]]]:
        """(role, the classes of its scope: the school, a section or one class), in one query."""
        rows = self.connection.execute(text("""SELECT r.code, array_agg(DISTINCT c.id::text)
              FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id JOIN rbac_assignment_scopes s ON s.assignment_id=a.id
              JOIN school_classes c ON c.school_id=a.school_id
              LEFT JOIN school_sections sec ON sec.id=c.section_id
             WHERE a.user_id=:u AND a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
               AND r.code = ANY(:codes)
               AND CASE s.scope_type WHEN 'SCHOOL' THEN true WHEN 'SECTION' THEN upper(sec.code)=upper(s.scope_value)
                                     ELSE upper(c.code)=upper(s.scope_value) END
             GROUP BY r.code"""), {"u": str(user_id), "s": str(school_id), "codes": roles})
        return [(r[0], list(r[1])) for r in rows]
