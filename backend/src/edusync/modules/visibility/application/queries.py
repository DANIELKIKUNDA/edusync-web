"""Read side of « Qui voit quoi dans mon école »: the policy screen, « Ma classe » and the « in order » view."""
from __future__ import annotations

from uuid import UUID

from edusync.adapters.postgres_visibility import PostgresVisibilityDesk
from edusync.adapters.postgres_visibility_read_model import PostgresVisibilityReadModel
from edusync.modules.visibility.application import access
from edusync.modules.visibility.domain import policy as vp
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused

MANAGE = "access.roles.manage"


def policy_view(conn, actor: ActorContext) -> dict:
    chosen = PostgresVisibilityReadModel(conn).chosen_levels(actor.school_id)
    return {"audiences": [{"code": a, "label": vp.LABELS[a], "level": chosen.get(a, vp.UNCHOSEN[a]), "chosen": a in chosen,
                           "max": vp.MAX_LEVEL[a]} for a in vp.AUDIENCES],
            "levels": [{"level": k, "label": v} for k, v in vp.LEVELS.items()],
            "templates": [{"code": k, "levels": v} for k, v in vp.TEMPLATES.items()],
            "can_manage": MANAGE in actor.permissions}


def my_classes(conn, actor: ActorContext) -> list[dict]:
    """The titular's own classes, counted with the SAME rules as « Effectifs ». No money here."""
    from edusync.adapters.postgres_effectifs import PostgresEffectifsRepository
    ids = PostgresVisibilityReadModel(conn).titular_classes(actor.school_id, actor.membership_id)
    if not ids:
        return []
    year = PostgresVisibilityDesk(conn).select_academic_years({"s": str(actor.school_id)})
    if year is None:
        return []
    rows = PostgresVisibilityDesk(conn).select_base({"sid": str(actor.school_id), "yid": str(year), "ids": ids},
                                                    repo=PostgresEffectifsRepository(conn))
    return [{**dict(r), "class_id": str(r["class_id"])} for r in rows]


def standing_classes(conn, actor: ActorContext) -> list[dict]:
    allowed = access.standing_classes(conn, actor.school_id, actor.user_id, actor.membership_id)
    if not allowed:
        return []
    rows = PostgresVisibilityDesk(conn).select_school_classes({"s": str(actor.school_id), "ids": list(allowed)})
    return [{"class_id": str(r["id"]), "label": r["label"], "section_label": r["section_label"], "level": allowed[str(r["id"])]}
            for r in rows]


def standing(conn, actor: ActorContext, *, class_id: UUID, column: str | None, cumulative: bool, year_id: UUID | None,
             currency: str) -> dict:
    """Who is in order in a class, cut to the level the school opened to this person."""
    from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository
    from edusync.modules.finance_recovery.domain.followup import class_followup, default_column, fee_groups
    level = access.standing_classes(conn, actor.school_id, actor.user_id, actor.membership_id).get(str(class_id), 0)
    if level <= 0:
        raise Refused("Votre école n'a pas ouvert la situation des paiements de cette classe pour vous.", 403)
    repo = PostgresFinanceRecoveryRepository(conn)
    year = repo.year(actor.school_id, year_id)
    if not year:
        raise Refused("Année scolaire introuvable")
    register = repo.class_register(actor.school_id, year["id"], class_id, currency)
    if not register:
        raise NotFound("Classe introuvable")
    col = column or default_column(register)
    fees = [{"key": g["key"], "label": g["label"], "periods": [{"key": p["key"], "label": p["label"]} for p in g["periods"]]}
            for g in fee_groups(register["columns"])]
    if not col:
        return {"class_label": register["class_label"], "level": level, "fees": fees, "data": None}
    try:
        data = vp.standing_view(class_followup(register, col, cumulative), level)
    except LookupError as e:
        raise NotFound(str(e)) from e
    return {"class_label": register["class_label"], "level": level, "fees": fees, "data": data}
