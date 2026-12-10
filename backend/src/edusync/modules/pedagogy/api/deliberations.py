"""Deliberations of the end of the year (V2, owner 2026-11-27, préfet des études).

GET  /pedagogy/deliberations/criteria?class_id       the criteria in force for the class (class > level > school > default)
PUT  /pedagogy/deliberations/criteria                the conseil de classe fixes them (school / level: the direction; class:
                                                     the titular too)
GET  /pedagogy/deliberations/preview?class_id        round 1, side-effect free: what would change, pupil by pupil, with counts
POST /pedagogy/deliberations/apply                   round 1 validated: the moved marks are written (origin DELIBERATION), the
                                                     decisions kept; a pupil may be left out of the adjustments, a decision
                                                     changed with a motive
POST /pedagogy/deliberations/{id}/cancel             the marks before come back (only while the second round is not applied)
GET  /pedagogy/deliberations/repechage?class_id      after round 1: the pupils sent to the repêchage, course by course, in %
PUT  /pedagogy/deliberations/repechage               a % given by the teacher of the course (or the titular, the direction)
GET  /pedagogy/deliberations/repechage/mine          the teacher's repêchages still to give (his courses, every class)
GET  /pedagogy/deliberations/second?class_id         round 2, side-effect free: « a réussi / a échoué » (law: < 50 % = échec)
POST /pedagogy/deliberations/second/apply            round 2 validated (a decision may be changed with a motive)
Readers: the direction and the titular (results.class_data). The marks before are kept; nothing is deleted."""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from edusync.adapters.charge_balance import still_owed
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.proclamations import SQL_SECTION, _direction_of
from edusync.modules.pedagogy.api.calendar import active_year
from edusync.modules.pedagogy.api.results import class_data, load_class
from edusync.modules.pedagogy.domain import deliberation as dl
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — délibérations"])
DECISIONS = {"REUSSITE": "Réussite", "REPECHAGE": "Repêchage", "RATTRAPAGE": "Rattrapage", "ECHEC": "Échec", "NON_DELIBERE": "Non délibéré"}
# pupils of the class with fees overdue (owner 2026-11-28: the financial rule only needs « has debts », no amount is shown)
SQL_DEBTORS = ("""SELECT DISTINCT e.student_id FROM finance_charges fc JOIN enrollments e ON e.id=fc.enrollment_id
    WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND fc.school_id=e.school_id AND fc.status='ACTIVE' AND coalesce(fc.due_date, CURRENT_DATE)<=CURRENT_DATE AND """
               + still_owed("fc") + " > 0")
SQL_CRITERIA = """SELECT scope,scope_key,deliberate_from,success,light_margin,max_light,financial_courses,updated_at FROM pedagogy_deliberation_criteria
    WHERE school_id=:s AND academic_year_id=:y AND ((scope='SCHOOL' AND scope_key='') OR (scope='LEVEL' AND scope_key=:lvl)
      OR (scope='CLASS' AND scope_key=:c))"""
SQL_SAVE_CRITERIA = """INSERT INTO pedagogy_deliberation_criteria(school_id,academic_year_id,scope,scope_key,deliberate_from,success,light_margin,max_light,
      financial_courses,updated_by)
    VALUES(:s,:y,:scope,:key,:f,:sc,:lm,:ml,:fc,:m)
    ON CONFLICT (school_id,academic_year_id,scope,scope_key) DO UPDATE SET deliberate_from=EXCLUDED.deliberate_from, success=EXCLUDED.success,
      light_margin=EXCLUDED.light_margin, max_light=EXCLUDED.max_light, financial_courses=EXCLUDED.financial_courses,
      updated_by=EXCLUDED.updated_by, updated_at=now()"""
