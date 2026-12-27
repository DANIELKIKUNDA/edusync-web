"""Conduct facts — the conduct is COMPUTED (owner 2026-11-22: « rendre ça automatique »). V2 lot 3b.

GET  /pedagogy/conduct/classes                    the classes the member may report on (taught, titular, or his scope)
GET  /pedagogy/conduct/class/{class_id}[?period]  pupils with their computed conduct, mention, facts, « à suivre »
POST /pedagogy/conduct/facts                      report a fact in 3 taps (Idempotency-Key: offline replay safe)
POST /pedagogy/conduct/facts/{id}/cancel          the author the same day, or the discipline director (motif)
POST /pedagogy/conduct/adjust                     exceptional adjustment by the discipline director (motif)
A fact belongs to the simple period of its day (exam session → the period before); a closed period is frozen.
2026-12-25: the roll call gives the lates and the unjustified absences by itself (attendance/domain/conduct.py).
A serious fact alerts at once the members who manage conduct (bell + notification).
"""
from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field

from edusync.adapters.postgres_attendance_conduct import PostgresCallsForConduct
from edusync.adapters.postgres_conduct import PostgresConductDesk
from edusync.adapters.postgres_idempotency import PostgresIdempotencyRepository
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.attendance.application.conduct import ConductFromCalls
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.pedagogy.domain.results import DEPARTED
from edusync.modules.pedagogy.api.calendar import active_year, period_states
from edusync.modules.pedagogy.domain import conduct as cd
from edusync.modules.pedagogy.domain.grades import conduct_period
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext
from edusync.shared.application.idempotency import IdempotentExecutor
from edusync.shared.domain.concurrency import IdempotencyConflict, IdempotencyInProgress
from edusync.shared.infrastructure.realtime import note_inbox_changed

router = APIRouter(tags=["Pédagogie (V2) — conduite"])
REPORT, MANAGE = "pedagogy.conduct.report", "pedagogy.conduct.manage"
SIMPLE = ("P1", "P2", "P3", "P4", "P5", "P6")


class FactIn(BaseModel):
    class_id: UUID
    student_id: UUID
    rule_code: str = Field(min_length=2, max_length=32)
    note: str | None = Field(default=None, max_length=300)


class CancelIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


class AdjustIn(BaseModel):
    class_id: UUID
    student_id: UUID
    period: str = Field(min_length=2, max_length=2)
    points: int = Field(ge=-100, le=100)
    reason: str = Field(min_length=5, max_length=300)


def _need(actor: ActorContext, capability: str) -> None:
    try:
        actor.require(capability)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _sections(actor: ActorContext, capability: str) -> set[str] | None:
    scopes = actor.scopes_for(capability)
    if not scopes or any(t == "SCHOOL" for t, _ in scopes):
        return None
    return {str(v).upper() for t, v in scopes if t == "SECTION" and v}


def _scale(conn, actor: ActorContext) -> tuple[dict[str, cd.Rule], dict]:
    desk = PostgresConductDesk(conn)
    rows = desk.rules(actor.school_id)
    rules = {r["code"]: cd.Rule(r["code"], r["label"], r["points"], r["grave"]) for r in rows} or {r.code: r for r in cd.DEFAULT_RULES}
    s = desk.settings(actor.school_id)
    return rules, dict(s) if s else dict(cd.DEFAULT_SETTINGS)


def _manages(actor: ActorContext, section_code: str) -> bool:
    if MANAGE not in actor.permissions:
        return False
    secs = _sections(actor, MANAGE)
    return secs is None or section_code.upper() in secs


