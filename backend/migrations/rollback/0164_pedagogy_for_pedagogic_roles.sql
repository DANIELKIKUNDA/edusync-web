-- Rollback of 0164 (manual, owner decision only): the standard rights as they were before 2026-12-30.
DELETE FROM rbac_role_capabilities rc USING rbac_roles r
 WHERE rc.role_id = r.id AND r.kind = 'SCHOOL_STANDARD' AND r.school_id IS NULL AND r.code = 'DIRECTION_SECTION'
   AND rc.capability_code IN ('pedagogy.class_links.manage', 'pedagogy.calendar.manage', 'pedagogy.attendance.configure');
WITH was(role_code, capability_code) AS (VALUES
  ('PROMOTEUR','pedagogy.referential.read'), ('PROMOTEUR','pedagogy.grades.read'), ('PROMOTEUR','pedagogy.attendance.read'),
  ('ADMIN_SYSTEME_ECOLE','pedagogy.referential.read'), ('ADMIN_SYSTEME_ECOLE','pedagogy.class_links.manage'),
  ('ADMIN_SYSTEME_ECOLE','pedagogy.calendar.manage'), ('ADMIN_SYSTEME_ECOLE','pedagogy.programmes.manage'),
  ('ADMIN_SYSTEME_ECOLE','pedagogy.teaching.manage'), ('ADMIN_SYSTEME_ECOLE','pedagogy.conduct.configure'),
  ('ADMIN_SYSTEME_ECOLE','pedagogy.grades.read'), ('ADMIN_SYSTEME_ECOLE','pedagogy.attendance.read'),
  ('ADMIN_SYSTEME_ECOLE','pedagogy.attendance.configure'))
INSERT INTO rbac_role_capabilities(role_id, capability_code)
SELECT r.id, w.capability_code FROM was w JOIN rbac_roles r ON r.code = w.role_code AND r.kind = 'SCHOOL_STANDARD' AND r.school_id IS NULL
ON CONFLICT DO NOTHING;
DELETE FROM schema_migrations WHERE version = '0164_pedagogy_for_pedagogic_roles';