SQL_ACTIVE = """SELECT * FROM pedagogy_deliberations WHERE school_id=:s AND class_id=:c AND status='APPLIED' ORDER BY round"""
SQL_ONE = """SELECT * FROM pedagogy_deliberations WHERE school_id=:s AND id=:i"""
SQL_CELLS = """SELECT student_id,course_code,period_code,status,value,max_value FROM pedagogy_grades
    WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""
SQL_UPSERT = """INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
    VALUES(:s,:y,:c,:st,:k,:p,:status,:v,:mx,:m)
    ON CONFLICT (class_id,student_id,course_code,period_code) DO UPDATE
      SET status=EXCLUDED.status, value=EXCLUDED.value, max_value=EXCLUDED.max_value, entered_by=EXCLUDED.entered_by, entered_at=now(),
          version=pedagogy_grades.version+1
    RETURNING id"""
SQL_HISTORY = """INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
    VALUES(:s,:g,:os,:ov,:ns,:nv,:m,'DELIBERATION')"""
SQL_INSERT = """INSERT INTO pedagogy_deliberations(school_id,academic_year_id,class_id,round,criteria,proposals,previous,applied_by,applied_by_name)
    VALUES(:s,:y,:c,:r,CAST(:crit AS jsonb),CAST(:props AS jsonb),CAST(:prev AS jsonb),:m,:who) RETURNING id,applied_at"""
SQL_REP_MARKS = """SELECT student_id,course_code,percent,entered_at FROM pedagogy_repechage_marks WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""
SQL_REP_SAVE = """INSERT INTO pedagogy_repechage_marks(school_id,academic_year_id,class_id,student_id,course_code,percent,entered_by)
    VALUES(:s,:y,:c,:st,:k,:pc,:m)
    ON CONFLICT (class_id,student_id,course_code) DO UPDATE SET percent=EXCLUDED.percent, entered_by=EXCLUDED.entered_by,
      entered_at=now(), version=pedagogy_repechage_marks.version+1"""
SQL_MY_COURSES = """SELECT course_code FROM pedagogy_teaching_assignments WHERE school_id=:s AND class_id=:c AND membership_id=:m"""
SQL_MY_REPECHAGES = """SELECT d.class_id, c.label AS class_label, d.proposals, a.course_code
    FROM pedagogy_deliberations d JOIN school_classes c ON c.id=d.class_id
    JOIN pedagogy_teaching_assignments a ON a.class_id=d.class_id AND a.membership_id=:m
    WHERE d.school_id=:s AND d.academic_year_id=:y AND d.round=1 AND d.status='APPLIED'
      AND NOT EXISTS (SELECT 1 FROM pedagogy_deliberations d2 WHERE d2.class_id=d.class_id AND d2.round=2 AND d2.status='APPLIED')"""
ENTER = "pedagogy.grades.enter"
SQL_CANCEL = """UPDATE pedagogy_deliberations SET status='CANCELLED',cancelled_by=:m,cancelled_at=now() WHERE id=:i AND school_id=:s AND status='APPLIED'"""


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def level_of(ref_class: str, cycle: str | None) -> tuple[str, str]:
    """(« HUMANITE-2 », « 2e des humanités »): the level of an official class — every class of the same year of a cycle."""
    n = int(re.match(r"\d+", ref_class or "0").group(0) or 0) if re.match(r"\d+", ref_class or "") else 0
    cycle = cycle or ""
    rank = "1re" if n == 1 else f"{n}e"
    label = {"EB": f"{rank} EB", "HUMANITE": f"{rank} des humanités", "PRIMAIRE": f"{rank} primaire"}.get(cycle, f"{rank} {cycle.lower()}")
    return f"{cycle}-{n}", label


def repechage_allowed(ref_class: str, cycle: str | None) -> bool:
    """Owner: the repêchage exists from the 7e EB to the 3e des humanités — never in 4e, nor at the primary."""
    n = int(re.match(r"\d+", ref_class).group(0)) if re.match(r"\d+", ref_class or "") else 0
    return cycle == "EB" or (cycle == "HUMANITE" and 1 <= n <= 3)


