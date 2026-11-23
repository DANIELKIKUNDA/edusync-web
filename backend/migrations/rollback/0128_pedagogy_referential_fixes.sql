-- Rollback of 0128 (manual, owner decision only). Drops the correction trace only: the corrected school programmes
-- stay corrected (the removed lines were fake courses of the bulletin or courses absent from the official page, with no
-- grade). To restore an old programme, adopt it again from the referential.
DROP TABLE IF EXISTS pedagogy_referential_fixes;
DELETE FROM ref_courses c WHERE c.code IN ('TRAVAUX_PRATIQUES','TRAVAUX_MENAGERS','TRAVAUX_MUSICALE_ECRITURE','APPLICATION_ELECTRIQUE')
  AND NOT EXISTS (SELECT 1 FROM ref_programme_lines l WHERE l.course_code=c.code)
  AND NOT EXISTS (SELECT 1 FROM pedagogy_programme_lines l WHERE l.course_code=c.code);
DELETE FROM schema_migrations WHERE version='0128_pedagogy_referential_fixes';
