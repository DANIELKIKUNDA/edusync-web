"""Grade entry (V2 lot 3b, owner 2026-11-22). Parent project: only the teacher of the course enters its grades; the préfet
and the directors follow and read (no entry) and steer through the calendar (close / reopen a period).

GET  /pedagogy/grades/sheet?class_id&course_code[&period]   the class list for one course and period, with the marks
PUT  /pedagogy/grades/cell                                  one mark (what was typed: « 14 », « a », empty) —
                                                            saved at once; a replay of the same value changes nothing;
                                                            a different value over a newer version → 409 (no silent overwrite)
POST /pedagogy/grades/paste                                 a pasted column fills the EMPTY cells in class order
GET  /pedagogy/grades/progress                              follow-up for the directors: marks entered per class and course
"""
from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text

from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.pedagogy.api.calendar import active_year, period_states
from edusync.modules.pedagogy.domain import grades as gd
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — cotes"])
ENTER, READ = "pedagogy.grades.enter", "pedagogy.grades.read"
ENROLLED = ("VALIDATED", "COMPLETED")
DEPARTED = ("ABANDON", "TRANSFERRED")
LEFT_WORD = {"ABANDON": "Abandon", "TRANSFERRED": "Transféré"}
PERIOD_COLUMNS = "l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3"


class CellIn(BaseModel):
    class_id: UUID
    course_code: str = Field(min_length=2, max_length=96)
    period: str = Field(min_length=2, max_length=4)
    student_id: UUID
    input: str = Field(default="", max_length=12)
    expected_version: int | None = None          # the version the teacher saw; None = the cell was empty for him
    source: str = Field(default="WEB", pattern="^(WEB|OFFLINE)$")


class PasteIn(BaseModel):
    class_id: UUID
    course_code: str = Field(min_length=2, max_length=96)
    period: str = Field(min_length=2, max_length=4)
    text: str = Field(min_length=1, max_length=20000)


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _sections(actor: ActorContext, capability: str) -> set[str] | None:
    scopes = actor.scopes_for(capability)
    if not scopes or any(t == "SCHOOL" for t, _ in scopes):
        return None
    return {str(v).upper() for t, v in scopes if t == "SECTION" and v}


def _context(conn, actor: ActorContext, class_id: UUID, course: str) -> dict:
    """Class of the active year + its programme line for the course + who may enter / read."""
    year = active_year(conn, actor)
    c = conn.execute(text("""SELECT c.id,c.label,s.code AS section_code,rc.structure,l.ref_class_code,
          (SELECT p.id FROM pedagogy_programmes p WHERE p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id
             AND p.ref_class_code=l.ref_class_code AND p.status='VALIDATED') AS programme_id
        FROM school_classes c JOIN school_sections s ON s.id=c.section_id
        LEFT JOIN pedagogy_class_links l ON l.class_id=c.id LEFT JOIN ref_classes rc ON rc.code=l.ref_class_code
        WHERE c.id=:c AND c.school_id=:s AND c.academic_year_id=:y"""), {"c": str(class_id), "s": str(actor.school_id), "y": str(year["id"])}).mappings().first()
    if c is None:
        raise HTTPException(404, "Classe introuvable")
    if not c["programme_id"]:
        raise HTTPException(409, "Le programme de cette classe n’est pas encore en service.")
    line = conn.execute(text("SELECT l.course_code,k.label,l.has_exam," + PERIOD_COLUMNS + """ FROM pedagogy_programme_lines l
        JOIN ref_courses k ON k.code=l.course_code WHERE l.programme_id=:p AND l.course_code=:k AND l.taught"""),
        {"p": str(c["programme_id"]), "k": course}).mappings().first()
    if line is None:
        raise HTTPException(404, "Ce cours n’est pas au programme de cette classe")
    teaches = conn.execute(text("SELECT 1 FROM pedagogy_teaching_assignments WHERE class_id=:c AND course_code=:k AND membership_id=:m"),
                           {"c": str(class_id), "k": course, "m": str(actor.membership_id)}).first() is not None
    can_enter = ENTER in actor.permissions and teaches
    titular = ENTER in actor.permissions and conn.execute(text("SELECT 1 FROM pedagogy_class_titulars WHERE class_id=:c AND membership_id=:m"),
                                                          {"c": str(class_id), "m": str(actor.membership_id)}).first() is not None
    secs = _sections(actor, READ)
    can_read = can_enter or titular or (READ in actor.permissions and (secs is None or str(c["section_code"]).upper() in secs))
    if not can_read:
        raise HTTPException(403, "Seul l’enseignant de ce cours, ou la direction, consulte ces cotes")
    periods = period_states(conn, actor, year, c["structure"])
    maxima = {code: int(line[col]) for code, col in gd.COLUMN_OF.items()}
    return {"year": year, "class": dict(c), "line": dict(line), "maxima": maxima, "periods": periods, "can_enter": can_enter, "titular": titular}