def _criteria(conn, actor: ActorContext, year_id, class_id, level: str) -> tuple[dl.Criteria, str, list[dict]]:
    rows = [dict(r) for r in conn.execute(text(SQL_CRITERIA), {"s": str(actor.school_id), "y": str(year_id), "lvl": level, "c": str(class_id)}).mappings()]
    chosen = next((r for scope in ("CLASS", "LEVEL", "SCHOOL") for r in rows if r["scope"] == scope), None)
    if chosen is None:
        return dl.Criteria(), "DEFAULT", rows
    return dl.Criteria(float(chosen["deliberate_from"]), float(chosen["success"]), float(chosen["light_margin"]), chosen["max_light"],
                       financial_courses=int(chosen["financial_courses"] or 0)), chosen["scope"], rows


def _context(conn, actor: ActorContext, class_id) -> dict:
    data = class_data(conn, actor, class_id)
    cls = data["class"]
    if (cls["cycle"] or "") == "MATERNELLE":
        raise HTTPException(409, "Pas de délibération en maternelle.")
    level, label = level_of(cls["ref_class_code"] or "", cls["cycle"])
    crit, source, rows = _criteria(conn, actor, data["year"]["id"], class_id, level)
    crit = dl.Criteria(crit.deliberate_from, crit.success, crit.light_margin, crit.max_light, repechage_allowed(cls["ref_class_code"] or "", cls["cycle"]),
                       crit.financial_courses)
    debtors = {str(r[0]) for r in conn.execute(text(SQL_DEBTORS), {"s": str(actor.school_id), "c": str(class_id), "y": str(data["year"]["id"])})}
    section = conn.execute(text(SQL_SECTION), {"c": str(class_id)}).scalar_one_or_none()
    return {"data": data, "level": level, "level_label": label, "criteria": crit, "source": source, "rows": rows, "section": section,
            "can_apply": bool(cls["is_titular"]) or _direction_of(actor, section), "direction": _direction_of(actor, section), "debtors": debtors}


def _criteria_out(ctx: dict) -> dict:
    c = ctx["criteria"]
    return {"deliberate_from": c.deliberate_from, "success": c.success, "light_margin": c.light_margin, "max_light": c.max_light,
            "financial_courses": c.financial_courses, "repechage": c.repechage, "source": ctx["source"], "level": ctx["level"],
            "level_label": ctx["level_label"]}


def _proposals(ctx: dict) -> list[dl.Proposal]:
    d = ctx["data"]
    return dl.deliberate(d["lines"], d["class"]["structure"] or "SEMESTRIEL", d["pupils"], d["marks"], ctx["criteria"], ctx["debtors"])


def _out(p: dl.Proposal, labels: dict[str, str]) -> dict:
    return {"student_id": p.student_id, "name": p.name, "percent_before": p.percent_before, "percent_after": p.percent_after,
            "decision": p.decision, "decision_label": DECISIONS[p.decision], "repechage": p.repechage, "rattrapage": p.rattrapage,
            "financial": p.financial,
            "moves": [{**asdict(m), "course_label": labels.get(m.course_code, m.course_code)} for m in p.moves]}


def _summary(props: list[dict]) -> dict:
    count = lambda k: sum(1 for p in props if p["decision"] == k)
    return {"pupils": len(props), "reussite": count("REUSSITE"), "repechage": count("REPECHAGE"), "rattrapage": count("RATTRAPAGE"),
            "echec": count("ECHEC"), "non_delibere": count("NON_DELIBERE"), "financial": sum(1 for p in props if p.get("financial")),
            "releves": sum(1 for p in props if any(m["reason"] == "RELEVEMENT" for m in p["moves"])),
            "perequations": sum(1 for p in props if any(m["reason"] == "PEREQUATION" for m in p["moves"]))}


