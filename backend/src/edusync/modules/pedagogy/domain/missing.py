"""What keeps pupils « non classés », and what to do (V2 lot 4f, owner 2026-11-26: « le système doit avoir une intelligence
pour comprendre ça … qui analyse tout ça en quelques secondes »).

A rule engine, not a guess: for every pupil still in the class, every calculable course and every period already over,
a missing mark (never given, or « a ») is found, explained (arrived after the period / absent / not given), and its
consequence is told (the columns where the pupil stays non classé). It runs in milliseconds, offline, free, and never
sends the pupils' data anywhere."""
from __future__ import annotations

from datetime import date

from edusync.modules.pedagogy.domain import results as rs

REASONS = {"ARRIVE_APRES": "arrivé après la période", "ABSENT": "absent à l’évaluation", "NON_DONNEE": "cote pas encore donnée"}


def analyse(lines: list[rs.Line], structure: str, pupils: list[dict], marks: dict[str, dict[str, dict[str, int]]],
            absent: dict[str, dict[str, set[str]]], periods_done: list[str], arrivals: dict[str, date | None],
            ends: dict[str, date], catch_up: set[tuple[str, str, str]] | None = None) -> list[dict]:
    """pupils: {student_id, name, left}; periods_done: the simple periods already over (in order); arrivals: enrollment date;
    ends: last day of each period; catch_up: (pupil, course, period) of the marks given as « rattrapage » (they prove no
    presence). Returns one entry per pupil who misses at least one mark."""
    catch_up = catch_up or set()
    out = []
    order = {code: i for i, (code, _) in enumerate(rs.STRUCTURES[structure])}
    for p in pupils:
        if p.get("left"):
            continue
        sid, arrived = p["student_id"], arrivals.get(p["student_id"])
        courses, missing_periods = [], set()
        # arrived after a period: enrolled after its last day and not one mark of it — never true for pupils imported during
        # the year who already have marks
        seen = {period for code, course in marks.get(sid, {}).items() for period, v in course.items()
                if v is not None and (sid, code, period) not in catch_up}
        for line in lines:
            if not line.calculable:
                continue
            gaps = []
            for period in periods_done:
                if not line.applies(period) or marks.get(sid, {}).get(line.course_code, {}).get(period) is not None:
                    continue
                reason = ("ARRIVE_APRES" if arrived and period in ends and arrived > ends[period] and period not in seen
                          else "ABSENT" if period in absent.get(sid, {}).get(line.course_code, set()) else "NON_DONNEE")
                gaps.append({"period": period, "reason": reason})
                missing_periods.add(period)
            if gaps:
                courses.append({"course_code": line.course_code, "label": line.label, "gaps": gaps})
        if not courses:
            continue
        blocks = sorted((code for code, src in rs.STRUCTURES[structure] if missing_periods & set(src)), key=order.get)
        count = sum(len(c["gaps"]) for c in courses)
        late = sorted({g["period"] for c in courses for g in c["gaps"] if g["reason"] == "ARRIVE_APRES"}, key=order.get)
        out.append({"student_id": sid, "name": p["name"], "arrived_on": arrived.isoformat() if arrived and late else None,
                    "missing": count, "courses": courses, "blocks": blocks, "sentence": sentence(arrived if late else None, count, late, blocks)})
    return sorted(out, key=lambda e: e["name"])


def sentence(arrived: date | None, count: int, late: list[str], blocks: list[str]) -> str:
    """« Arrivé le 20/11/2026 : 8 cotes à rattraper (1re période). Sans elles, non classé : 1re période, 1er semestre, année. »"""
    marks = f"{count} cote{'s' if count > 1 else ''} à donner"
    head = f"Arrivé le {arrived.strftime('%d/%m/%Y')} : {marks} ({', '.join(rs.LABELS[p] for p in late)})" if arrived else marks.capitalize()
    where = ", ".join("année" if b == "TG" else rs.LABELS[b] for b in blocks)
    return f"{head}. Sans elles, non classé : {where}."