def _class(conn, actor: ActorContext, class_id: UUID) -> dict:
    """The class (active year) if the member may report on it: he teaches it, is its titular, or holds the right on its
    section (directors)."""
    year = active_year(conn, actor)
    desk = PostgresConductDesk(conn)
    c = desk.class_of_year(actor.school_id, class_id, year["id"])
    if c is None:
        raise HTTPException(404, "Classe introuvable")
    _need(actor, REPORT)
    own = desk.teaches_or_titular(class_id, actor.membership_id)
    secs = _sections(actor, REPORT)
    is_teacher_only = "pedagogy.teaching.own.read" in actor.permissions and not ({"pedagogy.grades.read", MANAGE} & set(actor.permissions))
    in_scope = not is_teacher_only and (secs is None or str(c["section_code"]).upper() in secs)
    if not (own or in_scope):
        raise HTTPException(404, "Classe introuvable dans votre périmètre")
    if not c["structure"]:
        raise HTTPException(409, "Reliez d’abord cette classe à sa classe officielle (onglet Classes).")
    return {**dict(c), "year": year}


def _current_period(conn, actor: ActorContext, cls: dict, day: date) -> tuple[str, dict]:
    periods = period_states(conn, actor, cls["year"], cls["structure"])
    if not periods:
        raise HTTPException(409, "Le calendrier pédagogique n’est pas encore enregistré : aucune période en cours.")
    code = conduct_period(list(periods.values()), day)
    if code is None:
        raise HTTPException(409, "Aucune période en cours à cette date (vérifiez le calendrier).")
    return code, periods


def _pupils(conn, actor: ActorContext, cls: dict, *, with_departed: bool = False) -> list[dict]:
    """Pupils present in the class; a pupil who left (abandon, transfer) is no longer reported on (his facts stay)."""
    rows = PostgresConductDesk(conn).pupils(actor.school_id, cls["id"], cls["year"]["id"])
    return [{"student_id": str(r["id"]), "name": " ".join(x for x in (r["last_name"], r["middle_name"], r["first_name"]) if x),
             "suspended": r["status"] == "SUSPENDED"}
            for r in rows if with_departed or r["status"] not in DEPARTED]


def _conducts(conn, actor: ActorContext, cls: dict, period: str, student_id: str | None = None) -> dict[str, dict]:
    _, settings = _scale(conn, actor)
    facts: dict[str, list] = {}
    desk = PostgresConductDesk(conn)
    for f in desk.facts(actor.school_id, cls["year"]["id"], period, student_id):
        facts.setdefault(str(f["student_id"]), []).append(f)
    called: dict[str, list] = {}
    periods = period_states(conn, actor, cls["year"], cls["structure"])
    for f in ConductFromCalls(PostgresCallsForConduct(conn, actor), periods, date.today()).open_facts(str(cls["id"])):
        if f["period"] == period:
            called.setdefault(f["student_id"], []).append(f)
    adjust = desk.adjustments(actor.school_id, cls["year"]["id"], period)
    out = {}
    for sid in ({student_id} if student_id else {p["student_id"] for p in _pupils(conn, actor, cls)}):
        mine, calls = facts.get(sid, []), called.get(sid, [])
        result = cd.compute([{"code": f["rule_code"], "points": f["points"]} for f in mine] + [{"code": f["code"], "points": f["points"]} for f in calls], adjustment=adjust.get(sid, 0), **settings)
        today = date.today()
        out[sid] = {**result, "adjustment": adjust.get(sid, 0),
                    "recent": [{"id": f"appel-{f['day']}-{f['code']}", "label": f["label"], "points": f["points"], "grave": False, "note": None,
                                "occurred_on": f["day"].isoformat(), "can_cancel": False, "from_call": True} for f in calls[:10]] + [{"id": str(f["id"]), "label": f["rule_label"], "points": f["points"], "grave": f["grave"], "note": f["note"],
                                "occurred_on": f["occurred_on"].isoformat(),
                                "from_call": f["origin"] == "ATTENDANCE", "can_cancel": (str(f["reported_by"]) == str(actor.membership_id) and f["reported_at"].date() == today) or _manages(actor, cls["section_code"])}
                               for f in mine[:10]]}
    return out


