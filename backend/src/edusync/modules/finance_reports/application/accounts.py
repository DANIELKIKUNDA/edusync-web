"""The months of every pupil's account for one year, kept on the device (owner, 31/12/2026: « l'assistant doit trouver
les données hors connexion »). Read side only; the reader's scope (section, class) applies as on the pupil's screen."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from edusync.modules.finance_reports.ports.reports import YearAccounts


def _plain(v: Any) -> Any:
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, UUID):
        return str(v)
    return v


def year_accounts(book: YearAccounts, *, school_id: UUID, year_id: UUID, scopes: Any) -> dict[str, Any]:
    items = []
    for pupil in book.year_accounts(school_id, year_id, scopes=scopes):
        items.append({"student_id": _plain(pupil["student_id"]), "class_label": pupil["class_label"],
                      "charges": [{k: _plain(v) for k, v in c.items()} for c in pupil["charges"]]})
    return {"year_id": str(year_id), "items": items}
