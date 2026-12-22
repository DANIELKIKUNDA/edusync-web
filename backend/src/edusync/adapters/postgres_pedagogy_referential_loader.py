"""SQL of referential_loader.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.modules.pedagogy.domain.referential import MAX_KEYS



class PostgresReferentialLoaderDesk:
    def __init__(self, connection):
        self.connection = connection

    def version_checksum(self, params):
        return self.connection.execute(text("SELECT checksum FROM ref_programme_versions WHERE code=:v"), params).scalar()

    def save_section(self, params):
        return self.connection.execute(text("""INSERT INTO ref_sections(code,label,sort_order) VALUES(:code,:label,:order)
        ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, sort_order=EXCLUDED.sort_order"""), params)

    def save_option(self, params):
        return self.connection.execute(text("""INSERT INTO ref_options(code,sigle,label,option_group,sort_order) VALUES(:code,:sigle,:label,:group,:order)
        ON CONFLICT (code) DO UPDATE SET sigle=EXCLUDED.sigle, label=EXCLUDED.label, option_group=EXCLUDED.option_group,
          sort_order=EXCLUDED.sort_order"""), params)

    def save_class(self, params):
        return self.connection.execute(text("""INSERT INTO ref_classes(code,label,section_code,option_code,level_order,cycle,structure)
        VALUES(:code,:label,:section,:option,:order,:cycle,:structure)
        ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label, section_code=EXCLUDED.section_code, option_code=EXCLUDED.option_code,
          level_order=EXCLUDED.level_order, cycle=EXCLUDED.cycle, structure=EXCLUDED.structure"""), params)

    def save_course(self, params):
        return self.connection.execute(text("""INSERT INTO ref_courses(code,label) VALUES(:code,:label)
        ON CONFLICT (code) DO UPDATE SET label=EXCLUDED.label"""), params)

    def ensure_version(self, params):
        return self.connection.execute(text("""INSERT INTO ref_programme_versions(code,reference_year,published_on,checksum)
        VALUES(:v,:y,CAST(:d AS date),'')
        ON CONFLICT (code) DO NOTHING"""), params)

    def clear_lines(self, params):
        return self.connection.execute(text("DELETE FROM ref_programme_lines WHERE version_code=:v"), params)

    def insert_line(self, params):
        return self.connection.execute(text(f"""INSERT INTO ref_programme_lines(version_code,class_code,course_code,sort_order,mandatory,has_exam,calculable,
          semester_structure,domain,subdomain,{','.join(MAX_KEYS)})
        VALUES(:v,:cls,:course,:order,:mandatory,:exam,:calculable,:semester,:domain,:subdomain,{','.join(':' + k for k in MAX_KEYS)})"""), params)

    def stamp_version(self, params):
        return self.connection.execute(text("""UPDATE ref_programme_versions SET reference_year=:y, published_on=CAST(:d AS date), checksum=:c, loaded_at=now()
        WHERE code=:v"""), params)
