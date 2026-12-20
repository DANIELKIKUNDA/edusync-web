"""Enrollment dossiers: keep the form, grant a waiver, enroll when the cashier collects, or cancel."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping
from uuid import UUID

from edusync.modules.schooling.domain import dossiers as rules
from edusync.modules.schooling.ports.admission import Dossiers, SchoolingTrail


@dataclass(slots=True)
class DossierQueries:
    dossiers: Dossiers

    def listed(self, status: str) -> list[dict[str, Any]]:
        return [rules.shown(d) for d in self.dossiers.listed(status)]

    def get(self, dossier_id: UUID, *, lock: bool = False) -> dict[str, Any]:
        dossier = self.dossiers.get(dossier_id, lock=lock)
        if not dossier:
            raise LookupError("Dossier d’inscription introuvable")
        return dossier


@dataclass(slots=True)
class DossierCommands:
    dossiers: Dossiers
    trail: SchoolingTrail

    def _pending(self, dossier_id: UUID, expected_version: int, *refusal: str) -> dict[str, Any]:
        dossier = DossierQueries(self.dossiers).get(dossier_id, lock=True)
        rules.require_pending(dossier, expected_version, *refusal)
        return dossier

    def create(self, form: Mapping[str, Any], user_id: UUID) -> dict[str, Any]:
        year = self.dossiers.active_year()
        if not year:
            raise ValueError("Aucune année scolaire active")
        kept, requested = rules.without_payment_nor_waivers(form, user_id)
        dossier = self.dossiers.add(year["id"], rules.label_of(form), len(form["children"]), kept, requested)
        self.trail("ENROLLMENT_DOSSIER_CREATED", "EnrollmentDossier", dossier["id"], {"label": dossier["label"], "children": len(form["children"])})
        if requested:
            self.dossiers.ask_the_direction(dossier, [rules.child_name(form, w["index"]) for w in requested])
        return rules.shown(dossier)

    def decide_waiver(self, dossier_id: UUID, expected_version: int, index: int, reason: str | None, by: UUID, at: str) -> dict[str, Any]:
        """Direction waiver of the enrollment conditions for one child of a pending dossier (reason, author, date)."""
        dossier = self._pending(dossier_id, expected_version)
        after = self.dossiers.set_waivers(dossier_id, rules.waivers_with(dossier, index, reason, by, at))
        self.trail("ENROLLMENT_CONDITION_WAIVER" if reason else "ENROLLMENT_CONDITION_WAIVER_REMOVED", "EnrollmentDossier", dossier_id,
                   {"index": index, "reason": reason}, reason)
        return rules.shown(after)

    def complete(self, dossier_id: UUID, expected_version: int, enroll: Callable[[dict[str, Any], dict[int, dict[str, Any]]], dict[str, Any]]) -> dict[str, Any]:
        """Collect the conditions and enroll the dossier's children in ONE transaction (all or nothing)."""
        dossier = self._pending(dossier_id, expected_version, "Ce dossier n’est plus en attente : il a déjà été inscrit ou annulé")
        payload = enroll(dossier["payload"], rules.approved_waivers(dossier))
        self.dossiers.complete(dossier_id, payload["family_id"])
        payload["dossier_id"] = str(dossier_id)
        self.trail("FAMILY_ENROLLMENT_COMPLETED", "Family", UUID(payload["family_id"]), payload)
        return payload

    def cancel(self, dossier_id: UUID, expected_version: int, reason: str) -> dict[str, Any]:
        self._pending(dossier_id, expected_version)
        after = self.dossiers.cancel(dossier_id, reason.strip())
        self.trail("ENROLLMENT_DOSSIER_CANCELLED", "EnrollmentDossier", dossier_id, {"reason": reason}, reason)
        return rules.shown(after)
