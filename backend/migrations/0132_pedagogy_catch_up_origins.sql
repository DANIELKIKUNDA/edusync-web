-- EduSync V2, lot 4f — late pupils and missing marks (owner, 2026-11-26): a period closed for the class stays closed, but an
-- EMPTY cell of a pupil can still be given (« rattrapage »), automatically, without any work for the direction; the marks
-- of a pupil who changes class follow him. Both are traced in the history of the mark with their own origin.
ALTER TABLE pedagogy_grade_history DROP CONSTRAINT IF EXISTS pedagogy_grade_history_source_check;
ALTER TABLE pedagogy_grade_history ADD CONSTRAINT pedagogy_grade_history_source_check
  CHECK (source IN ('WEB','OFFLINE','PASTE','CONVERSION','RATTRAPAGE','CHGT_CLASSE'));
