"""The sheet of a class: its programme, its pupils and the marks that count. Pure."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from edusync.modules.pedagogy.domain import grades as gd
from edusync.modules.pedagogy.domain import results as rs

Row = Mapping[str, Any]


def class_sheet(year: Row, class_: Row, lines: Iterable[Row], pupils: Iterable[Row], grades: Iterable[Row]) -> dict[str, Any]:
    marks: dict[str, dict[str, dict[str, int]]] = {}
    absent: dict[str, dict[str, set[str]]] = {}
    for g in grades:
        if g["status"] == "NOTE":                        # « a » and old « d » are missing marks (parent: non classé)
            marks.setdefault(str(g["student_id"]), {}).setdefault(g["course_code"], {})[g["period_code"]] = g["value"]
        elif g["status"] == "ABSENT":
            absent.setdefault(str(g["student_id"]), {}).setdefault(g["course_code"], set()).add(g["period_code"])
    lines = list(lines)
    return {
        "year": year, "class": dict(class_),
        "lines": [rs.Line(r["course_code"], r["label"], {code: int(r[col]) for code, col in gd.COLUMN_OF.items()},
                          calculable=r["calculable"], has_exam=r["has_exam"]) for r in lines],
        "line_meta": {r["course_code"]: {"domain": r["domain"], "subdomain": r["subdomain"], "sort_order": r["sort_order"]} for r in lines},
        "pupils": [{"student_id": str(p["id"]), "name": " ".join(x for x in (p["last_name"], p["middle_name"], p["first_name"]) if x),
                    "sex": p["gender"] if p["gender"] in ("M", "F") else None,
                    "left": p["status"] if p["status"] in ("ABANDON", "TRANSFERRED") else None} for p in pupils],
        "marks": marks, "absent": absent,
    }


def empty_sheet(year: Row, class_: Row) -> dict[str, Any]:
    """A class whose programme is not in service yet."""
    return class_sheet(year, class_, (), (), ())
