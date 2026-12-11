-- EduSync V2 — « Reprise en cours d'année » (owner, 2026-12-11). A school that starts EduSync after some periods recopies
-- its paper bulletins pupil by pupil: the titular of the class and the direction give every course, only for periods
-- already over and only in empty cells. Each mark recopied is traced with its own origin.
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check
  CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION','RATTRAPAGE','CHGT_CLASSE','E13','DELIBERATION','REPRISE'));