def _arrivals(conn, actor: ActorContext, ctx: dict) -> dict[str, object]:
    """When each pupil of the class was enrolled (a late pupil owes the marks of the periods ended before)."""
    return {str(r[0]): r[1] for r in conn.execute(text("""SELECT student_id,enrolled_on FROM enrollments
        WHERE school_id=:s AND class_id=:c AND academic_year_id=:y AND status IN ('VALIDATED','COMPLETED')"""),
        {"s": str(actor.school_id), "c": str(ctx["class"]["id"]), "y": str(ctx["year"]["id"])})}


SQL_MARKED = """SELECT DISTINCT g.student_id FROM pedagogy_grades g WHERE g.school_id=:s AND g.class_id=:c AND g.period_code=:p
    AND g.status='NOTE' AND NOT EXISTS (SELECT 1 FROM pedagogy_grade_history h WHERE h.grade_id=g.id AND h.source='RATTRAPAGE')"""


def _marked(conn, actor: ActorContext, ctx: dict, period: str) -> set[str]:
    """Pupils with at least one mark of this period in the class (whatever the course) — a catch-up mark proves nothing."""
    return {str(r[0]) for r in conn.execute(text(SQL_MARKED), {"s": str(actor.school_id), "c": str(ctx["class"]["id"]), "p": period})}


def _late(ctx: dict, period: str, enrolled_on, marked: bool) -> bool:
    """Arrived after the period: enrolled after its last day AND not a single mark of it in any course — a school whose
    pupils were registered in EduSync during the year (enrollment date = day of the import) is never taken for late."""
    ends = ctx["periods"].get(period, {}).get("ends_on")
    return bool(ends and enrolled_on and enrolled_on > ends and not marked)


def _catch_up_cell(ctx: dict, period: str, current: dict | None, late: bool) -> bool:
    """Owner 2026-11-26: a period closed for the class stays closed, but a MISSING mark of a pupil (never given, or « a »)
    can still be given — automatically, no request to the direction. The course teacher gives it; the titular too when the
    pupil arrived after the period (the marks of his former school, decision 4)."""
    missing = current is None or current.get("status") != "NOTE"
    return missing and (ctx["can_enter"] or (ctx["titular"] and late))


def _pupils(conn, actor: ActorContext, ctx: dict) -> list[dict]:
    """Pupils of the class in register order. A pupil who left (abandon, transfer) stays at the END, read-only with his
    departure date and his marks kept — he is no longer marked, counted nor in the pasted order; a suspended pupil is
    still in the class (flagged)."""
    rows = conn.execute(text("""SELECT st.id,st.last_name,st.middle_name,st.first_name,st.status,
          (SELECT max(ev.effective_date) FROM student_status_events ev WHERE ev.school_id=st.school_id AND ev.student_id=st.id
             AND ev.event_type IN ('ABANDON','TRANSFER')) AS left_on
        FROM enrollments e JOIN students st ON st.id=e.student_id
        WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y AND e.status IN ('VALIDATED','COMPLETED')
        ORDER BY (st.status IN ('ABANDON','TRANSFERRED')), st.last_name, st.middle_name NULLS FIRST, st.first_name"""),
        {"s": str(actor.school_id), "c": str(ctx["class"]["id"]), "y": str(ctx["year"]["id"])}).mappings()
    return [{"student_id": str(r["id"]), "name": " ".join(x for x in (r["last_name"], r["middle_name"], r["first_name"]) if x),
             "pupil_status": r["status"], "departed": r["status"] in DEPARTED,
             "left_on": r["left_on"].isoformat() if r["left_on"] and r["status"] in DEPARTED else None} for r in rows]


