"""The four doors of a child: payments, results, presence, conduct. A door the school closed stays closed here too."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

from edusync.modules.parents.domain.money import late_labels, situation
from edusync.modules.parents.domain.news import news
from edusync.modules.parents.domain.opening import Opening, check_open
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

    def results(self) -> dict:
        """Kept back while past months are not paid, when the school chose so. It opens by itself once they are."""
        check_open(self.opening.bulletins)
        late = self.opening.results_kept_for(lambda: late_labels(self.file.charges(), self.today))
        columns = self.file.proclaimed()
        if late and columns:
            return {"kept_back": {"labels": late, "periods": [c.label for c in columns]}, "columns": []}
        return {"kept_back": None, "columns": [self._column(c) for c in columns]}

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
