"""Official bulletins (V2 lot 4b, owner 2026-11-23): the real MINEDUC page of the class, filled — the school's archive,
from which the teacher copies the cardboard bulletins of the State at the end of the year.

GET /pedagogy/bulletins/availability?class_id          is the official model of this class available?
GET /pedagogy/bulletins/class.pdf?class_id[&student_id] one filled official page per pupil of the class (or one pupil)
Readers: the direction (pedagogy.grades.read, within its sections) and the titular of the class (results.class_data).
A column is printed once every period it adds up has marks in the class; a total only when every mark is there."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import text

from edusync.bootstrap.dependencies import get_services, require_school_actor
from edusync.bootstrap.services import AppServices
from edusync.modules.pedagogy.api.results import class_data
from edusync.modules.pedagogy.application import bulletin_pdf as bp
from edusync.modules.pedagogy.domain import conduct as cd
from edusync.modules.pedagogy.domain import deliberation as dl
from edusync.modules.pedagogy.domain import results as rs
from edusync.modules.school_modules.api.guard import require_pedagogy
from edusync.shared.application.context import ActorContext

router = APIRouter(tags=["Pédagogie (V2) — bulletins officiels"])


def _tx(services: AppServices, actor: ActorContext):
    return services.tenant_db.tenant_transaction(school_id=actor.school_id, user_id=actor.user_id)


def _conduct(conn, school_id, year_id, class_id, periods: list[str]) -> dict[str, dict[str, int]]:
    """Points of the computed conduct (points licence, lot 3a) per pupil and simple period (pupils with a fact or an adjustment)."""
    s = conn.execute(text("SELECT late_rule_code,late_threshold,late_penalty,alert_below FROM pedagogy_conduct_settings WHERE school_id=:s"),
                     {"s": str(school_id)}).mappings().first()
    settings = dict(s) if s else dict(cd.DEFAULT_SETTINGS)
    facts: dict[tuple[str, str], list[dict]] = {}
    for f in conn.execute(text("""SELECT f.student_id,f.period_code,f.rule_code,f.points FROM pedagogy_conduct_facts f
            JOIN enrollments e ON e.student_id=f.student_id AND e.academic_year_id=f.academic_year_id AND e.class_id=:c
            WHERE f.school_id=:s AND f.academic_year_id=:y AND f.cancelled_at IS NULL AND f.period_code = ANY(:p)"""),
            {"s": str(school_id), "y": str(year_id), "c": str(class_id), "p": periods}).mappings():
        facts.setdefault((str(f["student_id"]), f["period_code"]), []).append({"code": f["rule_code"], "points": f["points"]})
    adjust = {(str(r[0]), r[1]): int(r[2]) for r in conn.execute(text("""SELECT student_id,period_code,sum(points) FROM pedagogy_conduct_adjustments
        WHERE school_id=:s AND academic_year_id=:y AND period_code = ANY(:p) GROUP BY 1,2"""), {"s": str(school_id), "y": str(year_id), "p": periods})}
    out: dict[str, dict[str, str]] = {}
    sids = {k[0] for k in facts} | {k[0] for k in adjust}
    for sid in sids:
        for p in periods:
            out.setdefault(sid, {})[p] = cd.compute(facts.get((sid, p), []), adjustment=adjust.get((sid, p), 0), **settings)["points"]
    return out


def _identity(conn, school_id, class_id, year_id) -> tuple[bp.SchoolHeader, dict[str, dict]]:
    sch = conn.execute(text("SELECT name,city,commune,educational_province,mineduc_code FROM schools WHERE id=:s"), {"s": str(school_id)}).mappings().first()
    school = bp.SchoolHeader(name=sch["name"] or "", city=sch["city"] or "", commune=sch["commune"] or "",
                             educational_province=sch["educational_province"] or "", code=sch["mineduc_code"] or "") if sch else bp.SchoolHeader()
    pupils = {str(r["id"]): dict(r) for r in conn.execute(text("""SELECT st.id,st.birth_place,st.birth_date,st.mineduc_id,st.permanent_number
        FROM enrollments e JOIN students st ON st.id=e.student_id WHERE e.school_id=:s AND e.class_id=:c AND e.academic_year_id=:y"""),
        {"s": str(school_id), "c": str(class_id), "y": str(year_id)}).mappings()}
    return school, pupils


def _official(conn, ref: str | None) -> dict[str, tuple[list[int], bool]]:
    """What the official page prints for the class: the maxima P1 … EX3 and the exam of each course (current version)."""
    from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION
    return {r["course_code"]: ([int(r[k]) for k in ("max_p1", "max_p2", "max_ex1", "max_p3", "max_p4", "max_ex2", "max_p5", "max_p6", "max_ex3")],
                               bool(r["has_exam"]))
            for r in conn.execute(text("""SELECT course_code,has_exam,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3
                FROM ref_programme_lines WHERE class_code=:c AND version_code=:v"""), {"c": ref or "", "v": CURRENT_VERSION}).mappings()}


def _column_conduct(structure: str, printable: tuple[str, ...], points: dict[str, int]) -> dict[str, str]:
    """The conduct written under each printable column; a period without any fact is worth 100 points (E)."""
    out = {}
    for col in printable:
        periods = rs.conduct_periods(structure, col)
        if periods and all(p in printable for p in periods):
            out[col] = cd.average([points.get(p, cd.START) for p in periods])
    return out


@router.get("/bulletins/availability")
def availability(class_id: UUID, actor: ActorContext = Depends(require_school_actor), services: AppServices = Depends(get_services),
                 _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        data = class_data(conn, actor, class_id)
        ref = data["class"]["ref_class_code"]
        official = _official(conn, ref)
    lay = bp.layout_for(ref) if ref else None
    supported = bool(lay and lay["family"] in bp.FAMILIES)
    # lot 4c: the class follows a new model of the State (applied by the direction) → the course table is rebuilt
    how = bp.plan(lay, ref, data["lines"], official) if supported else "IMPOSSIBLE"
    rebuilt = bool(supported and how != "AS_IS")
    ready = supported and how != "IMPOSSIBLE"
    missing = [l.label for l in data["lines"] if lay and l.course_code not in lay["courses"].get(ref, [])]
    changed = [f"{l.label} : {l.maxima['P1']} au lieu de {official[l.course_code][0][0]}" for l in data["lines"]
               if l.course_code in official and [l.maxima[k] for k in rs.SIMPLE] != official[l.course_code][0]]
    message = None
    if not lay:
        message = "Le bulletin officiel de cette classe n’est pas encore disponible."
    elif not supported:
        message = "Le bulletin officiel de cette classe arrive bientôt."
    elif rebuilt and not ready:
        message = "Le nouveau modèle de l’État pour cette classe ne peut pas encore être imprimé : sa page officielle doit d’abord être mesurée."
    return {"class_id": str(class_id), "ref_class_code": ref, "official_model": bool(lay), "ready": ready, "rebuilt": rebuilt,
            "source": {"file": lay["file"], "page": lay["page"]} if lay else None,
            "courses_not_on_official_page": missing, "maxima_changed": changed, "message": message}


# the deliberations validated for the class (owner 2026-11-28): the bulletin says passe / double / repêchage en …
SQL_DELIBERATED = """SELECT round, proposals FROM pedagogy_deliberations WHERE school_id=:s AND class_id=:c AND status='APPLIED'"""
# the « EXAMEN D'ETAT » frame of the 4e (owner 2026-12-14): the E13 applied and the code of the centre
SQL_E13 = """SELECT maximum, items FROM pedagogy_e13 WHERE school_id=:s AND class_id=:c AND status='APPLIED'"""
SQL_CENTRE = """SELECT code FROM pedagogy_exam_centres WHERE school_id=:s AND class_id=:c AND academic_year_id=:y"""


@router.get("/bulletins/class.pdf")
def class_bulletins(class_id: UUID, student_id: UUID | None = Query(default=None), actor: ActorContext = Depends(require_school_actor),
                    services: AppServices = Depends(get_services), _module: ActorContext = Depends(require_pedagogy)):
    with _tx(services, actor) as conn:
        data = class_data(conn, actor, class_id)
        cls, year = data["class"], data["year"]
        structure = cls["structure"] or "SEMESTRIEL"
        columns = bp.TRIMESTER_COLUMNS if structure == "TRIMESTRIEL" else bp.SEMESTER_COLUMNS
        periods = [p for p in ("P1", "P2", "P3", "P4", "P5", "P6") if p in columns]
        entered = {p for marks in data["marks"].values() for course in marks.values() for p in course}
        printable = tuple(c for c in columns if set(rs.sources(structure, c)) <= entered)
        conduct = _conduct(conn, actor.school_id, year["id"], class_id, [p for p in periods if p in printable])
        school, ident = _identity(conn, actor.school_id, class_id, year["id"])
        official = _official(conn, cls["ref_class_code"])
        rounds = {r["round"]: {p["student_id"]: p for p in r["proposals"]}
                  for r in conn.execute(text(SQL_DELIBERATED), {"s": str(actor.school_id), "c": str(class_id)}).mappings()}
        e13 = conn.execute(text(SQL_E13), {"s": str(actor.school_id), "c": str(class_id)}).mappings().first()
        centre = conn.execute(text(SQL_CENTRE), {"s": str(actor.school_id), "c": str(class_id), "y": str(year["id"])}).scalar_one_or_none() or ""
    e13_of = {i["student_id"]: (i["total"], e13["maximum"], i["percent"]) for i in e13["items"]} if e13 else {}
    results = {col: {r.student_id: r for r in rs.class_results(data["lines"], structure, col, data["pupils"], data["marks"])}
               for col in printable}
    classified = {col: sum(1 for r in res.values() if r.status == "CLASSE") for col, res in results.items()}
    present = [p for p in data["pupils"] if p.get("left") != "TRANSFERRED"]
    participants = sum(1 for p in present if p.get("left") != "ABANDON")
    wanted = [p for p in present if student_id is None or p["student_id"] == str(student_id)]
    if not wanted:
        raise HTTPException(404, "Élève introuvable dans cette classe")
    pupils = []
    for p in wanted:
        who = ident.get(p["student_id"], {})
        born = who.get("birth_date")
        decision, rep_courses, rep_percent = dl.bulletin_decision(rounds.get(1, {}).get(p["student_id"]), rounds.get(2, {}).get(p["student_id"]))
        pupils.append(bp.PupilBulletin(
            name=p["name"], sex=p.get("sex") or "", birth_place=who.get("birth_place") or "",
            birth_date=born.strftime("%d/%m/%Y") if born else "", class_label=cls["label"], national_id=who.get("mineduc_id") or "",
            permanent_number=who.get("permanent_number") or "", marks=data["marks"].get(p["student_id"], {}),
            column_results={col: res[p["student_id"]] for col, res in results.items() if p["student_id"] in res},
            participants=participants, classified=classified, conduct=_column_conduct(structure, printable, conduct.get(p["student_id"], {})),
            printable_columns=printable, decision=decision, repechage_courses=rep_courses, repechage=rep_percent,
            exetat=e13_of.get(p["student_id"]), centre_code=centre))
    try:
        pdf = bp.bulletins_pdf(cls["ref_class_code"] or "", data["lines"], school, pupils, year["label"], official)
    except bp.BulletinError as exc:
        raise HTTPException(409, str(exc)) from exc
    name = f"bulletins-{cls['label']}" + (f"-{wanted[0]['name']}" if student_id else "")
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{ascii_name(name)}.pdf"'})


def ascii_name(text_: str) -> str:
    """HTTP headers are latin-1: « É », « ’ »… would break the download — the file name keeps letters, digits and dashes."""
    import re
    import unicodedata
    plain = unicodedata.normalize("NFKD", text_).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-")[:120] or "bulletins"