class CriteriaIn(BaseModel):
    class_id: UUID
    scope: str = Field(pattern="^(SCHOOL|LEVEL|CLASS)$")
    deliberate_from: float = Field(ge=0, le=100)
    success: float = Field(ge=0, le=100)
    light_margin: float = Field(ge=0, le=50)
    max_light: int | None = Field(default=None, ge=0, le=30)
    financial_courses: int = Field(default=0, ge=0, le=3)


@router.get("/deliberations/criteria")
def get_criteria(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        ctx = _context(conn, actor, class_id)
    return {**_criteria_out(ctx), "can_edit_class": ctx["can_apply"], "can_edit_school": ctx["direction"]}


@router.put("/deliberations/criteria")
def put_criteria(body: CriteriaIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    if body.deliberate_from > body.success:
        raise HTTPException(422, "Le seuil de délibération ne peut pas dépasser le seuil de réussite.")
    with _tx(services, actor) as conn:
        ctx = _context(conn, actor, body.class_id)
        if body.scope == "CLASS" and not ctx["can_apply"] or body.scope != "CLASS" and not ctx["direction"]:
            raise HTTPException(403, "Les critères de l’école ou d’un niveau sont encodés par la direction ; ceux d’une classe aussi par son titulaire.")
        key = {"SCHOOL": "", "LEVEL": ctx["level"], "CLASS": str(body.class_id)}[body.scope]
        conn.execute(text(SQL_SAVE_CRITERIA), {"s": str(actor.school_id), "y": str(ctx["data"]["year"]["id"]), "scope": body.scope, "key": key,
                                               "f": body.deliberate_from, "sc": body.success, "lm": body.light_margin, "ml": body.max_light,
                                               "fc": body.financial_courses,
                                               "m": str(actor.membership_id)})
        ctx = _context(conn, actor, body.class_id)
    return _criteria_out(ctx)


@router.get("/deliberations/preview")
def preview(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
            _module: ActorContext = Depends(require_pedagogy)):
    """Side-effect free (owner: « on décide ensemble »): what the first deliberation would change."""
    with _tx(services, actor) as conn:
        ctx = _context(conn, actor, class_id)
        active = [dict(r) for r in conn.execute(text(SQL_ACTIVE), {"s": str(actor.school_id), "c": str(class_id)}).mappings()]
    labels = {line.course_code: line.label for line in ctx["data"]["lines"]}
    courses = [line.label for line in ctx["data"]["lines"] if line.calculable]      # for a repêchage chosen by the conseil
    applied = next((a for a in active if a["round"] == 1), None)
    if applied:
        props = applied["proposals"]
        return {"class": {"id": str(class_id), "label": ctx["data"]["class"]["label"]}, "criteria": applied["criteria"], "can_apply": ctx["can_apply"],
                "applied": {"id": str(applied["id"]), "at": applied["applied_at"].isoformat(), "by": applied["applied_by_name"] or "",
                            "second_round": any(a["round"] == 2 for a in active)},
                "summary": _summary(props), "pupils": props, "courses": courses}
    props = [_out(p, labels) for p in _proposals(ctx)]
    return {"class": {"id": str(class_id), "label": ctx["data"]["class"]["label"]}, "criteria": _criteria_out(ctx), "can_apply": ctx["can_apply"],
            "applied": None, "summary": _summary(props), "pupils": props, "courses": courses}


class Override(BaseModel):
    student_id: UUID
    decision: str = Field(pattern="^(REUSSITE|REPECHAGE|RATTRAPAGE|ECHEC)$")
    repechage: list[str] = Field(default_factory=list, max_length=20)
    motive: str = Field(min_length=5, max_length=500)


class ApplyIn(BaseModel):
    class_id: UUID
    exclude: list[UUID] = Field(default_factory=list, max_length=400)       # left out of the automatic adjustments
    overrides: list[Override] = Field(default_factory=list, max_length=400)


@router.post("/deliberations/apply")
def apply(body: ApplyIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
          _module: ActorContext = Depends(require_pedagogy)):
    from edusync.modules.access.api.router import _user_cards
    with _tx(services, actor) as conn:
        ctx = _context(conn, actor, body.class_id)
        if not ctx["can_apply"]:
            raise HTTPException(403, "Le titulaire de la classe (ou la direction de la section) encode la délibération.")
        if any(a["round"] == 1 for a in conn.execute(text(SQL_ACTIVE), {"s": str(actor.school_id), "c": str(body.class_id)}).mappings()):
            raise HTTPException(409, "La première délibération de cette classe est déjà validée : annulez-la d’abord pour la refaire.")
        d = ctx["data"]
        labels = {line.course_code: line.label for line in d["lines"]}
        excluded = {str(x) for x in body.exclude}
        props = _proposals(ctx)
        if excluded:                                                       # left out: no adjustment, decided on his own marks
            structure = d["class"]["structure"] or "SEMESTRIEL"
            for p in props:
                if p.student_id in excluded and p.moves:
                    light, deep = dl.failures(d["lines"], structure, d["marks"].get(p.student_id, {}), ctx["criteria"])
                    left = [line.label for line in light + deep]
                    passed = (p.percent_before or 0) >= ctx["criteria"].success
                    p.moves, p.marks, p.percent_after = [], {}, p.percent_before
                    if ctx["criteria"].repechage and left:
                        p.decision, p.repechage = "REPECHAGE", left
                    else:
                        p.decision, p.repechage = ("REUSSITE" if passed else "ECHEC"), []
        out = {p.student_id: _out(p, labels) for p in props}
        counted = {line.label for line in d["lines"] if line.calculable}         # a repêchage only in a course that counts
        for o in body.overrides:
            row = out.get(str(o.student_id))
            if row is None:
                raise HTTPException(422, "Un élève de la liste n’est pas dans cette classe")
            courses = [c for c in (o.repechage or row["repechage"]) if c in counted] if o.decision == "REPECHAGE" else []
            if o.decision == "REPECHAGE" and (not ctx["criteria"].repechage or not courses):
                raise HTTPException(422, "Pas de repêchage dans cette classe." if not ctx["criteria"].repechage
                                    else "Choisissez au moins un cours de repêchage pour " + row["name"] + ".")
            row.update({"decision": o.decision, "decision_label": DECISIONS[o.decision], "motive": " ".join(o.motive.split()), "repechage": courses})
        params = {"s": str(actor.school_id), "c": str(body.class_id), "y": str(d["year"]["id"])}
        now = {(str(r["student_id"]), r["course_code"], r["period_code"]): dict(r) for r in conn.execute(text(SQL_CELLS), params).mappings()}
        maxima = {line.course_code: line.maxima for line in d["lines"]}
        previous = []
        for p in props:
            touched = {(m.course_code, m.period) for m in p.moves}
            for code, period in sorted(touched):
                old = now.get((p.student_id, code, period))
                value = p.marks[code][period]
                previous.append({"student_id": p.student_id, "course_code": code, "period_code": period,
                                 "status": old["status"] if old else None, "value": old["value"] if old else None,
                                 "max_value": old["max_value"] if old else maxima[code][period]})
                gid = conn.execute(text(SQL_UPSERT), {**params, "st": p.student_id, "k": code, "p": period, "status": "NOTE", "v": value,
                                                      "mx": maxima[code][period], "m": str(actor.membership_id)}).scalar_one()
                conn.execute(text(SQL_HISTORY), {"s": str(actor.school_id), "g": str(gid), "os": old["status"] if old else None,
                                                 "ov": old["value"] if old else None, "ns": "NOTE", "nv": value, "m": str(actor.membership_id)})
        who = _user_cards(services, {str(actor.user_id)}).get(str(actor.user_id), {}).get("full_name", "")
        rows = list(out.values())
        row = conn.execute(text(SQL_INSERT), {**params, "r": 1, "crit": json.dumps(_criteria_out(ctx)), "props": json.dumps(rows, ensure_ascii=False),
                                              "prev": json.dumps(previous), "m": str(actor.membership_id), "who": who or None}).mappings().one()
    return {"id": str(row["id"]), "applied_at": row["applied_at"].isoformat(), "summary": _summary(rows), "pupils": rows}


@router.post("/deliberations/{deliberation_id}/cancel")
def cancel(deliberation_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
           _module: ActorContext = Depends(require_pedagogy)):
    """The first deliberation undone: every mark it moved comes back (a mark that did not exist is emptied, never deleted)."""
    with _tx(services, actor) as conn:
        row = conn.execute(text(SQL_ONE), {"s": str(actor.school_id), "i": str(deliberation_id)}).mappings().first()
        if row is None:
            raise HTTPException(404, "Délibération introuvable")
        ctx = _context(conn, actor, row["class_id"])
        if not ctx["can_apply"]:
            raise HTTPException(403, "Le titulaire de la classe (ou la direction de la section) annule la délibération.")
        if row["round"] == 1 and any(a["round"] == 2 for a in conn.execute(text(SQL_ACTIVE), {"s": str(actor.school_id), "c": str(row["class_id"])}).mappings()):
            raise HTTPException(409, "Annulez d’abord la deuxième délibération.")
        params = {"s": str(actor.school_id), "c": str(row["class_id"]), "y": str(row["academic_year_id"])}
        now = {(str(r["student_id"]), r["course_code"], r["period_code"]): dict(r) for r in conn.execute(text(SQL_CELLS), params).mappings()}
        for back in row["previous"]:
            cur = now.get((back["student_id"], back["course_code"], back["period_code"]))
            if cur and (cur["status"], cur["value"]) == (back["status"], back["value"]):
                continue
            gid = conn.execute(text(SQL_UPSERT), {**params, "st": back["student_id"], "k": back["course_code"], "p": back["period_code"],
                                                  "status": back["status"], "v": back["value"], "mx": back["max_value"],
                                                  "m": str(actor.membership_id)}).scalar_one()
            conn.execute(text(SQL_HISTORY), {"s": str(actor.school_id), "g": str(gid), "os": cur["status"] if cur else None,
                                             "ov": cur["value"] if cur else None, "ns": back["status"], "nv": back["value"], "m": str(actor.membership_id)})
        if conn.execute(text(SQL_CANCEL), {"m": str(actor.membership_id), "i": str(deliberation_id), "s": str(actor.school_id)}).rowcount != 1:
            raise HTTPException(409, "Cette délibération est déjà annulée.")
    return {"id": str(deliberation_id), "status": "CANCELLED"}


# ---------------------------------------------------------------------------------------------------------------------
# The repêchage and the second deliberation (owner 2026-11-27/28)

def _rep_context(conn, actor: ActorContext, class_id) -> dict:
    """Round 1 of the class, the % given, and what the reader may do: the direction and the titular see and give every
    course; a teacher sees and gives only the courses he teaches in the class."""
    year = active_year(conn, actor)
    data = load_class(conn, actor.school_id, year, class_id, actor.membership_id)
    section = conn.execute(text(SQL_SECTION), {"c": str(class_id)}).scalar_one_or_none()
    full = bool(data["class"]["is_titular"]) or _direction_of(actor, section)
    mine = set()
    if ENTER in actor.permissions:
        mine = {r[0] for r in conn.execute(text(SQL_MY_COURSES), {"s": str(actor.school_id), "c": str(class_id), "m": str(actor.membership_id)})}
    if not (full or mine):
        raise HTTPException(403, "Seuls l’enseignant du cours, le titulaire et la direction encodent le repêchage")
    active = {a["round"]: dict(a) for a in conn.execute(text(SQL_ACTIVE), {"s": str(actor.school_id), "c": str(class_id)}).mappings()}
    params = {"s": str(actor.school_id), "c": str(class_id), "y": str(year["id"])}
    percents = {(str(r["student_id"]), r["course_code"]): r["percent"] for r in conn.execute(text(SQL_REP_MARKS), params).mappings()}
    code_of = {line.label: line.course_code for line in data["lines"]}
    return {"year": year, "data": data, "full": full, "mine": mine, "first": active.get(1), "second": active.get(2), "percents": percents,
            "code_of": code_of, "params": params}


def _second_out(rc: dict) -> dict:
    cls = {"id": str(rc["data"]["class"]["id"]), "label": rc["data"]["class"]["label"]}
    first = rc["first"]
    if not first:
        return {"class": cls, "first": None, "pupils": [], "applied": None, "can_apply": rc["full"],
                "summary": {"pupils": 0, "reussi": 0, "echoue": 0, "attente": 0, "missing": 0}}
    pupils = []
    for s in dl.second_round(first["proposals"], rc["percents"], rc["code_of"]):
        courses = [{**c, "can_enter": rc["full"] or c["code"] in rc["mine"]} for c in s.courses]
        if not rc["full"]:
            courses = [c for c in courses if c["can_enter"]]             # a teacher sees only his courses' pupils
            if not courses:
                continue
        pupils.append({**asdict(s), "courses": courses})
    second = rc["second"]
    applied = None
    if second:                                                            # what was validated is what stays
        applied = {"id": str(second["id"]), "at": second["applied_at"].isoformat(), "by": second["applied_by_name"] or ""}
        kept = {p["student_id"]: p for p in second["proposals"]}
        for p in pupils:
            k = kept.get(p["student_id"])
            if k:
                p.update({"decision": k["decision"], "motive": k.get("motive")})
    count = lambda k: sum(1 for p in pupils if p["decision"] == k)
    return {"class": cls, "first": {"id": str(first["id"])}, "pupils": pupils, "applied": applied, "can_apply": rc["full"],
            "summary": {"pupils": len(pupils), "reussi": count("A_REUSSI"), "echoue": count("A_ECHOUE"), "attente": count("EN_ATTENTE"),
                        "missing": sum(1 for p in pupils for c in p["courses"] if c["percent"] is None)}}


@router.get("/deliberations/repechage")
def repechage_sheet(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                    _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        rc = _rep_context(conn, actor, class_id)
    return _second_out(rc)


class RepechageIn(BaseModel):
    class_id: UUID
    student_id: UUID
    course_code: str = Field(min_length=1, max_length=96)
    percent: int | None = Field(default=None, ge=0, le=100)


@router.put("/deliberations/repechage")
def put_repechage(body: RepechageIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                  _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        rc = _rep_context(conn, actor, body.class_id)
        if not rc["first"]:
            raise HTTPException(409, "La première délibération de cette classe n’est pas encore validée.")
        if rc["second"]:
            raise HTTPException(409, "La deuxième délibération est validée : annulez-la pour changer un repêchage.")
        if not (rc["full"] or body.course_code in rc["mine"]):
            raise HTTPException(403, "Seul l’enseignant de ce cours (ou le titulaire, la direction) encode ce repêchage")
        sent = next((p for p in rc["first"]["proposals"] if p["student_id"] == str(body.student_id) and p.get("decision") == "REPECHAGE"), None)
        if sent is None or body.course_code not in {rc["code_of"].get(label, label) for label in sent.get("repechage", [])}:
            raise HTTPException(422, "Cet élève n’a pas de repêchage dans ce cours")
        conn.execute(text(SQL_REP_SAVE), {**rc["params"], "st": str(body.student_id), "k": body.course_code, "pc": body.percent,
                                           "m": str(actor.membership_id)})
        rc = _rep_context(conn, actor, body.class_id)
    return _second_out(rc)


@router.get("/deliberations/repechage/mine")
def my_repechages(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                  _module: ActorContext = Depends(require_pedagogy)):
    """The teacher's to-do: his courses with pupils at the repêchage, and how many % are still to give."""
    with _tx(services, actor) as conn:
        year = active_year(conn, actor)
        rows = [dict(r) for r in conn.execute(text(SQL_MY_REPECHAGES), {"s": str(actor.school_id), "y": str(year["id"]),
                                                                         "m": str(actor.membership_id)}).mappings()]
        out = []
        for r in rows:
            data = load_class(conn, actor.school_id, year, r["class_id"], actor.membership_id)
            label = next((line.label for line in data["lines"] if line.course_code == r["course_code"]), None)
            pupils = [p["student_id"] for p in r["proposals"] if p.get("decision") == "REPECHAGE" and label in p.get("repechage", [])]
            if not pupils:
                continue
            marks = conn.execute(text(SQL_REP_MARKS), {"s": str(actor.school_id), "c": str(r["class_id"]), "y": str(year["id"])}).mappings()
            given = {str(x["student_id"]) for x in marks if x["course_code"] == r["course_code"] and x["percent"] is not None}
            out.append({"class_id": str(r["class_id"]), "class_label": r["class_label"], "course_code": r["course_code"], "course_label": label,
                        "pupils": len(pupils), "missing": sum(1 for s in pupils if s not in given)})
    return {"items": sorted(out, key=lambda x: (x["class_label"], x["course_label"] or ""))}


@router.get("/deliberations/second")
def second_preview(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                   _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        rc = _rep_context(conn, actor, class_id)
    if not rc["full"]:
        raise HTTPException(403, "La deuxième délibération est encodée par le titulaire ou la direction")
    return _second_out(rc)


class SecondOverride(BaseModel):
    student_id: UUID
    decision: str = Field(pattern="^(A_REUSSI|A_ECHOUE)$")
    motive: str = Field(min_length=5, max_length=500)


class SecondIn(BaseModel):
    class_id: UUID
    overrides: list[SecondOverride] = Field(default_factory=list, max_length=400)


@router.post("/deliberations/second/apply")
def second_apply(body: SecondIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    from edusync.modules.access.api.router import _user_cards
    with _tx(services, actor) as conn:
        rc = _rep_context(conn, actor, body.class_id)
        if not rc["full"]:
            raise HTTPException(403, "La deuxième délibération est validée par le titulaire ou la direction")
        if not rc["first"]:
            raise HTTPException(409, "La première délibération de cette classe n’est pas encore validée.")
        if rc["second"]:
            raise HTTPException(409, "La deuxième délibération de cette classe est déjà validée : annulez-la d’abord pour la refaire.")
        rows = {p["student_id"]: p for p in _second_out(rc)["pupils"]}
        for o in body.overrides:
            row = rows.get(str(o.student_id))
            if row is None:
                raise HTTPException(422, "Un élève de la liste n’est pas au repêchage dans cette classe")
            row.update({"decision": o.decision, "motive": " ".join(o.motive.split())})
        waiting = [p["name"] for p in rows.values() if p["decision"] == "EN_ATTENTE"]
        if waiting:
            raise HTTPException(409, "Des pourcentages de repêchage manquent encore : " + ", ".join(waiting[:5]) + ("…" if len(waiting) > 5 else ""))
        who = _user_cards(services, {str(actor.user_id)}).get(str(actor.user_id), {}).get("full_name", "")
        kept = []
        for p in rows.values():
            item = {k: p[k] for k in ("student_id", "name", "courses", "financial", "decision", "failed")}
            if p.get("motive"):
                item["motive"] = p["motive"]
            kept.append(item)
        conn.execute(text(SQL_INSERT), {**rc["params"], "r": 2, "crit": json.dumps({"repechage_pass": dl.REPECHAGE_PASS}),
                                         "props": json.dumps(kept, ensure_ascii=False), "prev": "[]", "m": str(actor.membership_id), "who": who or None})
        rc = _rep_context(conn, actor, body.class_id)
    return _second_out(rc)
