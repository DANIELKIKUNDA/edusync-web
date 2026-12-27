"""The pupils of the schools of an organisation, reading side. Each school is read on its own connection, under its own
row-level rules, with the very query its own « Effectifs » screen uses: the two can never disagree."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
from edusync.modules.effectifs.domain.models import row_from_mapping
from edusync.modules.organisations.domain.figures import NO_LEVEL, NO_OPTION, UNREADABLE, ClassFigures, Heading, SchoolFigures

log = logging.getLogger(__name__)
AT_ONCE = 4                                       # of the 15 connections a server keeps: the schools at work come first

_COUNT = "\n".join(f"""count(*) FILTER (WHERE {which} AND gender='F')::int {name}_f,count(*) FILTER (WHERE {which} AND gender='M')::int {name}_m,
          count(*) FILTER (WHERE {which})::int {name}_t,""" for name, which in (
    ("enrolled", "true"), ("abandoned", "abandoned"), ("transferred", "transferred"), ("deceased", "deceased"),
    ("active", "NOT abandoned AND NOT transferred AND NOT deceased"))).rstrip(",")


class PostgresSchoolCounts:
    def __init__(self, tenant_db):
        self.tenant_db = tenant_db

    def of(self, schools):
        if len(schools) < 2:
            return [self._one(s) for s in schools]
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(schools))) as together:
            return list(together.map(self._one, schools))

    def _one(self, school) -> SchoolFigures:
        place = " · ".join(x for x in (school["city"], school["province"]) if x)
        try:
            with self.tenant_db.tenant_transaction(school_id=school["id"]) as conn:
                repository = PostgresEffectifsRepository(conn)
                year = repository.year(school["id"])
                rows = conn.execute(text(repository._base_flags_cte("true") + f"""
                  SELECT base.class_id,base.class_label,base.section_code,coalesce(rs.label,base.section_label) section_label,base.option_code,base.option_label,
                         coalesce(rs.sort_order,500) section_order,rc.code level_code,rc.label level_label,rc.sort_order level_order,{_COUNT}
                    FROM base LEFT JOIN rdc_reference_sections rs ON rs.code=upper(base.section_code)
                    LEFT JOIN rdc_reference_classes rc ON rc.code=upper(base.reference_code)
                   GROUP BY 1,2,3,4,5,6,7,8,9,10 ORDER BY section_order,section_label,level_order NULLS LAST,class_label"""),
                                    {"sid": school["id"], "yid": year["id"]}).mappings().all() if year else []
            return SchoolFigures.read(school["id"], school["name"], place, year["label"] if year else None, [_class(r) for r in rows])
        except Exception:  # noqa: BLE001 — one school in trouble is said so; the others are still shown
            log.exception("organisation figures: a school could not be read", extra={"school_id": str(school["id"])})
            return SchoolFigures(school["id"], school["name"], place, UNREADABLE)


def _class(r) -> ClassFigures:
    count = row_from_mapping(r)
    return ClassFigures(r["class_id"], r["class_label"], Heading(r["section_code"].upper(), r["section_label"], r["section_order"]),
                        Heading(r["level_code"], r["level_label"], r["level_order"]) if r["level_code"] else NO_LEVEL,
                        Heading(r["option_code"].upper(), r["option_label"]) if r["option_code"] else NO_OPTION,
                        count.enrolled, count.abandoned, count.transferred, count.active, count.deceased)
