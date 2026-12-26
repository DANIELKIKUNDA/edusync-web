"""Read side of « Qui voit quoi dans mon école »: the policy screen, « Ma classe » and the « in order » view."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.finance_recovery.domain.followup import class_followup, default_column, fee_groups
from edusync.modules.visibility.application.access import PersonalAccess
from edusync.modules.visibility.domain import policy as vp
from edusync.modules.visibility.ports.visibility import ClassReader, PaymentRegister, VisibilityReader
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused

MANAGE = "access.roles.manage"


@dataclass(slots=True)
class PolicyQueries:
    reads: VisibilityReader

    def view(self, actor: ActorContext) -> dict[str, Any]:
        chosen = self.reads.chosen_levels(actor.school_id)
        return {"audiences": [{"code": a, "label": vp.LABELS[a], "level": chosen.get(a, vp.UNCHOSEN[a]), "chosen": a in chosen,
                               "max": vp.MAX_LEVEL[a]} for a in vp.AUDIENCES],
                "levels": [{"level": k, "label": v} for k, v in vp.LEVELS.items()],
                "templates": [{"code": k, "levels": v} for k, v in vp.TEMPLATES.items()],
                "can_manage": MANAGE in actor.permissions}


@dataclass(slots=True)
class MyClassesQueries:
    reads: VisibilityReader
    classes: ClassReader

    def mine(self, actor: ActorContext) -> list[dict[str, Any]]:
        """The titular's own classes, counted with the SAME rules as « Effectifs ». No money here."""
        ids = self.reads.titular_classes(actor.school_id, actor.membership_id)
        return [{**r, "class_id": str(r["class_id"])} for r in self.classes.headcounts(actor.school_id, ids)] if ids else []


@dataclass(slots=True)
class StandingQueries:
    """Who is in order, cut to the level the school opened to this person."""
    access: PersonalAccess
    classes: ClassReader
    payments: PaymentRegister

    def _levels(self, actor: ActorContext) -> dict[str, int]:
        return self.access.standing_classes(actor.school_id, actor.user_id, actor.membership_id)

    def followed_classes(self, actor: ActorContext) -> list[dict[str, Any]]:
        allowed = self._levels(actor)
        if not allowed:
            return []
        return [{"class_id": str(r["id"]), "label": r["label"], "section_label": r["section_label"], "level": allowed[str(r["id"])]}
                for r in self.classes.names(actor.school_id, list(allowed))]

    def of_class(self, actor: ActorContext, *, class_id: UUID, column: str | None, cumulative: bool, year_id: UUID | None, currency: str) -> dict[str, Any]:
        level = self._levels(actor).get(str(class_id), 0)
        if level <= 0:
            raise Refused("Votre école n'a pas ouvert la situation des paiements de cette classe pour vous.", 403)
        year = self.payments.year(actor.school_id, year_id)
        if not year:
            raise Refused("Année scolaire introuvable")
        register = self.payments.class_register(actor.school_id, year["id"], class_id, currency)
        if not register:
            raise NotFound("Classe introuvable")
        fees = [{"key": g["key"], "label": g["label"], "periods": [{"key": p["key"], "label": p["label"]} for p in g["periods"]]}
                for g in fee_groups(register["columns"])]
        shown = {"class_label": register["class_label"], "level": level, "fees": fees, "data": None}
        col = column or default_column(register)
        if not col:
            return shown
        try:
            return {**shown, "data": vp.standing_view(class_followup(register, col, cumulative), level)}
        except LookupError as e:
            raise NotFound(str(e)) from e
