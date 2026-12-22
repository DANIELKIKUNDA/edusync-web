"""Read side of the platform audit log (append-only: this module only reads)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from uuid import UUID

from edusync.adapters.postgres_platform_audit import PostgresPlatformAuditDesk
from edusync.shared.application.errors import NotFound, Refused

EXPORT_MAX_ROWS = 10_000
EXPORT_MAX_DAYS = 92

CATEGORIES = ("FAILURES", "SECURITY", "PLATFORM", "SCHOOLS")
SENSITIVE = re.compile(r"(pass(word)?|secret|token|otp|totp|cookie|api[_-]?key|private[_-]?key|recovery[_-]?codes?$|qr|signature)", re.I)


def redact(value):
    """Masks the value of any sensitive key (numbers and booleans are kept: counts such as recovery_codes: 10)."""
    if isinstance(value, dict):
        return {k: ("[masqué]" if SENSITIVE.search(k) and not isinstance(v, (int, float, bool)) and v is not None else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def _date(value: str | None, *, end: bool = False):
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value)
    except ValueError as exc:
        raise Refused("Date invalide (format AAAA-MM-JJ)", 422) from exc
    return d + timedelta(days=1) if end and len(value) == 10 else d


def _uuid_or_none(q: str | None) -> str | None:
    """A pasted identifier (event, object, correlation) is matched exactly through the indexes; anything else is text."""
    try:
        return str(UUID((q or "").strip())) if q and len(q.strip()) == 36 else None
    except ValueError:
        return None


def filters(action, school, scope, actor, result, date_from, date_to, correlation_id, entity_id, q, category=None) -> dict:
    if category not in (None, "") and category not in CATEGORIES:
        raise Refused("Catégorie invalide", 422)
    if scope not in (None, "", "PLATFORM", "SCHOOL"):
        raise Refused("Portée invalide", 422)
    if result not in (None, "", "SUCCESS", "REJECTED", "FAILED"):
        raise Refused("Résultat invalide", 422)
    return {"action": (action or "").strip().upper() or None, "school": (school or "").strip() or None, "scope": scope or None,
            "actor": (actor or "").strip() or None, "result": result or None, "dfrom": _date(date_from), "dto": _date(date_to, end=True),
            "corr": correlation_id, "entity": entity_id, "q": (q or "").strip() or None, "cat": category or None, "quuid": _uuid_or_none(q)}



def audit_page(desk: PostgresPlatformAuditDesk, params: dict, *, limit: int, cursor_at: str | None, cursor_id: UUID | None,
               sort: str) -> dict:
    """One page, keyset on (occurred_at, id), newest first by default; one query for the page."""
    if (cursor_at is None) != (cursor_id is None):
        raise Refused("Curseur incomplet", 422)
    if sort not in ("newest", "oldest"):
        raise Refused("Tri invalide", 422)
    params = {**params, "ca": _date(cursor_at), "cid": cursor_id, "lim": limit + 1}
    keyset, order = ("<", "DESC") if sort == "newest" else (">", "ASC")
    rows = desk.select_audit_log(params, order=order, keyset=keyset)
    actions = [r[0] for r in desk.select_audit_events()]
    more = len(rows) > limit
    items = [dict(x) for x in rows[:limit]]
    last = items[-1] if items else None
    return {"items": items, "has_more": more, "actions": actions,
            "next_cursor": ({"at": last["occurred_at"].isoformat(), "id": str(last["id"])} if more and last else None)}


def event_detail(desk: PostgresPlatformAuditDesk, event_id: UUID) -> dict:
    """One event, the events of the same correlation, what still exists of its school / author / object; secrets masked."""
    row = desk.select_audit_events_2({"id": str(event_id)})
    if not row:
        raise NotFound("Événement introuvable")
    related = []
    if row["correlation_id"]:
        related = [dict(r) for r in desk.select_audit_events_3({"c": row["correlation_id"], "id": str(event_id)})]
    ctx = desk.select_schools({"sid": str(row["school_id"]) if row["school_id"] else None,
                               "aid": str(row["actor_user_id"]) if row["actor_user_id"] else None,
                               "eid": str(row["entity_id"]) if row["entity_id"] else None})
    out = dict(row)
    out["related"] = related
    out["context"] = dict(ctx)
    out["old_json"], out["new_json"] = redact(out["old_json"]), redact(out["new_json"])
    out.pop("idempotency_key", None)  # internal replay key: not useful to a reader
    return out