def _marks(conn, actor: ActorContext, ctx: dict, period: str) -> dict[str, dict]:
    rows = conn.execute(text("""SELECT id,student_id,status,value,version FROM pedagogy_grades
        WHERE school_id=:s AND class_id=:c AND course_code=:k AND period_code=:p"""),
        {"s": str(actor.school_id), "c": str(ctx["class"]["id"]), "k": ctx["line"]["course_code"], "p": period}).mappings()
    return {str(r["student_id"]): dict(r) for r in rows}


def _period(ctx: dict, wanted: str | None) -> str:
    """Asked period, else the one going on today, else the most recent still open, else the first one with points —
    the teacher lands on the column he is filling, never on an old one."""
    usable = [code for code in gd.COLUMN_OF if ctx["maxima"][code] > 0 and (ctx["line"]["has_exam"] or not code.startswith("EX"))]
    if wanted:
        if wanted not in usable:
            raise HTTPException(404, "Pas de cote pour cette période dans le programme")
        return wanted
    ongoing = [c for c in usable if ctx["periods"].get(c, {}).get("state") == "ONGOING"]
    open_ = [c for c in usable if ctx["periods"].get(c, {}).get("allowed")]
    return (ongoing or open_[-1:] or usable or ["P1"])[0]


def _sheet(conn, actor: ActorContext, ctx: dict, period: str) -> dict:
    marks = _marks(conn, actor, ctx, period)
    maximum = ctx["maxima"][period]
    state = ctx["periods"].get(period, {"state": "DRAFT", "allowed": False, "label": period})
    closed = state["state"] == "CLOSED"
    # 11/12/2026 (robot): « Arrivé après la période » is told on every sheet of a period over, not only once it is closed —
    # otherwise the teacher sees an empty cell without knowing why. Who may give the mark does not change (catch_up below).
    arrivals = _arrivals(conn, actor, ctx)
    marked = _marked(conn, actor, ctx, period)
    pupils = []
    for p in _pupils(conn, actor, ctx):
        m = marks.get(p["student_id"])
        value = m["value"] if m else None
        late = _late(ctx, period, arrivals.get(p["student_id"]), p["student_id"] in marked)
        pupils.append({**p, "status": m["status"] if m else None, "value": value, "version": m["version"] if m else None,
                       "failing": gd.is_failing(value, maximum), "late": late,
                       "catch_up": closed and not p["departed"] and _catch_up_cell(ctx, period, dict(m) if m else None, late)})
    catch_up = closed and any(p["catch_up"] for p in pupils)
    columns = [{"code": code, "label": ctx["periods"].get(code, {}).get("label", code), "max": ctx["maxima"][code],
                "state": ctx["periods"].get(code, {}).get("state", "DRAFT"), "allowed": bool(ctx["periods"].get(code, {}).get("allowed"))}
               for code in gd.COLUMN_OF if ctx["maxima"][code] > 0 and (ctx["line"]["has_exam"] or not code.startswith("EX"))]
    active = [p for p in pupils if not p["departed"]]
    filled = sum(1 for p in active if p["status"])
    return {"class": {"id": str(ctx["class"]["id"]), "label": ctx["class"]["label"]},
            "course": {"code": ctx["line"]["course_code"], "label": ctx["line"]["label"], "has_exam": ctx["line"]["has_exam"]},
            "period": {"code": period, "label": state.get("label", period), "max": maximum, "state": state["state"], "allowed": state["allowed"]},
            "periods": columns, "can_enter": (ctx["can_enter"] and state["allowed"]) or catch_up, "catch_up": catch_up, "pupils": pupils,
            "progress": {"filled": filled, "total": len(active)}}


