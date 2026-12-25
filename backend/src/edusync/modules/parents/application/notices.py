"""Tells the parents what happened. The cash desk, the roll call and the proclamation know nothing of it: the worker reads what
they recorded, so a notice never slows or stops a payment, and none is forgotten whatever screen recorded it."""
from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.domain.notices import Words
from edusync.modules.parents.ports.notices import Fact, NoticeSource, PushQueue
from edusync.modules.pedagogy.domain.results import LABELS

# source → how long to wait before telling: a mistake of the roll call or of the proclamation can be corrected first
WAITING = {"PAYMENTS": timedelta(0), "REVERSALS": timedelta(0), "ABSENCES": timedelta(minutes=10), "RESULTS": timedelta(minutes=10)}
OVERLAP = timedelta(minutes=15)          # a long transaction may appear late: read again a little, the same fact is written once
WORDS: dict[str, Callable[..., Words]] = {say.PAYMENT: say.payment, say.CANCELLED: say.cancelled, say.ABSENCE: say.absence, say.LATE: say.late, say.RESULTS: lambda child, period: say.results(child, LABELS[period])}
MOST_ATTEMPTS = 5


def words_of(fact: Fact) -> Words:
    return WORDS[fact.kind](fact.to.child, **fact.facts)


def collect(source: NoticeSource) -> int:
    told = 0
    for name, wait in WAITING.items():
        until = source.now() - wait
        since = source.seen_until(name)
        if since is not None:                      # the first time, only the future is told
            for fact in source.fresh(name, since - OVERLAP, until):
                source.write(fact, words_of(fact))
                told += 1
        source.remember(name, until)
    return told


def deliver_one(queue: PushQueue, send: Callable[[str, str, str, str], str]) -> bool:
    """send(device, its sealed token, notice, title) → SENT, INVALID_TOKEN, RETRYABLE or PERMANENT."""
    push = queue.take()
    if push is None:
        return False
    if not push.devices:
        queue.settle(push.notice_id, "NO_DEVICE")
        return True
    outcomes = []
    for device_id, sealed in push.devices:
        outcome = send(device_id, sealed, push.notice_id, f"{say.ON_LOCK_SCREEN[push.kind]} — {push.school}")
        outcomes.append(outcome)
        if outcome == "SENT":
            queue.device_used(device_id)
        elif outcome == "INVALID_TOKEN":
            queue.forget_device(device_id, outcome)
    if "SENT" in outcomes:
        queue.settle(push.notice_id, "SENT")
    elif "RETRYABLE" in outcomes and push.attempts + 1 < MOST_ATTEMPTS:
        queue.settle(push.notice_id, "WAITING", retry_in=60 * 4 ** push.attempts)
    else:
        queue.settle(push.notice_id, "FAILED")
    return True
