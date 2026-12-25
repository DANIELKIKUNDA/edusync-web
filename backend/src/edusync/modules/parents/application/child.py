"""The four doors of a child: payments, results, presence, conduct. A door the school closed stays closed here too."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

from edusync.modules.parents.domain.money import late_labels, situation
from edusync.modules.parents.domain.opening import PAID_MONTHS, Opening
from edusync.modules.parents.domain.school_results import advice, failures
from edusync.modules.parents.ports.child_file import ChildFile, Proclaimed

SHOWN_PAYMENTS = 60


class Closed(PermissionError):
    def __init__(self):
        super().__init__("L’école n’a pas ouvert cette partie aux parents.")


@dataclass(slots=True)
class ChildQueries:
    file: ChildFile
    opening: Opening
    today: date

    def payments(self) -> dict:
        self._open(self.opening.payments)
        return {**situation(self.file.charges(), self.today), "payments": self.file.payments()[:SHOWN_PAYMENTS]}

    def results(self) -> dict:
        """Kept back while past months are not paid, when the school chose so. It opens by itself once they are."""
        self._open(self.opening.bulletins)
        late = late_labels(self.file.charges(), self.today) if self.opening.bulletin_rule == PAID_MONTHS else []
        columns = self.file.proclaimed()
        if late and columns:
            return {"kept_back": {"labels": late, "periods": [c.label for c in columns]}, "columns": []}
        return {"kept_back": None, "columns": [self._column(c) for c in columns]}

    def presence(self) -> dict:
        self._open(self.opening.attendance)
        missed = self.file.missed()
        absent = [m for m in missed if m.kind == "ABSENT"]
        return {"days_called": self.file.days_called(), "absent": len(absent), "unjustified": sum(1 for m in absent if m.reason is None),
                "late": len(missed) - len(absent), "days": [asdict(m) for m in missed]}

    def conduct(self) -> dict:
        self._open(self.opening.conduct)
        return {"periods": self.file.conduct()}

    def news(self) -> list[dict]:
        """The home page: what needs the parent now, the most urgent first. Only from the open doors."""
        out = []
        if self.opening.payments:
            money = situation(self.file.charges(), self.today)
            if money["late"]:
                out.append({"kind": "LATE", "amounts": money["late"], "labels": money["late_labels"]})
            last = next((p for p in self.file.payments() if not p["cancelled"]), None)
            if last:
                out.append({"kind": "PAID", "payment": last})
        if self.opening.attendance:
            recent = self.file.missed()[:1]
            if recent:
                out.append({"kind": "ABSENT" if recent[0].kind == "ABSENT" else "LATE_DAY", "day": recent[0].day, "justified": recent[0].reason is not None})
        if self.opening.bulletins:
            last_column = self.file.proclaimed()[:1]
            if last_column:
                out.append({"kind": "RESULTS", "label": last_column[0].label})
        return out

    @staticmethod
    def _open(door: bool) -> None:
        if not door:
            raise Closed

    @staticmethod
    def _column(c: Proclaimed) -> dict:
        bad = failures(c.courses)
        return {**{k: v for k, v in asdict(c).items() if k != "courses"},
                "courses": [{"label": x.label, "points": x.points, "maximum": x.maximum, "failed": x.failed} for x in c.courses],
                "failures": [x.label for x in bad], "advice": advice(c.courses)}
