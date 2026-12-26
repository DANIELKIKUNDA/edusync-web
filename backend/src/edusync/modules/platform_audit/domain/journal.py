"""The platform's audit log: what may be asked, what is hidden, how much may be exported. Pure rules."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from edusync.shared.domain.errors import RuleViolation

EXPORT_MAX_ROWS = 10_000
EXPORT_MAX_DAYS = 92

CATEGORIES = ("FAILURES", "SECURITY", "PLATFORM", "SCHOOLS")
SCOPES = ("PLATFORM", "SCHOOL")
RESULTS = ("SUCCESS", "REJECTED", "FAILED")
SORTS = ("newest", "oldest")
SENSITIVE = re.compile(r"(pass(word)?|secret|token|otp|totp|cookie|api[_-]?key|private[_-]?key|recovery[_-]?codes?$|qr|signature)", re.I)


def redact(value: Any) -> Any:
    """Masks the value of any sensitive key (numbers and booleans are kept: counts such as recovery_codes: 10)."""
    if isinstance(value, dict):
        return {k: ("[masqué]" if SENSITIVE.search(k) and not isinstance(v, (int, float, bool)) and v is not None else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def moment(value: str | None, *, end: bool = False) -> datetime | None:
    """A day given alone as an end includes that whole day."""
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value)
    except ValueError as exc:
        raise RuleViolation("Date invalide (format AAAA-MM-JJ)", 422) from exc
    return d + timedelta(days=1) if end and len(value) == 10 else d


def identifier(q: str | None) -> str | None:
    """A pasted identifier (event, object, correlation) is matched exactly through the indexes; anything else is text."""
    try:
        return str(UUID((q or "").strip())) if q and len(q.strip()) == 36 else None
    except ValueError:
        return None


def _one_of(value: str | None, allowed: tuple[str, ...], message: str) -> str | None:
    if value not in (None, "", *allowed):
        raise RuleViolation(message, 422)
    return value or None


def filters(action, school, scope, actor, result, date_from, date_to, correlation_id, entity_id, q, category=None) -> dict[str, Any]:
    clean = lambda v: (v or "").strip() or None
    category = _one_of(category, CATEGORIES, "Catégorie invalide")
    scope, result = _one_of(scope, SCOPES, "Portée invalide"), _one_of(result, RESULTS, "Résultat invalide")
    return {"action": (action or "").strip().upper() or None, "school": clean(school), "scope": scope, "actor": clean(actor), "result": result,
            "dfrom": moment(date_from), "dto": moment(date_to, end=True), "corr": correlation_id, "entity": entity_id, "q": clean(q), "cat": category,
            "quuid": identifier(q)}


def exportable_period(start: datetime | None, end: datetime | None, now: datetime) -> None:
    if not start:
        raise RuleViolation("Indiquez une date de début pour exporter", 422)
    if ((end or now) - start).days > EXPORT_MAX_DAYS:
        raise RuleViolation(f"Période trop longue : {EXPORT_MAX_DAYS} jours au maximum par export", 422)


def exportable_size(rows: int) -> None:
    if rows > EXPORT_MAX_ROWS:
        raise RuleViolation(f"Plus de {EXPORT_MAX_ROWS} lignes : affinez les filtres", 422)