@router.get("/conduct/classes")
def conduct_classes(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                    _module: ActorContext = Depends(require_pedagogy)):
    _need(actor, REPORT)
    with _tx(services, actor) as conn:
        year = active_year(conn, actor)
        rows = PostgresConductDesk(conn).classes(actor.school_id, year["id"], actor.membership_id)
    secs = _sections(actor, REPORT)
    teacher_only = "pedagogy.teaching.own.read" in actor.permissions and not ({"pedagogy.grades.read", MANAGE} & set(actor.permissions))
    items = [{"class_id": str(r["id"]), "label": r["label"], "section_label": r["section_label"], "titular": r["titular"], "teaches": r["teaches"]}
             for r in rows if r["teaches"] or r["titular"] or (not teacher_only and (secs is None or str(r["section_code"]).upper() in secs))]
    items.sort(key=lambda i: (not i["titular"], not i["teaches"]))          # his own classes first
    return {"items": items}


@router.get("/conduct/class/{class_id}")
def conduct_class(class_id: UUID, period: str | None = Query(default=None, max_length=2), actor: ActorContext = Depends(require_school_actor),
                  services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        cls = _class(conn, actor, class_id)
        try:
            current, periods = _current_period(conn, actor, cls, date.today())
        except HTTPException:
            current, periods = None, period_states(conn, actor, cls["year"], cls["structure"])
        chosen = (period or current or "").upper()
        if chosen not in SIMPLE:
            raise HTTPException(409, "Aucune période en cours : le calendrier pédagogique doit être enregistré et validé.")
        rules, settings = _scale(conn, actor)
        conducts = _conducts(conn, actor, cls, chosen)
        pupils = [{**p, **conducts[p["student_id"]]} for p in _pupils(conn, actor, cls)]
        manages = _manages(actor, cls["section_code"])
    return {"class": {"id": str(cls["id"]), "label": cls["label"]}, "period": {"code": chosen, "label": periods.get(chosen, {}).get("label", chosen),
            "current": chosen == current, "closed": bool(periods.get(chosen, {}).get("closed"))},
            "periods": [{"code": c, "label": p["label"]} for c, p in periods.items() if c in SIMPLE],
            "rules": [{"code": r.code, "label": r.label, "points": r.points, "grave": r.grave} for r in rules.values() if manages or not r.grave],
            "settings": settings, "can_manage": manages, "pupils": pupils,
            "summary": {"pupils": len(pupils), "to_follow": sum(1 for p in pupils if p["to_follow"]), "facts": sum(p["facts"] for p in pupils)}}


def _alert(conn, actor: ActorContext, cls: dict, pupil_name: str, rule: cd.Rule) -> None:
    """A serious fact: the members who manage conduct are told at once (bell rings after the commit)."""
    desk = PostgresConductDesk(conn)
    for user_id in desk.managers(actor.school_id, MANAGE, actor.membership_id):
        desk.notify(actor.school_id, user_id, title=f"Fait grave : {rule.label}"[:180],
                    body=f"{pupil_name} ({cls['label']}) : {rule.label} ({rule.points} points)."[:2000])
        note_inbox_changed(user_id, actor.school_id)


@router.post("/conduct/facts", status_code=201)
def report_fact(body: FactIn, response: Response, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                _module: ActorContext = Depends(require_pedagogy)):
    key = (idempotency_key or "").strip() or f"fact-{uuid4()}"
    try:
        with _tx(services, actor) as conn:
            idem = IdempotentExecutor(PostgresIdempotencyRepository(conn))

            def action():
                cls = _class(conn, actor, body.class_id)
                rules, _ = _scale(conn, actor)
                rule = rules.get(body.rule_code.strip().upper())
                if rule is None:
                    raise HTTPException(404, "Fait inconnu du barème de l’école")
                if rule.grave and not _manages(actor, cls["section_code"]):
                    raise HTTPException(403, "Fait grave : seuls le directeur de discipline et le préfet le signalent.")
                pupil = next((p for p in _pupils(conn, actor, cls) if p["student_id"] == str(body.student_id)), None)
                if pupil is None:
                    gone = any(p["student_id"] == str(body.student_id) for p in _pupils(conn, actor, cls, with_departed=True))
                    raise HTTPException(409 if gone else 404, "Élève parti (abandon ou transfert) : plus de fait à signaler." if gone else "Élève absent de cette classe")
                period, periods = _current_period(conn, actor, cls, date.today())
                if periods[period]["closed"]:
                    raise HTTPException(409, "Période clôturée : la conduite est figée.")
                fid = PostgresConductDesk(conn).record_fact(school_id=actor.school_id, year_id=cls["year"]["id"], class_id=cls["id"],
                                                            student_id=body.student_id, period=period, rule=rule,
                                                            note=(body.note or "").strip() or None, membership_id=actor.membership_id)
                if rule.grave:
                    _alert(conn, actor, cls, pupil["name"], rule)
                conduct = _conducts(conn, actor, cls, period, str(body.student_id))[str(body.student_id)]
                return 201, {"fact_id": str(fid), "period": period, "student_id": str(body.student_id), "name": pupil["name"], **conduct}

            result = idem.execute(scope_key=str(actor.school_id), idempotency_key=key, operation="PEDAGOGY_CONDUCT_FACT",
                                  payload=body.model_dump(mode="json"), school_id=str(actor.school_id), actor_user_id=str(actor.user_id), action=action)
        response.status_code = result.status_code
        response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
        return result.body
    except (IdempotencyConflict, IdempotencyInProgress) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/conduct/facts/{fact_id}/cancel")
def cancel_fact(fact_id: UUID, body: CancelIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        desk = PostgresConductDesk(conn)
        f = desk.locked_fact(actor.school_id, fact_id)
        if f is None:
            raise HTTPException(404, "Fait introuvable")
        cls = _class(conn, actor, f["class_id"])
        if f["cancelled_at"]:
            return {"cancelled": True}
        own_today = str(f["reported_by"]) == str(actor.membership_id) and f["reported_at"].date() == date.today()
        if not (own_today or _manages(actor, cls["section_code"])):
            raise HTTPException(403, "Seul l’auteur (le jour même) ou le directeur de discipline annule un fait.")
        if period_states(conn, actor, cls["year"], cls["structure"]).get(f["period_code"], {}).get("closed"):
            raise HTTPException(409, "Période clôturée : la conduite est figée.")
        desk.cancel_fact(fact_id, membership_id=actor.membership_id, reason=" ".join(body.reason.split()))
        PostgresAuditRepository(conn).append(AuditRecord(action="PEDAGOGY_CONDUCT_FACT_CANCELLED", entity_type="PedagogyConductFact", entity_id=fact_id,
            actor_user_id=actor.user_id, school_id=actor.school_id, source=actor.source, reason=body.reason, old_data={"fact": f["rule_label"], "points": f["points"]},
            new_data=None, correlation_id=uuid4()))
        conduct = _conducts(conn, actor, cls, f["period_code"], str(f["student_id"]))[str(f["student_id"])]
    return {"cancelled": True, "student_id": str(f["student_id"]), **conduct}


@router.get("/conduct/week")
def conduct_week(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    """Home of the discipline director (owner, 2026-12-12): the facts of the last 7 days in his sections, the serious ones,
    and the classes with the most facts. Nothing when the person does not manage conduct."""
    if MANAGE not in actor.permissions:
        return {"manages": False}
    with _tx(services, actor) as conn:
        rows = PostgresConductDesk(conn).week_by_class(actor.school_id)
    mine = [r for r in rows if _manages(actor, r["section_code"])]
    return {"manages": True, "facts": sum(r["facts"] for r in mine), "grave": sum(r["grave"] for r in mine),
            "pupils": sum(r["pupils"] for r in mine),
            "classes": [{"class_id": str(r["id"]), "label": r["label"], "facts": r["facts"], "grave": r["grave"]} for r in mine[:5]]}


@router.post("/conduct/adjust")
def adjust(body: AdjustIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
           _module: ActorContext = Depends(require_pedagogy)):
    period = body.period.strip().upper()
    if period not in SIMPLE or body.points == 0:
        raise HTTPException(422, "Période P1 à P6 et points différents de 0")
    with _tx(services, actor) as conn:
        cls = _class(conn, actor, body.class_id)
        if not _manages(actor, cls["section_code"]):
            raise HTTPException(403, "Seul le directeur de discipline ajuste une conduite.")
        if str(body.student_id) not in {p["student_id"] for p in _pupils(conn, actor, cls)}:
            raise HTTPException(404, "Élève absent de cette classe")
        if period_states(conn, actor, cls["year"], cls["structure"]).get(period, {}).get("closed"):
            raise HTTPException(409, "Période clôturée : la conduite est figée.")
        PostgresConductDesk(conn).record_adjustment(school_id=actor.school_id, year_id=cls["year"]["id"], student_id=body.student_id, period=period,
                                                    points=body.points, reason=" ".join(body.reason.split()), membership_id=actor.membership_id)
        PostgresAuditRepository(conn).append(AuditRecord(action="PEDAGOGY_CONDUCT_ADJUSTED", entity_type="PedagogyConduct", entity_id=body.student_id,
            actor_user_id=actor.user_id, school_id=actor.school_id, source=actor.source, reason=body.reason, old_data=None,
            new_data={"period": period, "points": body.points}, correlation_id=uuid4()))
        conduct = _conducts(conn, actor, cls, period, str(body.student_id))[str(body.student_id)]
    return {"student_id": str(body.student_id), **conduct}


# ------------------------------------------------------------------------------------------------ lot 3c: group report
class BatchIn(BaseModel):
    class_id: UUID
    student_ids: list[UUID] = Field(min_length=1, max_length=80)
    rule_code: str = Field(min_length=2, max_length=32)


@router.post("/conduct/facts/batch", status_code=201)
def report_batch(body: BatchIn, response: Response, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                 actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    """« Toute la rangée bavarde » : one fact for several pupils in one tap (same checks as one fact; all or nothing)."""
    key = (idempotency_key or "").strip() or f"batch-{uuid4()}"
    ids = list(dict.fromkeys(str(s) for s in body.student_ids))
    try:
        with _tx(services, actor) as conn:
            idem = IdempotentExecutor(PostgresIdempotencyRepository(conn))

            def action():
                cls = _class(conn, actor, body.class_id)
                rules, _ = _scale(conn, actor)
                rule = rules.get(body.rule_code.strip().upper())
                if rule is None:
                    raise HTTPException(404, "Fait inconnu du barème de l’école")
                if rule.grave and not _manages(actor, cls["section_code"]):
                    raise HTTPException(403, "Fait grave : seuls le directeur de discipline et le préfet le signalent.")
                present = {p["student_id"]: p for p in _pupils(conn, actor, cls)}
                unknown = [s for s in ids if s not in present]
                if unknown:
                    raise HTTPException(409, f"{len(unknown)} élève(s) ne sont plus dans la classe : rien n’a été enregistré.")
                period, periods = _current_period(conn, actor, cls, date.today())
                if periods[period]["closed"]:
                    raise HTTPException(409, "Période clôturée : la conduite est figée.")
                desk = PostgresConductDesk(conn)
                for sid in ids:
                    desk.record_fact(school_id=actor.school_id, year_id=cls["year"]["id"], class_id=cls["id"], student_id=sid, period=period,
                                     rule=rule, note=None, membership_id=actor.membership_id)
                if rule.grave:
                    _alert(conn, actor, cls, ", ".join(present[s]["name"] for s in ids)[:300], rule)
                conducts = _conducts(conn, actor, cls, period)
                return 201, {"period": period, "rule": rule.label, "count": len(ids),
                             "pupils": [{"student_id": s, "name": present[s]["name"], **conducts[s]} for s in ids]}

            result = idem.execute(scope_key=str(actor.school_id), idempotency_key=key, operation="PEDAGOGY_CONDUCT_BATCH",
                                  payload={**body.model_dump(mode="json"), "student_ids": ids}, school_id=str(actor.school_id),
                                  actor_user_id=str(actor.user_id), action=action)
        response.status_code = result.status_code
        response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
        return result.body
    except (IdempotencyConflict, IdempotencyInProgress) as exc:
        raise HTTPException(409, str(exc)) from exc
