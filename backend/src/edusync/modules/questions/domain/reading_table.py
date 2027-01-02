"""The words the engine reads with, as data: a device without network reads a question with THIS table, sent by the server with the
lessons. It holds no list of its own, so the two can never drift apart (contracts/QUESTION_READING.json checks every sentence of the book)."""
from __future__ import annotations

from typing import Any

from edusync.modules.questions.domain import understanding as u
from edusync.modules.questions.domain.follow_up import LINKS
from edusync.modules.questions.domain.phrasing import ORDINALS, SAID
from edusync.modules.questions.domain.who import AGE_WORDS, AGES, NUMBERS
from edusync.modules.questions.domain.vocabulary import CURRENCIES, LEARNING, MONTH_LABEL, MONTHS, SHOWN_AS, SILENT, STOPPING, WORDS


def table() -> dict[str, Any]:
    words = lambda s: " ".join(sorted(s))                                                                       # noqa: E731
    return {"ideas": {str(i): w for i, w in WORDS.items()}, "months": MONTHS, "month_label": {str(k): v for k, v in MONTH_LABEL.items()}, "sections": u.SECTIONS, "currencies": CURRENCIES, "spans": {k: str(v) for k, v in u.SPANS.items()},
            "stopping": words(STOPPING), "silent": words(SILENT), "learning": words(LEARNING), "about_us": words(u.ABOUT_US), "ordinals": ORDINALS, "said": [list(s) for s in SAID],
            "phrases": [{"words": sorted(w), "topic": str(t)} for w, t in u.PHRASES], "can": {str(t): sorted(c) for t, c in u.CAN.items()}, "limit_said": u.LIMIT_SAID,
            "sums": words(u.SUMS), "counted": words(u.COUNTED), "of": words(u.OF), "has": words(u.HAS), "links": " ".join(LINKS), "ages": [list(a) for a in AGES], "age_words": words(AGE_WORDS), "numbers": NUMBERS, "tranches": u.TRANCHES, "parts": words(u.PARTS),
            "crowd": words(u.CROWD), "one": words(u.ONE), "shown_as": SHOWN_AS}