@router.get("/grades/sheet")
def sheet(class_id: UUID, course_code: str, period: str | None = Query(default=None, max_length=4),
          actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
          _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        ctx = _context(conn, actor, class_id, course_code.strip().upper())
        return _sheet(conn, actor, ctx, _period(ctx, period.strip().upper() if period else None))


def _guard_entry(ctx: dict, period: str) -> str:
    # the column itself first: a clear reason beats a calendar message (« ce cours n’a pas d’examen »)
    if period not in gd.COLUMN_OF:
        raise HTTPException(404, "Période inconnue")
    if period.startswith("EX") and not ctx["line"]["has_exam"]:
        raise HTTPException(422, "Ce cours n’a pas d’examen")
    if ctx["maxima"][period] <= 0:
        raise HTTPException(404, "Pas de cote pour cette période dans le programme")
    state = ctx["periods"].get(period)
    if state and state["state"] == "CLOSED" and (ctx["can_enter"] or ctx["titular"]):
        return "RATTRAPAGE"
    if not ctx["can_enter"]:
        raise HTTPException(403, "Seul l’enseignant de ce cours saisit ses cotes")
    if not state:
        raise HTTPException(409, "Le calendrier pédagogique n’est pas encore validé : la saisie n’est pas ouverte.")
    if not state["allowed"]:
        why = {"UPCOMING": "cette période n’a pas encore commencé", "CLOSED": "la saisie de cette période est clôturée",
               "DRAFT": "le calendrier n’est pas encore validé"}.get(state["state"], "la saisie est fermée")
        raise HTTPException(409, f"Saisie impossible : {why}.")
    return "NORMAL"


def _write(conn, actor: ActorContext, ctx: dict, period: str, student_id: str, status: str | None, value: int | None,
           expected: int | None, source: str, current: dict | None) -> dict:
    maximum = ctx["maxima"][period]
    try:
        gd.check(status, value, maximum, has_exam=ctx["line"]["has_exam"], period=period)
    except gd.GradeError as exc:
        raise HTTPException(422, str(exc)) from exc
    if current is not None and current["status"] == status and current["value"] == value:
        return current                                                     # same mark again (offline replay): nothing changes
    if current is not None and expected != current["version"]:
        raise HTTPException(409, {"code": "GRADE_CONFLICT", "message": "Cette cote vient d’être modifiée ailleurs : vérifiez-la.",
                                  "current": {"status": current["status"], "value": current["value"], "version": current["version"]}})
    if current is None and status is None:
        return {"status": None, "value": None, "version": None}
    if current is None:
        row = conn.execute(text("""INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
            VALUES(:s,:y,:c,:st,:k,:p,:status,:v,:mx,:m) RETURNING id,status,value,version"""),
            {"s": str(actor.school_id), "y": str(ctx["year"]["id"]), "c": str(ctx["class"]["id"]), "st": student_id, "k": ctx["line"]["course_code"],
             "p": period, "status": status, "v": value, "mx": maximum, "m": str(actor.membership_id)}).mappings().one()
    else:
        row = conn.execute(text("""UPDATE pedagogy_grades SET status=:status, value=:v, max_value=:mx, entered_by=:m, entered_at=now(), version=version+1
            WHERE id=:id RETURNING id,status,value,version"""), {"status": status, "v": value, "mx": maximum, "m": str(actor.membership_id), "id": str(current["id"])}).mappings().one()
    conn.execute(text("""INSERT INTO pedagogy_grade_history(school_id,grade_id,old_status,old_value,new_status,new_value,changed_by,source)
        VALUES(:s,:g,:os,:ov,:ns,:nv,:m,:src)"""), {"s": str(actor.school_id), "g": str(row["id"]), "os": current["status"] if current else None,
        "ov": current["value"] if current else None, "ns": status, "nv": value, "m": str(actor.membership_id), "src": source})
    return dict(row)


@router.put("/grades/cell")
def put_cell(body: CellIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
             _module: ActorContext = Depends(require_pedagogy)):
    period = body.period.strip().upper()
    with _tx(services, actor) as conn:
        ctx = _context(conn, actor, body.class_id, body.course_code.strip().upper())
        mode = _guard_entry(ctx, period)
        pupil = next((p for p in _pupils(conn, actor, ctx) if p["student_id"] == str(body.student_id)), None)
        if pupil is None:
            raise HTTPException(404, "Élève absent de cette classe")
        if pupil["departed"]:
            raise HTTPException(409, f"{LEFT_WORD[pupil['pupil_status']]} le {pupil['left_on'] or '—'} : plus de cote à saisir pour cet élève.")
        maximum = ctx["maxima"][period]
        try:
            status, value = gd.parse_cell(body.input, maximum)
        except gd.GradeError as exc:
            raise HTTPException(422, str(exc)) from exc
        current = conn.execute(text("""SELECT id,status,value,version FROM pedagogy_grades WHERE class_id=:c AND student_id=:st AND course_code=:k
            AND period_code=:p FOR UPDATE"""), {"c": str(body.class_id), "st": str(body.student_id), "k": ctx["line"]["course_code"], "p": period}).mappings().first()
        source = body.source
        if mode == "RATTRAPAGE":
            late = _late(ctx, period, _arrivals(conn, actor, ctx).get(str(body.student_id)), str(body.student_id) in _marked(conn, actor, ctx, period))
            if current is not None and current["status"] == "NOTE":
                raise HTTPException(409, "Période clôturée : cette cote est déjà donnée, elle ne change plus.")
            if not _catch_up_cell(ctx, period, dict(current) if current else None, late):
                raise HTTPException(403, "Le titulaire donne les cotes d’un élève arrivé après la période ; les autres, l’enseignant du cours.")
            source = "RATTRAPAGE"
        row = _write(conn, actor, ctx, period, str(body.student_id), status, value, body.expected_version, source, dict(current) if current else None)
    return {"student_id": str(body.student_id), "status": row["status"], "value": row["value"], "version": row["version"],
            "failing": gd.is_failing(row["value"], maximum)}


@router.post("/grades/paste")
def paste(body: PasteIn, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
          _module: ActorContext = Depends(require_pedagogy)):
    period = body.period.strip().upper()
    with _tx(services, actor) as conn:
        ctx = _context(conn, actor, body.class_id, body.course_code.strip().upper())
        mode = _guard_entry(ctx, period)
        if mode == "RATTRAPAGE" and not ctx["can_enter"]:
            raise HTTPException(403, "Seul l’enseignant de ce cours colle une liste de cotes")
        try:
            cells = gd.parse_pasted(body.text, ctx["maxima"][period])
        except gd.GradeError as exc:
            raise HTTPException(422, str(exc)) from exc
        pupils = [p for p in _pupils(conn, actor, ctx) if not p["departed"]]      # the paper list has only the pupils present
        if len(cells) > len(pupils):
            raise HTTPException(422, f"{len(cells)} lignes collées pour {len(pupils)} élèves : vérifiez la liste.")
        marks = _marks(conn, actor, ctx, period)
        filled = skipped = 0
        for pupil, (status, value) in zip(pupils, cells):
            current = marks.get(pupil["student_id"])
            if status is None or (current and current["status"]):                  # never overwrite a mark already there
                skipped += 1 if status is not None else 0
                continue
            _write(conn, actor, ctx, period, pupil["student_id"], status, value, current["version"] if current else None,
                   "RATTRAPAGE" if mode == "RATTRAPAGE" else "PASTE", current)
            filled += 1
        PostgresAuditRepository(conn).append(AuditRecord(action="PEDAGOGY_GRADES_PASTED", entity_type="PedagogyGrades", entity_id=body.class_id,
            actor_user_id=actor.user_id, school_id=actor.school_id, source=actor.source, reason=None, old_data=None,
            new_data={"course": ctx["line"]["course_code"], "period": period, "filled": filled, "kept": skipped}, correlation_id=uuid4()))
        result = _sheet(conn, actor, ctx, period)
    return {**result, "pasted": {"filled": filled, "kept": skipped, "lines": len(cells)}}


@router.get("/grades/progress")
def progress(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
             _module: ActorContext = Depends(require_pedagogy)):
    """Directors' follow-up: for each class, how many courses have every pupil marked for the period now open."""
    try:
        actor.require(READ)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    secs = _sections(actor, READ)
    with _tx(services, actor) as conn:
        year = active_year(conn, actor)
        states = {s: period_states(conn, actor, year, s) for s in ("TRIMESTRIEL", "SEMESTRIEL")}
        # the period going on today, else the most recent still open (same choice as the teacher's sheet)
        current = {s: next((c for c, p in v.items() if p["state"] == "ONGOING" and not c.startswith("EX")), None)
                   or next((c for c, p in sorted(v.items(), key=lambda kv: -kv[1]["sort_order"]) if p["allowed"] and not c.startswith("EX")), None)
                   for s, v in states.items()}
        rows = conn.execute(text("""SELECT c.id,c.label,s.code AS section_code,s.label AS section_label,rc.structure,
              l.course_code,k.label AS course_label,
              (SELECT count(*) FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.school_id=c.school_id AND e.class_id=c.id
                 AND e.academic_year_id=c.academic_year_id AND e.status IN ('VALIDATED','COMPLETED') AND st.status NOT IN ('ABANDON','TRANSFERRED')) AS pupils
            FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            JOIN pedagogy_class_links lk ON lk.class_id=c.id JOIN ref_classes rc ON rc.code=lk.ref_class_code
            JOIN pedagogy_programmes p ON p.school_id=c.school_id AND p.academic_year_id=c.academic_year_id AND p.ref_class_code=lk.ref_class_code AND p.status='VALIDATED'
            JOIN pedagogy_programme_lines l ON l.programme_id=p.id AND l.taught JOIN ref_courses k ON k.code=l.course_code
            WHERE c.school_id=:s AND c.academic_year_id=:y AND c.enabled
            ORDER BY s.code, c.label, l.sort_order"""), {"s": str(actor.school_id), "y": str(year["id"])}).mappings().all()
        counts = {(str(r[0]), r[1], r[2]): r[3] for r in conn.execute(text("""SELECT g.class_id,g.course_code,g.period_code,count(*) FROM pedagogy_grades g
            JOIN students st ON st.id=g.student_id
            WHERE g.school_id=:s AND g.academic_year_id=:y AND g.status IS NOT NULL AND st.status NOT IN ('ABANDON','TRANSFERRED')
            GROUP BY 1,2,3"""), {"s": str(actor.school_id), "y": str(year["id"])})}
    classes: dict[str, dict] = {}
    for r in rows:
        if secs is not None and str(r["section_code"]).upper() not in secs:
            continue
        period = current.get(r["structure"])
        item = classes.setdefault(str(r["id"]), {"class_id": str(r["id"]), "label": r["label"], "section_label": r["section_label"],
                                                  "section_code": r["section_code"], "structure": r["structure"],
                                                  "period": period, "pupils": r["pupils"], "courses": 0, "complete": 0, "started": 0})
        item["courses"] += 1
        done = counts.get((str(r["id"]), r["course_code"], period), 0) if period else 0
        item["complete"] += 1 if r["pupils"] and done >= r["pupils"] else 0
        item["started"] += 1 if done else 0
    return {"year": {"id": str(year["id"]), "label": year["label"]}, "current": current, "items": list(classes.values())}


# ------------------------------------------------------------------------------------------------ lot 3c: comfort
class RemindIn(BaseModel):
    membership_ids: list[UUID] | None = Field(default=None, max_length=500)


@router.get("/grades/sheet.pdf")
def sheet_pdf(class_id: UUID, course_code: str, period: str | None = Query(default=None, max_length=4), with_marks: bool = False,
              actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
              _module: ActorContext = Depends(require_pedagogy)):
    """The « FICHE DES POINTS » of the parent project (validated paper model): the whole year of one course in one class,
    empty or with the marks already entered and the computed totals. `period` is accepted for old links and ignored."""
    from fastapi.responses import Response as RawResponse
    from edusync.modules.access.api.router import _user_cards
    from edusync.modules.pedagogy.application.documents import school_identity
    from edusync.modules.pedagogy.application.points_sheet import points_sheet_pdf
    from edusync.modules.pedagogy.domain import results as rs
    with _tx(services, actor) as conn:
        ctx = _context(conn, actor, class_id, course_code.strip().upper())
        pupils = [p for p in _pupils(conn, actor, ctx) if not p["departed"]]
        rows = conn.execute(text("""SELECT student_id,period_code,status,value FROM pedagogy_grades
            WHERE school_id=:s AND class_id=:c AND course_code=:k"""),
            {"s": str(actor.school_id), "c": str(class_id), "k": ctx["line"]["course_code"]}).mappings().all()
        people = conn.execute(text("""SELECT 'PROF' AS role, m.user_id FROM pedagogy_teaching_assignments a JOIN school_memberships m ON m.id=a.membership_id
              WHERE a.class_id=:c AND a.course_code=:k
            UNION ALL SELECT 'TITULAIRE', m.user_id FROM pedagogy_class_titulars t JOIN school_memberships m ON m.id=t.membership_id
              WHERE t.class_id=:c"""), {"c": str(class_id), "k": ctx["line"]["course_code"]}).mappings().all()
        section = conn.execute(text("SELECT section_code FROM ref_classes WHERE code=:r"), {"r": ctx["class"]["ref_class_code"]}).scalar_one_or_none()
        school = school_identity(conn, actor.school_id)
    cards = _user_cards(services, {str(p["user_id"]) for p in people})
    who = {r: ", ".join(sorted({cards.get(str(p["user_id"]), {}).get("full_name", "") for p in people if p["role"] == r} - {""})) for r in ("PROF", "TITULAIRE")}
    marks: dict[str, dict[str, int]] = {}
    absent: dict[str, dict[str, bool]] = {}
    for r in rows:
        if r["status"] == "NOTE":
            marks.setdefault(str(r["student_id"]), {})[r["period_code"]] = r["value"]
        elif r["status"] == "ABSENT":
            absent.setdefault(str(r["student_id"]), {})[r["period_code"]] = True
    line = rs.Line(ctx["line"]["course_code"], ctx["line"]["label"], ctx["maxima"], has_exam=ctx["line"]["has_exam"])
    pdf = points_sheet_pdf(school_name=school.get("name") or "École", class_label=ctx["class"]["label"], course_label=ctx["line"]["label"],
                           year_label=ctx["year"]["label"], teacher=who["PROF"], titular=who["TITULAIRE"],
                           section_word={"PRI": "PRIMAIRE", "MAT": "MATERNELLE"}.get(section or "", "SECONDAIRE"),
                           structure=ctx["class"]["structure"] or "SEMESTRIEL", line=line,
                           pupils=[{"name": p["name"], "marks": marks.get(p["student_id"], {}), "absent": absent.get(p["student_id"], {})} for p in pupils],
                           with_marks=with_marks)
    from edusync.modules.pedagogy.api.bulletins import ascii_name
    name = ascii_name(f"fiche-des-points-{ctx['class']['label']}-{ctx['line']['course_code']}")
    return RawResponse(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}.pdf"'})


def _current_periods(conn, actor: ActorContext, year: dict) -> dict[str, str]:
    """Per structure: the period going on today (exam session included), else the most recent still open."""
    out = {}
    for s in ("TRIMESTRIEL", "SEMESTRIEL"):
        states = period_states(conn, actor, year, s)
        code = next((c for c, p in states.items() if p["state"] == "ONGOING"), None) \
            or next((c for c, p in sorted(states.items(), key=lambda kv: -kv[1]["sort_order"]) if p["allowed"]), None)
        if code:
            out[s] = code
    return out


def _missing(conn, actor: ActorContext, services: AppServices) -> tuple[dict, list[dict]]:
    from edusync.modules.access.api.router import _user_cards
    from edusync.modules.pedagogy.application.followup import missing
    year = active_year(conn, actor)
    teachers: dict[str, dict] = {}
    for structure, period in _current_periods(conn, actor, year).items():
        for t in missing(conn, actor.school_id, year["id"], structure, period):
            item = teachers.setdefault(t["membership_id"], {**t, "items": []})
            item["items"] += t["items"]
    secs = _sections(actor, READ)
    if secs is not None:                                       # a section director follows the classes of his section only
        allowed = {str(r[0]) for r in conn.execute(text("""SELECT c.id FROM school_classes c JOIN school_sections s ON s.id=c.section_id
            WHERE c.school_id=:s AND upper(s.code) = ANY(:secs)"""), {"s": str(actor.school_id), "secs": sorted(secs)})}
        for t in teachers.values():
            t["items"] = [i for i in t["items"] if i["class_id"] in allowed]
    out = [t for t in teachers.values() if t["items"]]
    cards = _user_cards(services, {t["user_id"] for t in out})
    for t in out:
        t["full_name"] = cards.get(t["user_id"], {}).get("full_name", "Enseignant")
    out.sort(key=lambda t: -sum(i["missing"] for i in t["items"]))
    return year, out


@router.get("/grades/missing")
def grades_missing(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                   _module: ActorContext = Depends(require_pedagogy)):
    """Who has not finished the period now open (directors' follow-up, live)."""
    try:
        actor.require(READ)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    with _tx(services, actor) as conn:
        _, teachers = _missing(conn, actor, services)
    return {"teachers": [{k: v for k, v in t.items() if k != "user_id"} for t in teachers]}


@router.get("/grades/mine/todo")
def my_grades_todo(actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                   _module: ActorContext = Depends(require_pedagogy)):
    """« Aujourd'hui » of a teacher (owner, 2026-12-12: each role its own home; a préfet or a director who also teaches sees
    his courses too): the cells still empty in HIS courses for the period now open, the biggest first."""
    from edusync.modules.pedagogy.application.followup import missing
    if ENTER not in actor.permissions:
        return {"teaches": False, "items": []}
    with _tx(services, actor) as conn:
        year = active_year(conn, actor)
        teaches = conn.execute(text("SELECT 1 FROM pedagogy_teaching_assignments WHERE school_id=:s AND membership_id=:m LIMIT 1"),
                               {"s": str(actor.school_id), "m": str(actor.membership_id)}).first() is not None
        items = []
        for structure, period in _current_periods(conn, actor, year).items():
            for t in missing(conn, actor.school_id, year["id"], structure, period):
                if t["membership_id"] == str(actor.membership_id):
                    items += t["items"]
    items.sort(key=lambda i: -i["missing"])
    return {"teaches": teaches, "items": items}


@router.post("/grades/remind")
def grades_remind(body: RemindIn | None = None, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                  _module: ActorContext = Depends(require_pedagogy)):
    """« Relancer » : each teacher who has not finished receives his own list (never twice the same text the same day)."""
    from edusync.modules.pedagogy.application.followup import remind
    try:
        actor.require(READ)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    with _tx(services, actor) as conn:
        _, teachers = _missing(conn, actor, services)
        wanted = {str(m) for m in body.membership_ids} if body and body.membership_ids else None
        chosen = [t for t in teachers if wanted is None or t["membership_id"] in wanted]
        sent = remind(conn, actor.school_id, chosen)
        PostgresAuditRepository(conn).append(AuditRecord(action="PEDAGOGY_TEACHERS_REMINDED", entity_type="PedagogyGrades", entity_id=actor.school_id,
            actor_user_id=actor.user_id, school_id=actor.school_id, source=actor.source, reason=None, old_data=None,
            new_data={"teachers": len(chosen), "sent": sent}, correlation_id=uuid4()))
    return {"teachers": len(chosen), "sent": sent}
