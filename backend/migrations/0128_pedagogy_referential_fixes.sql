-- EduSync V2, lot 4b — the referential checked against the OFFICIAL MINEDUC 2024-2025 bulletins (owner, 2026-11-23:
-- « pour le contrôle n'est pas un cours » ; the official bulletin is the authority). Additive, applied once per programme.
-- The repository files (reference/MINEDUC-2024-2025-V2, CORRECTIONS.md) are corrected and reloaded at provisioning;
-- this migration corrects the programmes the schools had ALREADY adopted from them:
--   * a word of the bulletin taken for a course (« Pour le contrôle », « Obt. », « MAX ») or a course absent from the
--     official page is removed — only while no grade exists for it (a grade is never deleted);
--   * a course of the official page that was missing is added at its official place;
-- each correction is recorded once per programme (pedagogy_referential_fixes), so a school's later edits are never undone.

CREATE TABLE IF NOT EXISTS pedagogy_referential_fixes (
  fix_code varchar(40) NOT NULL,
  programme_id uuid NOT NULL REFERENCES pedagogy_programmes(id) ON DELETE CASCADE,
  school_id uuid NOT NULL REFERENCES schools(id) ON DELETE CASCADE,
  outcome varchar(16) NOT NULL CHECK (outcome IN ('APPLIED','KEPT_GRADES','ALREADY_OK')),
  details jsonb NOT NULL DEFAULT '{}'::jsonb,
  applied_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (fix_code, programme_id)
);
ALTER TABLE pedagogy_referential_fixes ENABLE ROW LEVEL SECURITY;
ALTER TABLE pedagogy_referential_fixes FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON pedagogy_referential_fixes;
CREATE POLICY tenant_isolation ON pedagogy_referential_fixes USING (school_id = current_setting('app.school_id', true)::uuid)
  WITH CHECK (school_id = current_setting('app.school_id', true)::uuid);
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_tenant') THEN
    GRANT SELECT ON pedagogy_referential_fixes TO edusync_tenant;       -- read-only for the schools (trace)
  END IF;
END $$;

INSERT INTO ref_courses(code,label) VALUES
  ('TRAVAUX_PRATIQUES','Travaux pratiques'), ('TRAVAUX_MENAGERS','Travaux ménagers'),
  ('TRAVAUX_MUSICALE_ECRITURE','Travaux musicale / Ecriture'), ('APPLICATION_ELECTRIQUE','Application électrique')
ON CONFLICT (code) DO NOTHING;

DO $$
DECLARE
  r record; p record; place smallint; has_grades boolean; n integer;
BEGIN
  -- 1. removals: (official class, course)
  FOR r IN SELECT * FROM (VALUES
      ('4FOR','POUR_LE_CONTROLE'),('4HEB','POUR_LE_CONTROLE'),('4HP','POUR_LE_CONTROLE'),('4IA','POUR_LE_CONTROLE'),
      ('4LM','POUR_LE_CONTROLE'),('4MMO','POUR_LE_CONTROLE'),('4MUS','POUR_LE_CONTROLE'),('4PN','POUR_LE_CONTROLE'),
      ('4PPS','POUR_LE_CONTROLE'),('4VET','POUR_LE_CONTROLE'),('4SOC','OBT'),('4SOC','MAX'),
      ('3HYDRO','O_D_T'),('3HYDRO','R_D_M'),('4HYDRO','O_D_T'),('3MA','T_H_P')) AS v(cls, course)
  LOOP
    FOR p IN SELECT pr.id, pr.school_id, pr.academic_year_id FROM pedagogy_programmes pr
             JOIN pedagogy_programme_lines l ON l.programme_id=pr.id AND l.course_code=r.course
             WHERE pr.ref_class_code=r.cls AND pr.status IN ('DRAFT','VALIDATED')
               AND NOT EXISTS (SELECT 1 FROM pedagogy_referential_fixes f WHERE f.fix_code='4B-DEL-'||r.course AND f.programme_id=pr.id)
    LOOP
      SELECT EXISTS (SELECT 1 FROM pedagogy_grades g JOIN pedagogy_class_links k ON k.class_id=g.class_id
                     WHERE g.school_id=p.school_id AND g.academic_year_id=p.academic_year_id AND k.ref_class_code=r.cls
                       AND g.course_code=r.course AND g.status IS NOT NULL) INTO has_grades;
      IF NOT has_grades THEN
        DELETE FROM pedagogy_teaching_assignments a USING pedagogy_class_links k
          WHERE a.class_id=k.class_id AND k.ref_class_code=r.cls AND a.school_id=p.school_id AND a.course_code=r.course;
        DELETE FROM pedagogy_programme_lines WHERE programme_id=p.id AND course_code=r.course;
      END IF;
      INSERT INTO pedagogy_referential_fixes(fix_code,programme_id,school_id,outcome,details)
        VALUES ('4B-DEL-'||r.course, p.id, p.school_id, CASE WHEN has_grades THEN 'KEPT_GRADES' ELSE 'APPLIED' END,
                jsonb_build_object('class', r.cls, 'course', r.course));
    END LOOP;
  END LOOP;

  -- 2. additions, in this order: (official class, course, insert before course | NULL = at the end, max per period, exam)
  FOR r IN SELECT * FROM (VALUES
      (1,'1HYDRO','TRAVAUX_PRATIQUES',NULL,100,false,true),(2,'2HYDRO','TRAVAUX_PRATIQUES',NULL,100,false,true),
      (3,'3HYDRO','TRAVAUX_PRATIQUES',NULL,100,false,true),(4,'2NOR','TRAVAUX_PRATIQUES','STAGE',100,false,true),
      (5,'4MEN','RELIGION','ACTUALITES',10,true,false),(6,'4MEN','EDUCATION_A_LA_VIE','ACTUALITES',10,true,true),
      (7,'4MEN','EDUCATION_CIVIQUE_ET_MORALE','ACTUALITES',10,true,true),(8,'1HP','TRAVAUX_MUSICALE_ECRITURE','CHIMIE',20,true,true),
      (9,'1TCC','TRAVAUX_MENAGERS','COUPE',20,false,true),(10,'2TCC','TRAVAUX_MENAGERS','COUPE',20,false,true),
      (11,'4ELEC','APPLICATION_ELECTRIQUE','AUTOMATION',20,true,true))
      AS v(n, cls, course, before_course, mx, exam, mandatory) ORDER BY n
  LOOP
    FOR p IN SELECT pr.id, pr.school_id, pr.structure FROM pedagogy_programmes pr
             WHERE pr.ref_class_code=r.cls AND pr.status IN ('DRAFT','VALIDATED')
               AND NOT EXISTS (SELECT 1 FROM pedagogy_referential_fixes f WHERE f.fix_code='4B-ADD-'||r.course AND f.programme_id=pr.id)
    LOOP
      IF EXISTS (SELECT 1 FROM pedagogy_programme_lines WHERE programme_id=p.id AND course_code=r.course) THEN
        INSERT INTO pedagogy_referential_fixes(fix_code,programme_id,school_id,outcome,details)
          VALUES ('4B-ADD-'||r.course, p.id, p.school_id, 'ALREADY_OK', jsonb_build_object('class', r.cls, 'course', r.course));
        CONTINUE;
      END IF;
      SELECT sort_order INTO place FROM pedagogy_programme_lines WHERE programme_id=p.id AND course_code=r.before_course;
      IF place IS NULL THEN
        SELECT COALESCE(max(sort_order), 0) + 1 INTO place FROM pedagogy_programme_lines WHERE programme_id=p.id;
      ELSE
        UPDATE pedagogy_programme_lines SET sort_order = sort_order + 1 WHERE programme_id=p.id AND sort_order >= place;
      END IF;
      INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,has_exam,calculable,
          semester_structure,domain,subdomain,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3)
        VALUES (p.id, p.school_id, r.course, place, 'OFFICIEL', r.mandatory, r.exam, true, p.structure='SEMESTRIEL', NULL, NULL,
                r.mx, r.mx, CASE WHEN r.exam THEN 2*r.mx ELSE 0 END, r.mx, r.mx, CASE WHEN r.exam THEN 2*r.mx ELSE 0 END, 0, 0, 0);
      INSERT INTO pedagogy_referential_fixes(fix_code,programme_id,school_id,outcome,details)
        VALUES ('4B-ADD-'||r.course, p.id, p.school_id, 'APPLIED', jsonb_build_object('class', r.cls, 'course', r.course, 'place', place));
    END LOOP;
  END LOOP;

  -- 3. the order of every corrected programme is compacted again (1, 2, 3…), official order kept
  FOR p IN SELECT DISTINCT programme_id AS id FROM pedagogy_referential_fixes WHERE outcome='APPLIED' AND fix_code LIKE '4B-%' LOOP
    WITH o AS (SELECT course_code, row_number() OVER (ORDER BY sort_order, course_code) AS k FROM pedagogy_programme_lines WHERE programme_id=p.id)
    UPDATE pedagogy_programme_lines l SET sort_order = o.k FROM o WHERE l.programme_id=p.id AND l.course_code=o.course_code AND l.sort_order <> o.k;
    GET DIAGNOSTICS n = ROW_COUNT;
  END LOOP;
END $$;
