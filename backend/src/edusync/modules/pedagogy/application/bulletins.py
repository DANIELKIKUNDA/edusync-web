"""The bulletins of a class, or of one pupil: everything to write on the State's page, before it is drawn."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from edusync.modules.pedagogy.domain import deliberation as dl
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.pedagogy.domain.bulletin import (END_OF_YEAR, PupilBulletin, SchoolHeader, column_conduct, only_sources, reached,
                                                      told)
from edusync.modules.pedagogy.ports.bulletins import BulletinReader, Official
from edusync.shared.application.errors import NotFound


@dataclass(frozen=True, slots=True)
class BulletinFile:
    ref_class: str
    class_label: str
    year_label: str
    lines: list[rs.Line]
    school: SchoolHeader
    official: Official
    pupils: list[PupilBulletin]


@dataclass(slots=True)
class BulletinQueries:
    reader: BulletinReader

    def file(self, sheet: Mapping[str, Any], *, student_id: str | None = None, proclaimed: Collection[str] | None = None) -> BulletinFile:
        """`sheet`: the class sheet (ClassSheetQueries). `proclaimed`: only what these columns told the pupils — what a
        family may read; None: every column already entered, for the school itself."""
        cls, year, class_id = sheet["class"], sheet["year"], sheet["class"]["id"]
        structure = cls["structure"] or "SEMESTRIEL"
        printable = reached(structure, sheet["marks"])
        if proclaimed is not None:
            printable = told(structure, printable, proclaimed)
        whole_year = proclaimed is None or END_OF_YEAR in proclaimed
        conduct = self.reader.conduct(class_id, year["id"], structure, [c for c in printable if c in rs.PERIODS])
        who = self.reader.identities(class_id, year["id"])
        rounds = self.reader.rounds(class_id) if whole_year else {}
        exam = self.reader.exam(class_id, year["id"]) if whole_year else None
        results = {col: {r.student_id: r for r in rs.class_results(sheet["lines"], structure, col, sheet["pupils"], sheet["marks"])} for col in printable}
        classified = {col: sum(1 for r in res.values() if r.status == "CLASSE") for col, res in results.items()}
        present = [p for p in sheet["pupils"] if p.get("left") != "TRANSFERRED"]
        participants = sum(1 for p in present if p.get("left") not in rs.GONE)
        wanted = [p for p in present if student_id is None or p["student_id"] == str(student_id)]
        if not wanted:
            raise NotFound("Élève introuvable dans cette classe")
        pupils = []
        for p in wanted:
            sid = p["student_id"]
            known = who.get(sid, {})
            born = known.get("birth_date")
            decision, courses, percents = dl.bulletin_decision(rounds.get(1, {}).get(sid), rounds.get(2, {}).get(sid))
            marks = sheet["marks"].get(sid, {})
            pupils.append(PupilBulletin(
                name=p["name"], sex=p.get("sex") or "", birth_place=known.get("birth_place") or "", birth_date=born.strftime("%d/%m/%Y") if born else "",
                class_label=cls["label"], national_id=known.get("mineduc_id") or "", permanent_number=known.get("permanent_number") or "",
                marks=marks if proclaimed is None else only_sources(structure, printable, marks),
                column_results={col: res[sid] for col, res in results.items() if sid in res}, participants=participants, classified=classified,
                conduct=column_conduct(structure, printable, conduct.get(sid, {})), printable_columns=printable, decision=decision,
                repechage_courses=courses, repechage=percents, exetat=exam.marks.get(sid) if exam else None, centre_code=exam.centre_code if exam else ""))
        return BulletinFile(cls["ref_class_code"] or "", cls["label"], year["label"], sheet["lines"], self.reader.school(),
                            self.reader.official(cls["ref_class_code"]), pupils)
