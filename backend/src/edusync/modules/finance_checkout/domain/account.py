"""What a pupil still owes, as the cash desk shows it: the same rule for one pupil and for the whole school."""
from __future__ import annotations

from typing import Any, Collection, Iterable, Mapping
from uuid import UUID

from edusync.modules.finance_checkout.domain.models import DueCharge, month_siblings, predecessors, sequential_eligibility


def open_lines(charges: Iterable[tuple[Mapping[str, Any], DueCharge]], required_at_enrollment: Collection[UUID] = ()) -> list[dict[str, Any]]:
    """The unsettled fees of one pupil. Settled ones (paid, exempted, regularized outside cash) still order the months but are
    not offered. `requires`: earlier periods to select with this one; `together`: the other fees of the same month (owner 2026-11-29).
    The month required at enrollment is payable before the older months."""
    rows = list(charges)
    due = [c for _, c in rows]
    eligible, before, together = sequential_eligibility(due), predecessors(due), month_siblings(due)
    lines = []
    for shown, c in rows:
        if c.remaining <= 0:
            continue
        free = c.id in required_at_enrollment
        allowed, reason = (True, None) if free else eligible[c.id]
        lines.append({**shown, "remaining": str(c.remaining), "eligible": allowed, "lock_reason": reason,
                      "requires": [] if free else [str(x) for x in before[c.id]], "together": [str(x) for x in together[c.id]]})
    return lines
