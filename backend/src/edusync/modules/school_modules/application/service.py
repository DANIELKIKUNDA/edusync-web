"""The modules of a school: what it has, what it is given at its creation, and the platform's switch."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.school_modules.domain.catalog import (
    NOT_TAKEN_REASON, V1_MODULES, V1_REASON_AT_CREATION, ModuleRuleError, bundle, check_activation, check_withdrawal, clean_reason, formula, modules_at_creation, reason_at_creation,
)
from edusync.modules.school_modules.ports.modules import ModuleRegister
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound


@dataclass(slots=True)
class GiveModules:
    register: ModuleRegister

    def at_creation(self, school_id: UUID, *, finance: bool = True, pedagogy: bool = False, parents: bool = False) -> None:
        """A new school: the socle, then what it took (Finance, Pédagogie or both, and the parents' portal). What it did not take is recorded too."""
        given, not_taken = modules_at_creation(finance=finance, pedagogy=pedagogy, parents=parents)
        for code in given:
            self.register.give(school_id, code, reason_at_creation(code))
        for code in not_taken:
            self.register.record_not_taken(school_id, code, NOT_TAKEN_REASON)

    def v1(self, school_id: UUID, *, reason: str = V1_REASON_AT_CREATION) -> int:
        """Give a school the V1 modules it lacks. Returns how many were added."""
        return sum(self.register.give(school_id, code, reason) for code in V1_MODULES)


@dataclass(slots=True)
class SchoolModulesQueries:
    register: ModuleRegister

    def school(self, school_id: UUID) -> dict[str, Any]:
        found = self.register.school(school_id)
        if found is None:
            raise NotFound("École introuvable")
        return dict(found)

    def formula(self, school_id: UUID) -> str:
        return formula(self.register.active_codes(school_id))

    def modules(self, school_id: UUID) -> list[dict[str, Any]]:
        """Every catalogue module with its state for this school."""
        latest = {r["module_code"]: r for r in self.register.latest(school_id)}
        return [_line(code, m, latest.get(code)) for code, m in self.register.catalogue().items() if m["status"] != "RETIRED"]


def _line(code: str, module: dict[str, Any], entry) -> dict[str, Any]:
    day = lambda key: entry[key].isoformat() if entry and entry[key] else None
    return {"code": code, "label": module["label"], "description": module["description"], "catalogue_status": module["status"],
            "dependencies": module["dependencies"], "active": bool(entry and entry["status"] == "ACTIVE"),
            "source": entry["source"] if entry else None, "entitlement_status": entry["status"] if entry else None,
            "since": day("starts_at"), "until": day("ends_at"), "reason": entry["reason"] if entry else None,
            "through_subscription": bool(entry and entry["subscription_id"])}


@dataclass(slots=True)
class SwitchModuleHandler:
    """The platform opens or closes one module of one school, with a reason and a trace."""
    register: ModuleRegister
    audit: AuditRepository
    actor: ActorContext

    def switch(self, school_id: UUID, code: str, reason: str, *, on: bool) -> dict[str, Any]:
        reason = clean_reason(reason)
        reads = SchoolModulesQueries(self.register)
        school, catalogue, active = reads.school(school_id), self.register.catalogue(), self.register.active_codes(school_id)
        if on:
            check_activation(code, known=set(catalogue), active=active, dependencies=catalogue.get(code, {}).get("dependencies", []), school_status=school["status"])
            entry_id = self._open(school_id, code, reason)
        else:
            check_withdrawal(code, known=set(catalogue), active=active, dependents={c: m["dependencies"] for c, m in catalogue.items()})
            entry_id = self._close(school_id, code, reason)
        a = self.actor
        self.audit.append(AuditRecord(action="SCHOOL_MODULE_ACTIVATED" if on else "SCHOOL_MODULE_WITHDRAWN", entity_type="SchoolModule", entity_id=entry_id,
                                      actor_user_id=a.user_id, school_id=school_id, source=a.source, reason=reason, old_data={"module": code, "active": not on},
                                      new_data={"module": code, "active": on}, correlation_id=a.correlation_id, idempotency_key=a.idempotency_key))
        return {"school_id": str(school_id), "module": code, "active": on, "modules": reads.modules(school_id)}

    def _open(self, school_id: UUID, code: str, reason: str) -> UUID:
        entry_id = self.register.open(school_id, code, reason)
        for other in bundle(code)[1:]:                       # the finance brings back its recovery and its reports
            self.register.give(school_id, other, reason)
        return entry_id

    def _close(self, school_id: UUID, code: str, reason: str) -> UUID:
        entry = self.register.close(school_id, code, reason)
        if entry is None:
            raise LookupError("Module non actif")
        if entry["subscription_id"] is not None:             # raised inside the transaction: nothing is changed
            raise ModuleRuleError("Ce module vient de l’abonnement de l’école : modifiez l’abonnement.")
        for other in bundle(code)[1:]:
            self.register.close(school_id, other, reason)
        return entry["id"]
