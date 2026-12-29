"""The five doors of a child: payments, results (with the bulletin), homework, presence, conduct. A door the school closed stays closed here too."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

from edusync.modules.parents.domain.homework import OVER, by_day
from edusync.modules.parents.domain.money import late_labels, receipt_of, situation
from edusync.modules.parents.domain.news import news
from edusync.modules.parents.domain.opening import KeptBack, Opening, check_open
from edusync.modules.parents.domain.presence import presence
from edusync.modules.parents.domain.school_results import advice, failures
from edusync.modules.parents.ports.child_file import ChildFile, Proclaimed

SHOWN_PAYMENTS = 60


@dataclass(slots=True)
class ChildQueries:
    file: ChildFile
    opening: Opening
    today: date

    def payments(self) -> dict:
        check_open(self.opening.payments)
        return {**situation(self.file.charges(), self.today), "payments": self.file.payments()[:SHOWN_PAYMENTS]}

    def receipt(self, payment_id: str) -> bytes:
        check_open(self.opening.payments)
        return self.file.receipt(receipt_of(self.file.payments(), payment_id)["id"])

    def results(self) -> dict:
        """Kept back while past months are not paid, when the school chose so. It opens by itself once they are."""
        check_open(self.opening.bulletins)
        late = self.opening.results_kept_for(lambda: late_labels(self.file.charges(), self.today))
        columns = self.file.proclaimed()
        if late and columns:
            return {"kept_back": {"labels": late, "periods": [c.label for c in columns]}, "columns": [], "bulletin": False}
        return {"kept_back": None, "columns": [self._column(c) for c in columns], "bulletin": bool(columns) and self.file.has_bulletin()}

    def bulletin(self) -> bytes:
        """The same door and the same rule as the results: only what was read out to the pupils."""
        check_open(self.opening.bulletins)
        late = self.opening.results_kept_for(lambda: late_labels(self.file.charges(), self.today))
        if late:
            raise KeptBack(late)
        columns = self.file.proclaimed()
        if not columns or not self.file.has_bulletin():
            raise LookupError("Le bulletin n’est pas encore disponible. Il s’ouvrira ici après la proclamation.")
        return self.file.bulletin(columns)

    def homework(self) -> dict:
        check_open(self.opening.homework)
        return by_day(self.file.homework(self.today - OVER), self.today)

    def presence(self) -> dict:
        check_open(self.opening.attendance)
        return presence(self.file.missed(), self.file.days_called())

    def conduct(self) -> dict:
        check_open(self.opening.conduct)
        return {"periods": self.file.conduct()}

    def news(self) -> list[dict]:
        """Reads only behind the open doors."""
        o, f = self.opening, self.file
        return news(money=situation(f.charges(), self.today) if o.payments else None, payments=f.payments() if o.payments else [],
                    missed=f.missed() if o.attendance else [], results=next((c.label for c in f.proclaimed()), None) if o.bulletins else None)

    @staticmethod
    def _column(c: Proclaimed) -> dict:
        bad = failures(c.courses)
        return {**{k: v for k, v in asdict(c).items() if k != "courses"},
                "courses": [{"label": x.label, "points": x.points, "maximum": x.maximum, "failed": x.failed} for x in c.courses],
                "failures": [x.label for x in bad], "advice": advice(c.courses)}
