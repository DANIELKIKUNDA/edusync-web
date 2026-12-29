"""Tells the parents what happened. The cash desk, the roll call and the proclamation know nothing of it: the worker reads what
they recorded, so a notice never slows or stops a payment, and none is forgotten whatever screen recorded it."""
from __future__ import annotations

from collections.abc import Callable

from edusync.modules.parents.domain import notices as say
from edusync.modules.parents.domain.alert import Alert
from edusync.modules.parents.domain.delivery import OVERLAP, WAITING
from edusync.modules.parents.domain.notices import Words
from edusync.modules.parents.ports.notices import Fact, NoticeSource, PushQueue
from edusync.modules.pedagogy.domain.results import LABELS
from edusync.shared.application.phones import Call, ring_phones

WORDS: dict[str, Callable[..., Words]] = {say.PAYMENT: say.payment, say.CANCELLED: say.cancelled, say.ABSENCE: say.absence, say.LATE: say.late, say.RESULTS: lambda child, period: say.results(child, LABELS[period])}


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


def deliver_one(queue: PushQueue, send: Callable[[str, str, str, Alert], str]) -> bool:
    """send(device, its sealed token, notice, what the phone shows) → SENT, INVALID_TOKEN, RETRYABLE or PERMANENT."""
    push = queue.take()
    if push is None:
        return False
    ring_phones(queue, Call(push.notice_id, push.alert.title, push.attempts, push.devices), lambda device, sealed, notice, _: send(device, sealed, notice, push.alert))
    return True
