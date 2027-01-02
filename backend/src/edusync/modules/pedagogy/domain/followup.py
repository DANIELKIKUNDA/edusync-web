"""Who has not finished entering the marks, and what they are told (V2 lot 3c, owner 2026-11-22). Pure."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from edusync.modules.pedagogy.domain.course_names import told_apart
from edusync.modules.pedagogy.domain.grades import COLUMN_OF

REMIND_DAYS_BEFORE_END = 3
SHOWN = 12


def unfinished(cells: Iterable[Mapping[str, Any]], period: str) -> list[dict[str, Any]]:
    """Courses of the period with at least one present pupil without mark, grouped by teacher."""
    column, teachers, cells = COLUMN_OF[period], {}, list(cells)
    names = told_apart((r["class_id"], r["course_code"], r["course_label"], r.get("subdomain")) for r in cells)
    for r in cells:
        if int(r[column]) <= 0 or (period.startswith("EX") and not r["has_exam"]) or r["pupils"] == 0 or r["graded"] >= r["pupils"]:
            continue
        t = teachers.setdefault(str(r["membership_id"]), {"membership_id": str(r["membership_id"]), "user_id": str(r["user_id"]), "items": []})
        t["items"].append({"class_id": str(r["class_id"]), "class_label": r["class_label"], "course_code": r["course_code"],
                           "course_label": names[r["class_id"], r["course_code"]], "period": period, "missing": int(r["pupils"]) - int(r["graded"])})
    return list(teachers.values())


def shortened(lines: list[str], what: str = "") -> str:
    rest = len(lines) - SHOWN
    return "\n".join(lines[:SHOWN]) + (f"\n… et {rest} autre(s){what}" if rest > 0 else "")


def reminder(items: list[dict[str, Any]], deadline: date | None) -> tuple[str, str]:
    """(title, body) of the teacher's reminder."""
    lines = [f"{i['course_label']} — {i['class_label']} ({i['period']}) : {i['missing']} élève{'s' if i['missing'] > 1 else ''} sans cote" for i in items]
    return f"Cotes à compléter{f' avant le {deadline:%d/%m}' if deadline else ''}", shortened(lines, " cours")
