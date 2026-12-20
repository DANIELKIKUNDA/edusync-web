"""Enrollment dossiers « en attente de paiement » (2026-11-06): the form is kept, nobody is enrolled yet."""
from __future__ import annotations

from typing import Any, Mapping

from edusync.shared.domain.concurrency import OptimisticConcurrencyError

SHOWN = ("id", "status", "label", "children_count", "totals", "waivers", "created_at", "completed_at", "family_id", "cancel_reason", "version", "payload")


def shown(dossier: Mapping[str, Any]) -> dict[str, Any]:
    return {k: dossier[k] for k in SHOWN}


def label_of(form: Mapping[str, Any]) -> str:
    if form.get("primary_guardian"):
        return f"Foyer de {form['primary_guardian']['full_name']}"[:200]
    c = form["children"][0]
    return (f"Foyer {c.get('last_name') or ''} {c.get('middle_name') or ''}".strip() if c.get("last_name") else "Réinscription")[:200]


def without_payment_nor_waivers(form: Mapping[str, Any], user_id: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(form kept, waivers requested): a waiver written in the form is only a request, the direction grants it."""
    requested = [{"index": i, "reason": c.get("condition_waiver"), "requested_by": str(user_id), "status": "REQUESTED"}
                 for i, c in enumerate(form["children"]) if c.get("condition_waiver")]
    return {**form, "payment": None, "children": [{**c, "condition_waiver": None} for c in form["children"]]}, requested


def child_name(form: Mapping[str, Any], index: int) -> str:
    c = form["children"][index]
    return " ".join(x for x in (c.get("last_name"), c.get("first_name")) if x) or f"enfant {index + 1}"


def require_pending(dossier: Mapping[str, Any], expected_version: int, refusal: str = "Ce dossier n’est plus en attente") -> None:
    if dossier["status"] != "PENDING":
        raise ValueError(refusal)
    if dossier["version"] != expected_version:
        raise OptimisticConcurrencyError("Dossier modifié par une autre session ; rechargez")


def approved_waivers(dossier: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    return {int(w["index"]): w for w in (dossier.get("waivers") or []) if w.get("status") == "APPROVED"}


def waivers_with(dossier: Mapping[str, Any], index: int, reason: str | None, by: Any, at: str) -> list[dict[str, Any]]:
    """The waivers after the direction's decision for one child; no reason removes the waiver."""
    if index >= dossier["children_count"]:
        raise ValueError("Enfant introuvable dans ce dossier")
    waivers = [w for w in (dossier["waivers"] or []) if int(w["index"]) != index]
    if reason:
        waivers.append({"index": index, "reason": reason.strip(), "status": "APPROVED", "by": str(by), "at": at})
    return sorted(waivers, key=lambda w: int(w["index"]))
