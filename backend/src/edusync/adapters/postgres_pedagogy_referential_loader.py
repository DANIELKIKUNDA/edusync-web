"""The shared ref_* tables of the official referential (provisioning, owner connection)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.pedagogy.domain.referential import MAX_KEYS


class PostgresReferentialStore:
    def __init__(self, connection):
        self.connection = connection

    def checksum(self, version):
        return self.connection.execute(text("SELECT checksum FROM ref_programme_versions WHERE code=:v"), {"v": version}).scalar()

    def replace(self, ref, lines):
        version = {"v": ref.version, "y": ref.meta["reference_year"], "d": ref.meta["published_on"]}
        self._save_section(ref.sections)
        self._save_option(ref.options)
        self._save_class(ref.classes)
        self._save_course(ref.courses)
        self._ensure_version(version)
        self._clear_lines({"v": ref.version})
        self._insert_line(lines)
        self._stamp_version({**version, "c": ref.checksum})

    def _save_section(self, params):
        self.connection.execute(text("""INSERT INTO ref_sections(code,label,sort_order) VALUES(:code,:label,:order)
        ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, sort_order=EXCLUDED.sort_order"""), params)

    def _save_option(self, params):
        self.connection.execute(text("""INSERT INTO ref_options(code,sigle,label,option_group,sort_order) VALUES(:code,:sigle,:label,:group,:order)
        ON CONFLICT (code) DO UPDATE SET sigle=EXCLUDED.sigle, label=EXCLUDED.label, option_group=EXCLUDED.option_group,
          sort_order=EXCLUDED.sort_order"""), params)

    def _save_class(self, params):
        self.connection.execute(text("""INSERT INTO ref_classes(code,label,section_code,option_code,level_order,cycle,structure)
        VALUES(:code,:label,:section,:option,:order,:cycle,:structure)
        ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, section_code=EXCLUDED.section_code, option_code=EXCLUDED.option_code,
          level_order=EXCLUDED.level_order, cycle=EXCLUDED.cycle, structure=EXCLUDED.structure"""), params)

    def _save_course(self, params):
        self.connection.execute(text("""INSERT INTO ref_courses(code,label) VALUES(:code,:label)
        ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label"""), params)

    def _ensure_version(self, params):
        self.connection.execute(text("""INSERT INTO ref_programme_versions(code,reference_year,published_on,checksum)
        VALUES(:v,:y,CAST(:d AS date),'')
        ON CONFLICT (code) DO NOTHING"""), params)

    def _clear_lines(self, params):
        self.connection.execute(text("DELETE FROM ref_programme_lines WHERE version_code=:v"), params)

    def _insert_line(self, params):
        self.connection.execute(text(f"""INSERT INTO ref_programme_lines(version_code,class_code,course_code,sort_order,mandatory,has_exam,calculable,
          semester_structure,domain,subdomain,{','.join(MAX_KEYS)})
        VALUES(:v,:cls,:course,:order,:mandatory,:exam,:calculable,:semester,:domain,:subdomain,{','.join(':' + k for k in MAX_KEYS)})"""), params)

    def _stamp_version(self, params):
        self.connection.execute(text("""UPDATE ref_programme_versions SET reference_year=:y, published_on=CAST(:d AS date), checksum=:c, loaded_at=now()
        WHERE code=:v"""), params)
