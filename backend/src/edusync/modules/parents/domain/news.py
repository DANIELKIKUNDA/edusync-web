"""The home page of a parent: what needs him now, the most urgent first. Pure. What the school closed is simply not given."""
from __future__ import annotations

from edusync.modules.parents.domain.presence import ABSENT, Missed


def news(*, money: dict | None = None, payments: list[dict] = (), missed: list[Missed] = (), results: str | None = None) -> list[dict]:
    """`money`: his situation; `payments` and `missed`: the latest first; `results`: the last column read out."""
    out: list[dict] = []
    if money and money["late"]:
        out.append({"kind": "LATE", "amounts": money["late"], "labels": money["late_labels"]})
    last = next((p for p in payments if not p["cancelled"]), None)
    if last:
        out.append({"kind": "PAID", "payment": last})
    if missed:
        out.append({"kind": "ABSENT" if missed[0].kind == ABSENT else "LATE_DAY", "day": missed[0].day, "justified": missed[0].reason is not None})
    if results is not None:
        out.append({"kind": "RESULTS", "label": results})
    return out
