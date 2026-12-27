"""The list read out to the pupils: its titles, the mention of a percentage, the statistics of a section, and its archive. Pure.
« Une fois la proclamation passée on n'y revient plus » (owner, 2026-11-26)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from edusync.modules.pedagogy.domain import results as rs

STAT_ROWS = (("inscrits", "Inscrits"), ("abandons", "Abandons"), ("deces", "Décès"), ("participants", "Participants"),
             ("non_classes", "Non classés"), ("reussite", "Réussite"), ("echec", "Échec"))


def stat_rows(stats: dict) -> tuple[tuple[str, str], ...]:
    """The rows of the State's table; the deaths only when there is one."""
    return tuple(r for r in STAT_ROWS if r[0] != "deces" or stats.get("deces", {}).get("T"))


ORD = {1: "1er", 2: "2e", 3: "3e"}
ORD_F = {1: "1ère", 2: "2e", 3: "3e", 4: "4e", 5: "5e", 6: "6e"}


@dataclass
class Letterhead:
    name: str = ""
    address: str = ""
    city: str = ""
    logo: Any = None                       # BytesIO of the school's stored logo, or None


@dataclass
class ClassProclamation:
    class_label: str
    section_label: str
    titular: str
    results: list[rs.PupilResult] = field(default_factory=list)
    statistics: dict = field(default_factory=dict)


def column_title(column: str, structure: str) -> str:
    """« DU 1er SEMESTRE », « DE LA 2e PÉRIODE », « DE L'EXAMEN DU 1er TRIMESTRE », « DE FIN D'ANNÉE »."""
    if column == "TG":
        return "DE FIN D'ANNÉE"
    n = int(column[-1])
    if column.startswith("P"):
        return f"DE LA {ORD_F[n]} PÉRIODE"
    if column.startswith("TOT_S"):
        return f"DU {ORD[n]} SEMESTRE"
    if column.startswith("TOT_T"):
        return f"DU {ORD[n]} TRIMESTRE"
    return f"DE L'EXAMEN DU {ORD[n]} {'TRIMESTRE' if structure == 'TRIMESTRIEL' else 'SEMESTRE'}"


def observation(percent) -> str:
    """The « OBSERVATION » of the list (owner 2026-11-26, option 2): the mention of the percentage, the scale of the bulletin's
    « Application » — Excellent from 80 %, Très bien 70 %, Bien 60 %, Assez bien 50 %, under 50 % « Échec » (in red)."""
    if percent is None:
        return ""
    for floor, label in ((80, "Excellent"), (70, "Très bien"), (60, "Bien"), (50, "Assez bien")):
        if percent >= floor:
            return label
    return "Échec"


def place_text(place: int | None) -> tuple[str, str]:
    """« 1 » + « ère », « 2 » + « ème » — the place as the paper model writes it (number, small raised suffix)."""
    if place is None:
        return "", ""
    return str(place), "ère" if place == 1 else "ème"


def sum_statistics(tables: list[dict]) -> dict:
    """The statistics of a section: the counts added class by class, the percentages recomputed on the totals (same bases
    as domain.results.statistics: abandons and participants over the inscrits, the others over the participants)."""
    out: dict[str, dict] = {}
    for key, _ in STAT_ROWS:
        out[key] = {s: sum(t.get(key, {}).get(s, 0) for t in tables) for s in ("F", "G", "T")}
    base = {"inscrits": None, "abandons": "inscrits", "deces": "inscrits", "participants": "inscrits", "non_classes": "participants", "reussite": "participants", "echec": "participants"}
    for key, over in base.items():
        whole = out[over]["T"] if over else 0
        out[key]["percent"] = rs.percent(out[key]["T"], whole) if over and whole else None
    return out


def _stat_json(stats: dict) -> dict:
    out = {}
    for key, row in stats.items():
        out[key] = {k: (str(v) if k == "percent" and v is not None else v) for k, v in row.items()} if isinstance(row, dict) else row
    return out


def to_snapshot(doc: ClassProclamation, title: str, year_label: str, school: Letterhead, proclaimed_on: date) -> dict:
    """The list as it was read to the pupils (owner 2026-11-26: « une fois la proclamation passée on n'y revient plus »)."""
    return {"version": 1, "title": title, "year": year_label, "date": proclaimed_on.isoformat(),
            "school": {"name": school.name, "address": school.address, "city": school.city},
            "class": doc.class_label, "section": doc.section_label, "titular": doc.titular, "statistics": _stat_json(doc.statistics),
            "results": [{"student_id": r.student_id, "name": r.name, "sex": r.sex, "status": r.status, "total": r.total, "maximum": r.maximum,
                         "percent": str(r.percent) if r.percent is not None else None, "place": r.place, "missing": r.missing, "success": r.success}
                        for r in doc.results if r.status not in rs.GONE]}


@dataclass(frozen=True)
class ProclaimedList:
    school: Letterhead
    document: ClassProclamation
    title: str
    year_label: str
    day: date


def read_snapshot(snap: dict, logo: Any = None) -> ProclaimedList:
    """From the archive — never from today's marks."""
    stats = {k: ({kk: (Decimal(vv) if kk == "percent" and vv is not None else vv) for kk, vv in v.items()} if isinstance(v, dict) else v)
             for k, v in snap["statistics"].items()}
    results = [rs.PupilResult(r["student_id"], r["name"], r["sex"], r["status"], r["total"], r["maximum"],
                              Decimal(r["percent"]) if r["percent"] is not None else None, r["place"], list(r["missing"]), r["success"])
               for r in snap["results"]]
    s = snap["school"]
    return ProclaimedList(Letterhead(s["name"], s["address"], s["city"], logo), ClassProclamation(snap["class"], snap["section"], snap["titular"], results, stats),
                          snap["title"], snap["year"], date.fromisoformat(snap["date"]))
