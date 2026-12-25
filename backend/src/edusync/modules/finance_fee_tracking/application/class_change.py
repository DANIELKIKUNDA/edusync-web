"""A pupil changes class: his fees follow, from the month of the change (owner, 2026-12-24)."""
from __future__ import annotations

from datetime import date

from edusync.modules.finance_fee_tracking.domain.class_change import ADD, KEEP, REPRICE, STOP, first_month, plan, terms
from edusync.modules.finance_fee_tracking.ports.class_change import ClassChangeFees


def follow_fees(fees: ClassChangeFees, change: date) -> dict:
    done = {REPRICE: 0, STOP: 0, ADD: 0, KEEP: 0}
    advance = False
    for step in plan(change, fees.owed(), fees.prices()):
        done[step.action] += 1
        if step.action == REPRICE:
            fees.forget_change(step.charge_id)
            net, less = terms(fees.net(step.schedule_id), fees.paid(step.charge_id))
            fees.reprice(step.charge_id, step.schedule_id, net)
            if less > 0:
                fees.lower(step.charge_id, less)
                advance = True
        elif step.action == STOP:
            fees.stop(step.charge_id)
        elif step.action == ADD:
            fees.add(step.schedule_id)
    if any(done.values()):
        fees.settle()
    return {"since": first_month(change).isoformat(), "new_price": done[REPRICE] + done[ADD], "stopped": done[STOP], "kept": done[KEEP], "advance": advance}
