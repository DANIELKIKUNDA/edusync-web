"""Robot bulletins — école d'essai FICTIVE dans une base PostgreSQL jetable (propriétaire, 10/12/2026 : « il faut des vrais
tests réels »).

Crée « ÉCOLE ROBOT BULLETINS » avec le module Pédagogie, l'identité du bulletin (code de l'État, commune, province
éducationnelle), deux classes reliées au référentiel officiel (1re primaire, 1re Commerciale & Gestion), le calendrier et
les programmes officiels validés, des élèves inventés et leurs cotes de la 1re période. Il manque volontairement :
  * une cote en 1re A (le robot enseignant la tape à l'écran : l'élève doit passer de « non classé » à classé) ;
  * une cote en 1re CG A (l'élève reste non classé : la proclamation doit demander « proclamer quand même ? »).
Deux comptes avec un mot de passe NEUF tiré au hasard : le préfet des études et l'enseignant titulaire des deux classes.
Les comptes et les cibles sont écrits dans le fichier donné en argument (dossier temporaire du runner, jamais le dépôt).

    CI=true python tools/ci/bulletin_robot_seed.py "$RUNNER_TEMP/bulletin-accounts.json"

Refuse toute base qui n'est pas sur 127.0.0.1 / localhost, et exige CI=true.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import uuid
from pathlib import Path

URL = os.environ["EDUSYNC_OWNER_DATABASE_URL"]
assert os.environ.get("CI") == "true", "CI jetable seulement"
assert "127.0.0.1" in URL or "localhost" in URL, "Base distante interdite"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from edusync.bootstrap.app import create_app  # noqa: E402
from edusync.bootstrap.dependencies import require_school_actor  # noqa: E402
from edusync.adapters.postgres_school_modules import PostgresSchoolModules  # noqa: E402
from edusync.modules.school_modules.application.service import GiveModules  # noqa: E402
from edusync.shared.application.context import ActorContext  # noqa: E402
from edusync.shared.infrastructure.security import hash_password  # noqa: E402
from edusync.modules.pedagogy.domain import grades as gd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REG = json.loads((ROOT / "contracts/CAPABILITY_REGISTRY.json").read_text(encoding="utf-8"))
ALIAS = {c["code"]: c["alias_of"] for c in REG["capabilities"] if c.get("alias_of")}
ENGINE = create_engine(URL, future=True)
NAME = "ÉCOLE ROBOT BULLETINS"
# The préfet is limited to the SECONDAIRE section (database rule, migration 0009); in primaire the titular proclaims.
ROLES = {"prefet": ("PREFET_ETUDES", "SECTION", "SECONDAIRE"), "titulaire": ("ENSEIGNANT", "SCHOOL", None),
         "discipline": ("DIRECTEUR_DISCIPLINE", "SECTION", "SECONDAIRE"),
         "admin": ("ADMIN_SYSTEME_ECOLE", "SCHOOL", None)}      # « Qui voit quoi dans mon école » (12/12/2026)
# (section, class label, level, option) — linked to the official referential by « accept suggestions »
CLASSES = [("PRIMAIRE", "1re A", "P1", None), ("SECONDAIRE", "1re CG A", "H1", "CG"),
           ("SECONDAIRE", "2e CG", "H2", "CG"),     # the whole year: 1st deliberation, financial rule, repêchage, 2nd deliberation
           ("SECONDAIRE", "3e CG", "H3", "CG"),     # « Le bulletin de cette année est arrivé » (marks converted)
           ("SECONDAIRE", "4e CG", "H4", "CG"),     # E13 points fixed by the titular
           # 11/12/2026 — every other case, one class each so that no scenario disturbs another:
           ("SECONDAIRE", "1re CG B", "H1", "CG"),  # marks: absent, pasted column, two phones, closed period, conduct
           ("SECONDAIRE", "2e CG B", "H2", "CG"),   # a deliberation validated then cancelled
           ("SECONDAIRE", "4e CG B", "H4", "CG"),   # E13 applied then cancelled
           ("SECONDAIRE", "1re CG C", "H1", "CG"),  # « Reprise en cours d'année »: no mark at all, the paper bulletins are recopied
           ("SECONDAIRE", "1re CG D", "H1", "CG"),  # a pupil arrived after the 1st period; a pupil who changes class
           ("PRIMAIRE", "2e A", "P2", None)]         # primary, the whole year: deliberation without repêchage, an exam missed
PUPILS = {"1re A": [("KABONGO", "Amani", "M", .8), ("MUTOMBO", "Bora", "F", .7), ("ILUNGA", "Chiku", "F", .55), ("TSHIBANDA", "Dieu", "M", .4)],
          "1re CG A": [("KASONGO", "Dunia", "M", .75), ("MWAMBA", "Eza", "F", .65), ("NGOY", "Fahari", "M", .5), ("BANZA", "Gloire", "F", .6)],
          # ATOU succeeds but owes fees (financial rule); BOLA 48 % and CIBU 47 % are raised; DIKA 30 % is not deliberated
          # (the conseil writes « Échec »); ELIKIA 44 % (3 courses) and FARAJA 42 % (2 courses) go to repêchage by decision of
          # the conseil: ELIKIA succeeds them all, FARAJA gets 45 % in one (red on the bulletin: by law, he doubles).
          "2e CG": [("ATOU", "Hope", "F", .62), ("BOLA", "Imani", "M", .48), ("CIBU", "Jolie", "F", .47), ("DIKA", "Kito", "M", .30),
                    ("ELIKIA", "Lumbu", "F", .44), ("FARAJA", "Nuru", "M", .42)],
          "3e CG": [("FURAHA", "Malaika", "F", .7), ("GANZA", "Neema", "M", .55), ("HERI", "Olive", "F", .45)],
          "4e CG": [("IMANI", "Pendo", "M", .6), ("JABARI", "Rehema", "F", .5), ("KAMALI", "Safi", "M", .4)],
          "1re CG B": [("LUBALA", "Tumaini", "F", .7), ("MALU", "Upendo", "M", .55), ("NSIMBA", "Vumi", "F", .45), ("OMBENI", "Wema", "M", .6)],
          "2e CG B": [("PANDA", "Xavi", "M", .62), ("RUBEN", "Yema", "F", .48), ("SAFARI", "Zuri", "M", .30)],
          "4e CG B": [("TAMBWE", "Ada", "F", .6), ("UMBA", "Baraka", "M", .5), ("VITA", "Cikuru", "F", .45)],
          "1re CG C": [("WALE", "Dalia", "F", 0), ("YAV", "Enoch", "M", 0), ("ZOLA", "Fanny", "F", 0)],
          "1re CG D": [("ABEDI", "Gaby", "M", .7), ("BAHATI", "Hawa", "F", .6), ("CHANGE", "Ilunga", "M", .65), ("TARDIF", "Jojo", "F", 0)],
          "2e A": [("DUNIA", "Kapinga", "F", .75), ("EBONGO", "Lisa", "M", .55), ("FIKIRI", "Mado", "F", .44)]}
LATE = {"TARDIF": "2026-11-25"}       # enrolled after the end of the 1st period, no mark of it: the titular gives them
MOVES = {"CHANGE": "1re CG A"}        # moves from 1re CG D to 1re CG A (same programme): his marks follow him
EXAM_MISSED = ("2e A", "EBONGO")      # « a » at the 1st exam in one course: non classé → rattrapage proposed
FULL_YEAR = {"2e CG", "2e CG B", "2e A"}                 # every column of the year (P1 … EX2); the other classes: the 1st period only
WEAK_FIRST = {"BOLA", "CIBU"}         # one weaker course: the relèvement has somewhere to add points
OWES_FEES = "ATOU"
E13 = {"IMANI": 69, "JABARI": 64, "KAMALI": 52}
TYPED = ("1re A", "KABONGO")          # the mark the teacher robot types on the screen
LEFT_MISSING = ("1re CG A", "BANZA")  # stays missing: non classé → « proclamer quand même ? »


def sql(cx, q: str, **p):
    return cx.execute(text(q), p)


def school_without_finance(c) -> dict:
    """« Modules à la carte » (owner, 2026-12-23): a school that took the Pédagogie only. One class with a fee schedule on
    purpose: nothing of it may ever be asked, shown or charged."""
    sid, yid, sec, cls, fee = (uuid.uuid4() for _ in range(5))
    code = "SANSFIN-" + uuid.uuid4().hex[:4].upper()
    sql(c, "INSERT INTO schools(id,code,name,city,province) VALUES(:i,:c,'ÉCOLE ROBOT DES COTES','Lubumbashi','Haut-Katanga')", i=sid, c=code)
    GiveModules(PostgresSchoolModules(c)).at_creation(sid, finance=False, pedagogy=True)
    sql(c, "INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE')", i=yid, s=sid)
    sql(c, "INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,'PRIMAIRE','PRIMAIRE')", i=sec, s=sid)
    sql(c, "INSERT INTO school_classes(id,school_id,academic_year_id,section_id,reference_code,code,label) VALUES(:i,:s,:y,:x,'P1','1re A','1re A')", i=cls, s=sid, y=yid, x=sec)
    sql(c, "INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'INSCRIPTION','Inscription','ONE_TIME','CDF',false,true)", i=fee, s=sid)
    sql(c, """INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
              VALUES(:i,:s,:y,:c,:f,'*','Inscription',NULL,'2026-09-01',15000,'CDF')""", i=uuid.uuid4(), s=sid, y=yid, c=cls, f=fee)
    # it is in its free days, 24 left (2026-12-29)
    sql(c, "INSERT INTO saas_trials(school_id,starts_on,ends_on) VALUES(:s,CURRENT_DATE-6,CURRENT_DATE+24)", s=sid)
    return accounts_of(c, sid, code, {"sf_promoteur": "PROMOTEUR", "sf_inscrit": "SECRETARIAT", "sf_admin": "ADMIN_SYSTEME_ECOLE"})


def open_pedagogy(c, sid, role: str, *rights: str) -> None:
    """The school itself opens a part of the pedagogy to a role that does not have it by default (owner, 2026-12-30)."""
    for right in ("pedagogy.referential.read", *rights):
        sql(c, """INSERT INTO rbac_school_role_policies(school_id,role_id,capability_code,effect,reason)
                  SELECT :s,id,:c,'GRANT','choix de l’école' FROM rbac_roles WHERE code=:r AND school_id IS NULL""", s=sid, c=right, r=role)


def accounts_of(c, sid, code: str, roles: dict[str, str]) -> dict:
    accounts = {}
    for slug, role in roles.items():
        email, password, uid, mid = f"robot-{slug.replace('_', '-')}@exemple.test", secrets.token_urlsafe(18) + "#7a", uuid.uuid4(), uuid.uuid4()
        sql(c, "INSERT INTO users(id,email,full_name,password_hash,active,version) VALUES(:i,:e,:n,:h,true,1)", i=uid, e=email, n=f"Robot {slug[3:].title()}", h=hash_password(password))
        sql(c, "INSERT INTO school_memberships(id,school_id,user_id,active,version) VALUES(:i,:s,:u,true,1)", i=mid, s=sid, u=uid)
        a = sql(c, """INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,active,reason)
                      SELECT :u,id,:s,:m,true,'robot' FROM rbac_roles WHERE code=:c AND school_id IS NULL RETURNING id""", u=uid, s=sid, m=mid, c=role).scalar_one()
        section = "SECONDAIRE" if role in ("PREFET_ETUDES", "DIRECTEUR_ETUDES", "DIRECTEUR_DISCIPLINE") else None     # these roles exist for the secondaire only
        sql(c, "INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,:t,:v)", a=a, t="SECTION" if section else "SCHOOL", v=section)
        accounts[slug] = {"email": email, "password": password, "school_code": code}
    return accounts


def school_with_late_families(c) -> dict:
    """« Agent finance » (owner, 2026-12-23): three families late (one with two children, one that broke its promise), one in
    order, a cash desk left open yesterday with a receipt to print."""
    sid, yid, sec, cls, fee = (uuid.uuid4() for _ in range(5))
    code = "AGENT-" + uuid.uuid4().hex[:4].upper()
    sql(c, "INSERT INTO schools(id,code,name,city,province) VALUES(:i,:c,'ÉCOLE ROBOT DES FAMILLES','Lubumbashi','Haut-Katanga')", i=sid, c=code)
    GiveModules(PostgresSchoolModules(c)).at_creation(sid, finance=True, pedagogy=False)
    sql(c, "INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE')", i=yid, s=sid)
    sql(c, "INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,'PRIMAIRE','PRIMAIRE')", i=sec, s=sid)
    sql(c, "INSERT INTO school_classes(id,school_id,academic_year_id,section_id,reference_code,code,label) VALUES(:i,:s,:y,:x,'P1','1re A','1re A')", i=cls, s=sid, y=yid, x=sec)
    sql(c, "INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'SCOLARITE','Minerval','MONTHLY','CDF',false,true)", i=fee, s=sid)
    months = [("09", "Septembre", 1, "2026-09-30"), ("10", "Octobre", 2, "2026-10-31")]
    schedules = {m[0]: uuid.uuid4() for m in months}
    for month, label, order, due in months:
        sql(c, """INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
                  VALUES(:i,:s,:y,:c,:f,:p,:l,:o,:d,45000,'CDF')""", i=schedules[month], s=sid, y=yid, c=cls, f=fee, p=month, l=label, o=order, d=due)
    accounts = accounts_of(c, sid, code, {"ag_caissier": "CAISSIER", "ag_promoteur": "PROMOTEUR", "ag_questions": "PROMOTEUR"})
    member, cashier = sql(c, """SELECT m.id,u.id FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=:s AND u.email='robot-ag-caissier@exemple.test'""", s=sid).one()
    desk = uuid.uuid4()
    sql(c, "INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date,opened_at) VALUES(:i,:s,:m,CURRENT_DATE-1,now()-interval '1 day')", i=desk, s=sid, m=member)
    # family, phone, children, months already paid
    for name, phone, kids, paid in (("KITENGE", "0990000101", ("Alice", "Benoît"), 0), ("LUMUMBA", "0990000102", ("Chantal",), 1), ("MBUYI", None, ("David",), 0), ("NZUZI", "0990000104", ("Esther",), 2)):
        fam = uuid.uuid4()
        sql(c, "INSERT INTO families(id,school_id,code,display_name,phone) VALUES(:i,:s,:c,:n,:p)", i=fam, s=sid, c=f"F-{name}", n=f"Famille {name.title()}", p=phone)
        for k, first in enumerate(kids):
            pid, enr = uuid.uuid4(), uuid.uuid4()
            sql(c, """INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender,birth_date,birth_place)
                      VALUES(:i,:s,:f,:m,:l,'ROBOT',:fn,'F','2018-03-12','Lubumbashi')""", i=pid, s=sid, f=fam, m=f"R-{name}-{k}", l=name, fn=first)
            sql(c, "INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status,enrolled_on) VALUES(:i,:s,:st,:y,:c,'VALIDATED','2026-09-01')", i=enr, s=sid, st=pid, y=yid, c=cls)
            for month, label, order, due in months:
                done, ch = order <= paid, uuid.uuid4()
                sql(c, """INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date,fee_type_id,schedule_id)
                          VALUES(:i,:s,:e,:l,'CDF',45000,:p,'MONTHLY',:l,:o,:d,:f,:sch)""", i=ch, s=sid, e=enr, l=label, p=45000 if done else 0, o=order, d=due, f=fee, sch=schedules[month])
                if done and name == "NZUZI" and order == 1:
                    pay = uuid.uuid4()
                    sql(c, """INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key)
                              VALUES(:i,:s,:e,:d,:u,45000,'CDF',:r,:r)""", i=pay, s=sid, e=enr, d=desk, u=cashier, r=f"ROBOT-{pay.hex[:10]}")
                    sql(c, "INSERT INTO finance_payment_allocations(school_id,payment_id,charge_id,amount) VALUES(:s,:p,:c,45000)", s=sid, p=pay, c=ch)
        if name == "LUMUMBA":
            sql(c, """INSERT INTO finance_family_contacts(school_id,academic_year_id,family_id,outcome,promised_on,answered_at,created_by)
                      VALUES(:s,:y,:f,'PROMISE',CURRENT_DATE-2,now()-interval '9 days',:u)""", s=sid, y=yid, f=fam, u=cashier)
    return accounts


def school_that_calls_the_roll(c) -> dict:
    """« Présences » (owner, 2026-12-24): one teacher titular of a primaire and a secondaire class, one class without titular,
    and the calls of the last weeks for the register."""
    sid, yid = uuid.uuid4(), uuid.uuid4()
    code = "APPEL-" + uuid.uuid4().hex[:4].upper()
    sql(c, "INSERT INTO schools(id,code,name,city,province) VALUES(:i,:c,'ÉCOLE ROBOT DES PRÉSENCES','Lubumbashi','Haut-Katanga')", i=sid, c=code)
    GiveModules(PostgresSchoolModules(c)).at_creation(sid, finance=True, pedagogy=True)
    sql(c, "INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE')", i=yid, s=sid)
    accounts = accounts_of(c, sid, code, {"pr_titulaire": "ENSEIGNANT", "pr_etudes": "DIRECTEUR_ETUDES", "pr_admin": "ADMIN_SYSTEME_ECOLE", "pr_remplacant": "ENSEIGNANT"})
    open_pedagogy(c, sid, "ADMIN_SYSTEME_ECOLE", "pedagogy.attendance.read", "pedagogy.attendance.configure")
    member, user = sql(c, "SELECT m.id,u.id FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=:s AND u.email='robot-pr-titulaire@exemple.test'", s=sid).one()
    sections = {k: uuid.uuid4() for k in ("PRIMAIRE", "SECONDAIRE")}
    for k, i in sections.items():
        sql(c, "INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,:k,:k)", i=i, s=sid, k=k)
    for section, ref, label, titular in (("PRIMAIRE", "P1", "1re A", True), ("PRIMAIRE", "P2", "2e B", False), ("SECONDAIRE", "H4", "4e CG", True)):
        cls, pupils = uuid.uuid4(), []
        sql(c, "INSERT INTO school_classes(id,school_id,academic_year_id,section_id,reference_code,code,label) VALUES(:i,:s,:y,:x,:r,:l,:l)", i=cls, s=sid, y=yid, x=sections[section], r=ref, l=label)
        if titular:
            sql(c, "INSERT INTO pedagogy_class_titulars(class_id,school_id,membership_id) VALUES(:c,:s,:m)", c=cls, s=sid, m=member)
        names = ["ILUNGA", "KABAMBA", "LUKUSA", "MUTOMBO", "TSHIBANGU"]
        if label == "4e CG":                                               # a real class: 50 pupils to call in a few minutes
            names += [f"{a}{b}" for a in ("BAN", "MWE", "NGO", "SEN", "WAB") for b in ("DALA", "GISHA", "KOLO", "LEMBA", "MBUYU", "NDA", "PONGO", "SUKA", "TETA")]
            names += ["AMANI"]                                             # abandoned 8 days ago: not on the list any more
        for n, name in enumerate(names):
            fam, pid = uuid.uuid4(), uuid.uuid4(); pupils.append(pid)
            sql(c, "INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,:c,:n)", i=fam, s=sid, c=f"F-{ref}-{n}", n=f"Famille {name.title()}")
            sql(c, """INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender,birth_date,birth_place)
                      VALUES(:i,:s,:f,:m,:l,'ROBOT',:fn,'F','2014-03-12','Lubumbashi')""", i=pid, s=sid, f=fam, m=f"R-{ref}-{n}", l=name, fn="Alice")
            sql(c, "INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status,enrolled_on) VALUES(:i,:s,:st,:y,:c,'VALIDATED',CASE WHEN :late THEN CURRENT_DATE-10 ELSE DATE '2026-09-01' END)", i=uuid.uuid4(), s=sid, st=pid, y=yid, c=cls, late=name == "BANGISHA")
            if label == "2e B":
                before = cls
            if name == "NGOKOLO":                                          # to follow: absent four days, his mother has a telephone
                g = sql(c, "INSERT INTO guardians(id,school_id,full_name,phone,normalized_phone) VALUES(gen_random_uuid(),:s,'Maman Ngokolo','+243990000077','+243990000077') RETURNING id", s=sid).scalar_one()
                sql(c, "INSERT INTO family_guardians(school_id,family_id,guardian_id,role,is_primary) VALUES(:s,:f,:g,'MERE',true)", s=sid, f=fam, g=g)
            if name == "BANMBUYU":                                         # was in another class until 12 days ago
                sql(c, """INSERT INTO class_assignments(school_id,student_id,enrollment_id,class_id,effective_from,effective_until,reason)
                          SELECT school_id,student_id,id,:b,enrolled_on,CURRENT_DATE-12,'CLASS_CHANGE: Robot' FROM enrollments WHERE student_id=:p""", b=before, p=pid)
                sql(c, """INSERT INTO class_assignments(school_id,student_id,enrollment_id,class_id,effective_from,reason)
                          SELECT school_id,student_id,id,class_id,CURRENT_DATE-12,'CLASS_CHANGE: Robot' FROM enrollments WHERE student_id=:p""", p=pid)
            if name == "AMANI":
                sql(c, "INSERT INTO student_status_events(school_id,student_id,event_type,effective_date,reason) VALUES(:s,:p,'ABANDON',CURRENT_DATE-8,'Robot')", s=sid, p=pid)
                sql(c, "UPDATE students SET status='ABANDON' WHERE id=:p", p=pid)
        if label != "4e CG":
            continue
        # the periods of the year: the running one starts 7 days ago, so the conduct shows only what the robot does
        sql(c, "INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code) SELECT :c,:s,code FROM ref_classes WHERE cycle='HUMANITE' AND level_order=(SELECT max(level_order) FROM ref_classes) ORDER BY code LIMIT 1", c=cls, s=sid)
        cal = sql(c, """INSERT INTO pedagogy_calendars(school_id,academic_year_id,structure,status,validated_at) VALUES(:s,:y,'SEMESTRIEL','VALIDATED',now()) RETURNING id""", s=sid, y=yid).scalar_one()
        for order, (period, first, last) in enumerate((("P1", 80, 8), ("P2", 7, -20), ("EX1", -21, -25), ("P3", -26, -50), ("P4", -51, -75), ("EX2", -76, -80)), 1):
            sql(c, "INSERT INTO pedagogy_calendar_periods(calendar_id,school_id,code,sort_order,starts_on,ends_on) VALUES(:k,:s,:p,:o,CURRENT_DATE-:a,CURRENT_DATE-:b)",
                k=cal, s=sid, p=period, o=order, a=first, b=last)
        for n in range(8, 40):                                             # Monday to Friday, before the week the robot works on
            day = sql(c, "SELECT CURRENT_DATE-:n", n=n).scalar_one()
            if day.weekday() > 4 or day.isoformat() < "2026-09-01":
                continue
            roll = sql(c, """INSERT INTO attendance_rolls(school_id,academic_year_id,class_id,day,moment,taken_by,taken_at)
                             VALUES(:s,:y,:c,:d,'ENTRY',:u,now()) RETURNING id""", s=sid, y=yid, c=cls, d=day, u=user).scalar_one()
            for k, pid in enumerate(pupils):
                if (names[k] == "BANGISHA" and n > 10) or (names[k] == "BANMBUYU" and n > 12) or (names[k] == "AMANI" and n <= 8):
                    continue
                sql(c, "INSERT INTO attendance_marks(roll_id,school_id,student_id,status) VALUES(:r,:s,:p,:x)", r=roll, s=sid, p=pid,
                    x="ABSENT" if (n + k) % 9 == 0 or (names[k] == "NGOKOLO" and n < 14) else "LATE" if (n + k) % 7 == 0 else "PRESENT")
    return accounts


def platform_member(c, email: str, name: str) -> dict:
    """The second step of the sign-in is set up on the screen: each robot signs in with an account of its own."""
    password, uid = secrets.token_urlsafe(18) + "#7a", uuid.uuid4()
    sql(c, "INSERT INTO users(id,email,full_name,password_hash,active,is_platform_admin,version) VALUES(:i,:e,:n,:h,true,true,1)", i=uid, e=email, n=name, h=hash_password(password))
    a = sql(c, """INSERT INTO rbac_assignments(user_id,role_id,active,reason)
                  SELECT :u,id,true,'robot' FROM rbac_roles WHERE code='MANAGER_SYSTEME' AND kind='PLATFORM_STANDARD' AND status='ACTIVE' RETURNING id""", u=uid).scalar_one()
    sql(c, "INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,'PLATFORM',NULL)", a=a)
    return {"email": email, "password": password}


def platform_manager(c) -> dict:
    """« Organisations » (2026-12-26): who creates one. « Mot de passe perdu » (2026-12-27): who helps, and who is helped."""
    platform_member(c, "robot-oubli@exemple.test", "Robot Oubli")
    return {"pf_gestion": platform_member(c, "robot-gestion@exemple.test", "Robot Gestion"), "pf_secours": platform_member(c, "robot-secours@exemple.test", "Robot Secours"),
            "pf_ecoles": platform_member(c, "robot-ecoles@exemple.test", "Robot Écoles"),
            "pf_moteur": platform_member(c, "robot-moteur@exemple.test", "Robot Moteur")}


def school_of_an_organisation(c) -> None:
    """« Organisations » (2026-12-27): a school big enough for the dashboards — three levels, girls and boys, more than 10 % gone."""
    sid, yid, fam = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sql(c, "INSERT INTO schools(id,code,name,city,province) VALUES(:i,:c,'ÉCOLE ROBOT DU GROUPE','Goma','Nord-Kivu')", i=sid, c="GROUPE-" + uuid.uuid4().hex[:4].upper())
    sql(c, "INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE')", i=yid, s=sid)
    sql(c, "INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,'F-GROUPE','Famille du groupe')", i=fam, s=sid)
    number = 0
    for section, ref, label, girls, boys, gone in (("MATERNELLE", "M1", "1re maternelle", 9, 7, 0), ("PRIMAIRE", "P1", "1re A", 14, 11, 4), ("PRIMAIRE", "P1", "1re B", 10, 13, 3), ("PRIMAIRE", "P2", "2e A", 8, 10, 3)):
        found = sql(c, "SELECT id FROM school_sections WHERE school_id=:s AND code=:c", s=sid, c=section).scalar()
        if found is None:
            found = uuid.uuid4()
            sql(c, "INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,:c,:c)", i=found, s=sid, c=section)
        room = uuid.uuid4()
        sql(c, "INSERT INTO school_classes(id,school_id,academic_year_id,section_id,reference_code,code,label) VALUES(:i,:s,:y,:x,:r,:l,:l)", i=room, s=sid, y=yid, x=found, r=ref, l=label)
        for k in range(girls + boys):
            number += 1; pid = uuid.uuid4()
            sql(c, "INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender) VALUES(:i,:s,:f,:m,'GROUPE','ROBOT',:n,:g)",
                i=pid, s=sid, f=fam, m=f"GR-{number:03d}", n=f"Élève {number}", g="F" if k < girls else "M")
            sql(c, "INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id) VALUES(:i,:s,:p,:y,:c)", i=uuid.uuid4(), s=sid, p=pid, y=yid, c=room)
            if k % 5 == 0 and k // 5 < gone:
                sql(c, "INSERT INTO student_status_events(school_id,student_id,event_type,effective_date,reason) VALUES(:s,:p,'ABANDON','2026-10-12','robot')", s=sid, p=pid)


def school_with_a_portal(c) -> dict:
    """« Portail parents » (owner, 2026-12-25): a mother with two children in two classes, one of them late in his payments with
    two failures proclaimed; a neighbour, and a family without telephone."""
    sid, yid, fee, prog, desk = (uuid.uuid4() for _ in range(5))
    code = "PARENTS-" + uuid.uuid4().hex[:4].upper()
    sql(c, "INSERT INTO schools(id,code,name,city,province) VALUES(:i,:c,'ÉCOLE ROBOT DES PARENTS','Lubumbashi','Haut-Katanga')", i=sid, c=code)
    GiveModules(PostgresSchoolModules(c)).at_creation(sid, finance=True, pedagogy=True)
    sql(c, "INSERT INTO saas_entitlements(school_id,module_code,source,status,reason) VALUES(:s,'PARENT_PORTAL','MANUAL','ACTIVE','robot')", s=sid)
    sql(c, "INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE')", i=yid, s=sid)
    accounts = accounts_of(c, sid, code, {"pa_admin": "ADMIN_SYSTEME_ECOLE", "pa_discipline": "DIRECTEUR_DISCIPLINE", "pa_prof": "ENSEIGNANT"})
    prof = sql(c, "SELECT m.id FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=:s AND u.email='robot-pa-prof@exemple.test'", s=sid).scalar_one()
    member, user = sql(c, "SELECT m.id,u.id FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=:s AND u.email='robot-pa-admin@exemple.test'", s=sid).one()
    sql(c, "INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date) VALUES(:i,:s,:m,CURRENT_DATE)", i=desk, s=sid, m=member)
    sql(c, "INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled) VALUES(:i,:s,'SCOLARITE','Minerval','MONTHLY','CDF',false,true)", i=fee, s=sid)
    sql(c, "INSERT INTO tariffs(school_id,academic_year_id,fee_type_id,scope_type,scope_ref,effective_from,status,currency,amount) VALUES(:s,:y,:f,'SCHOOL','*','2026-09-01','ACTIVE','CDF',45000)", s=sid, y=yid, f=fee)
    policy, rule = uuid.uuid4(), uuid.uuid4()
    sql(c, "INSERT INTO finance_exigibility_policies(id,school_id,academic_year_id,version,status,effective_from,approved_at) VALUES(:i,:s,:y,1,'ACTIVE','2026-09-01',now())", i=policy, s=sid, y=yid)
    sql(c, "INSERT INTO finance_exigibility_rules(id,school_id,policy_id,fee_type_id,prior_mode) VALUES(:i,:s,:p,:f,'NOT_APPLICABLE')", i=rule, s=sid, p=policy, f=fee)
    sql(c, "INSERT INTO finance_exigibility_day_bands(school_id,rule_id,first_day,last_day,percent) VALUES(:s,:r,1,15,100),(:s,:r,16,24,50),(:s,:r,25,NULL,0)", s=sid, r=rule)
    ref = sql(c, "SELECT code FROM ref_classes WHERE code='1CG'").scalar_one()
    sql(c, "INSERT INTO pedagogy_programmes(id,school_id,academic_year_id,ref_class_code,structure,status,validated_at) VALUES(:i,:s,:y,:r,'SEMESTRIEL','VALIDATED',now())", i=prog, s=sid, y=yid, r=ref)
    courses = [r[0] for r in sql(c, "SELECT course_code FROM ref_programme_lines WHERE class_code='1CG' ORDER BY course_code LIMIT 6")]
    for n, course in enumerate(courses, 1):
        sql(c, """INSERT INTO pedagogy_programme_lines(programme_id,school_id,course_code,sort_order,source,mandatory,semester_structure,calculable,has_exam,max_p1,max_p2,max_ex1,max_p3,max_p4,max_ex2,max_p5,max_p6,max_ex3)
                  VALUES(:p,:s,:k,:n,'OFFICIEL',true,true,true,true,20,20,40,20,20,40,0,0,0)""", p=prog, s=sid, k=course, n=n)
    cal = sql(c, "INSERT INTO pedagogy_calendars(school_id,academic_year_id,structure,status,validated_at) VALUES(:s,:y,'SEMESTRIEL','VALIDATED',now()) RETURNING id", s=sid, y=yid).scalar_one()
    for order, (period, first, last) in enumerate((("P1", 80, 8), ("P2", 7, -20), ("EX1", -21, -25), ("P3", -26, -50), ("P4", -51, -75), ("EX2", -76, -80)), 1):
        sql(c, "INSERT INTO pedagogy_calendar_periods(calendar_id,school_id,code,sort_order,starts_on,ends_on) VALUES(:k,:s,:p,:o,CURRENT_DATE-:a,CURRENT_DATE-:b)", k=cal, s=sid, p=period, o=order, a=first, b=last)
    families = {}
    for name, who, phone in (("KALENGA", "Maman KALENGA", "0990000201"), ("MUKENDI", "Papa MUKENDI", "0990000202"), ("NGALULA", "Tante NGALULA", None)):
        families[name], g = uuid.uuid4(), uuid.uuid4()
        sql(c, "INSERT INTO families(id,school_id,code,display_name,phone) VALUES(:i,:s,:c,:n,:p)", i=families[name], s=sid, c=f"F-{name}", n=f"Famille {name.title()}", p=phone)
        sql(c, "INSERT INTO guardians(id,school_id,full_name,phone,normalized_phone) VALUES(:i,:s,:n,:p,:p)", i=g, s=sid, n=who, p=phone)
        sql(c, "INSERT INTO family_guardians(school_id,family_id,guardian_id,role,is_primary) VALUES(:s,:f,:g,'MERE',true)", s=sid, f=families[name], g=g)
    marks = {"Moïse": (14, 8, 6, 12, 15, 11), "Naomi": (16, 14, 13, 12, 15, 11), "Oscar": (10, 11, 12, 13, 14, 15), "Prisca": (18, 17, 16, 15, 14, 13)}
    for section, label, reference, linked, pupils in (("SECONDAIRE", "1re CG", "H1", True, (("KALENGA", "Moïse"), ("MUKENDI", "Oscar"), ("NGALULA", "Prisca"))), ("PRIMAIRE", "3e A", "P3", False, (("KALENGA", "Naomi"),))):
        sec, cls, lines = uuid.uuid4(), uuid.uuid4(), []
        sql(c, "INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,:k,:k)", i=sec, s=sid, k=section)
        sql(c, "INSERT INTO school_classes(id,school_id,academic_year_id,section_id,reference_code,code,label) VALUES(:i,:s,:y,:x,:r,:l,:l)", i=cls, s=sid, y=yid, x=sec, r=reference, l=label)
        if linked:
            sql(c, "INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code) VALUES(:c,:s,:r)", c=cls, s=sid, r=ref)
            for course in courses[:2]:
                sql(c, "INSERT INTO pedagogy_teaching_assignments(class_id,course_code,school_id,membership_id) VALUES(:c,:k,:s,:m)", c=cls, k=course, s=sid, m=prof)
        rolls = [sql(c, "INSERT INTO attendance_rolls(school_id,academic_year_id,class_id,day,moment,taken_by,taken_at) VALUES(:s,:y,:c,CURRENT_DATE-:n,'ENTRY',:u,now()) RETURNING id",
                     s=sid, y=yid, c=cls, n=n, u=user).scalar_one() for n in (1, 2, 3)]
        schedules = {}
        for order, (month, name, back) in enumerate((("10", "Octobre", 60), ("11", "Novembre", 32), ("06", "Juin", -170)), 1):
            schedules[month] = (uuid.uuid4(), name, order, back)
            sql(c, """INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
                      VALUES(:i,:s,:y,:c,:f,:p,:l,:o,CURRENT_DATE-:b,45000,'CDF')""", i=schedules[month][0], s=sid, y=yid, c=cls, f=fee, p=month, l=name, o=order, b=back)
        for k, (family, first) in enumerate(pupils):
            pid, enr = uuid.uuid4(), uuid.uuid4()
            sql(c, """INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender,birth_date,birth_place)
                      VALUES(:i,:s,:f,:m,:l,'ROBOT',:fn,'F','2014-03-12','Lubumbashi')""", i=pid, s=sid, f=families[family], m=f"P-{first}", l=family, fn=first)
            sql(c, "INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status,enrolled_on) VALUES(:i,:s,:st,:y,:c,'VALIDATED','2026-09-01')", i=enr, s=sid, st=pid, y=yid, c=cls)
            for month, (schedule, name, order, back) in schedules.items():
                paid = month == "10" or (month == "11" and first != "Moïse")
                charge = uuid.uuid4()
                sql(c, """INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,due_date,fee_type_id,schedule_id)
                          VALUES(:i,:s,:e,:l,'CDF',45000,:p,'MONTHLY',:l,:o,CURRENT_DATE-:b,:f,:sch)""", i=charge, s=sid, e=enr, l=name, p=45000 if paid else 0, o=order, b=back, f=fee, sch=schedule)
                if paid:
                    pay = uuid.uuid4()
                    sql(c, """INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key)
                              VALUES(:i,:s,:e,:d,:u,45000,'CDF',:r,:r)""", i=pay, s=sid, e=enr, d=desk, u=user, r=f"PA-{pay.hex[:8]}")
                    sql(c, "INSERT INTO finance_payment_allocations(school_id,payment_id,charge_id,amount) VALUES(:s,:p,:c,45000)", s=sid, p=pay, c=charge)
            for n, roll in enumerate(rolls):
                sql(c, "INSERT INTO attendance_marks(roll_id,school_id,student_id,status) VALUES(:r,:s,:p,:x)", r=roll, s=sid, p=pid, x="ABSENT" if first == "Moïse" and n == 0 else "LATE" if first == "Moïse" and n == 2 else "PRESENT")
            if linked:
                for course, value in zip(courses, marks[first]):
                    sql(c, """INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
                              VALUES(:s,:y,:c,:p,:k,'P1','NOTE',:v,20,:m)""", s=sid, y=yid, c=cls, p=pid, k=course, v=value, m=member)
                total = sum(marks[first])
                lines.append({"student_id": str(pid), "name": f"{family} ROBOT {first}", "sex": "F", "status": "CLASSE", "total": total, "maximum": 120, "percent": f"{total / 1.2:.1f}", "missing": [], "success": True})
        if linked:
            lines.sort(key=lambda x: -x["total"])
            for place, line in enumerate(lines, 1):
                line["place"] = place
            sql(c, "INSERT INTO pedagogy_proclamations(school_id,academic_year_id,class_id,column_code,snapshot,classified,non_classified) VALUES(:s,:y,:c,'P1',CAST(:j AS jsonb),3,0)",
                s=sid, y=yid, c=cls, j=json.dumps({"version": 1, "title": "", "year": "2026-2027", "date": "2026-11-30", "school": {"name": "", "address": "", "city": ""},
                                                "class": "", "section": "", "titular": "", "statistics": {}, "results": lines}))
    return accounts


def school_with_a_palmares(c) -> dict:
    """« Palmarès » (owner, 2026-12-27): the last days of a year — a maternelle, a primary and a secondary with two options, their
    results proclaimed but for one class, one class decided by the conseil. The names are invented."""
    sid, yid, fam = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    code = "PALMARES-" + uuid.uuid4().hex[:4].upper()
    sql(c, """INSERT INTO schools(id,code,name,address,city,province,phone,mineduc_code,commune,educational_province)
              VALUES(:i,:c,'ÉCOLE ROBOT DU PALMARÈS','Av. des Lauréats 3','Lubumbashi','Haut-Katanga','+243 990 000 778','7-710626','Kampemba','HAUT-KATANGA 1')""", i=sid, c=code)
    GiveModules(PostgresSchoolModules(c)).at_creation(sid, finance=False, pedagogy=True)
    sql(c, "INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2026-2027','2026-2027',CURRENT_DATE-300,CURRENT_DATE+5,'ACTIVE')", i=yid, s=sid)
    sql(c, "INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,'F-PALMARES','Famille du palmarès')", i=fam, s=sid)
    accounts = accounts_of(c, sid, code, {"pl_admin": "ADMIN_SYSTEME_ECOLE", "pl_prefet": "PREFET_ETUDES", "pl_teacher": "ENSEIGNANT"})
    open_pedagogy(c, sid, "ADMIN_SYSTEME_ECOLE", "pedagogy.grades.read")
    teacher = sql(c, "SELECT m.id FROM school_memberships m JOIN users u ON u.id=m.user_id WHERE m.school_id=:s AND u.email='robot-pl-teacher@exemple.test'", s=sid).scalar_one()
    humanities = [tuple(r) for r in sql(c, "SELECT DISTINCT ON (option_code) code,option_code FROM ref_classes WHERE cycle='HUMANITE' AND level_order=(SELECT max(level_order) FROM ref_classes) ORDER BY option_code LIMIT 2")]
    sections, number = {}, 0
    for section, label, reference, ref, option, percents in (
            ("MATERNELLE", "3e maternelle", "M3", "3MAT", None, (None,) * 12), ("PRIMAIRE", "5e A", "P5", "5PR", None, (84, 77, 77, 71, 66, 58, 51, 43)), ("PRIMAIRE", "5e B", "P5", "5PR", None, (91, 70, 62, 48)),
            ("SECONDAIRE", "4e Option A", "H4", humanities[0][0], "Option A", (88, 79, 73, 64, 57, 53, 49, 41)), ("SECONDAIRE", "4e Option B", "H4", humanities[1][0], "Option B", (82, 79, 68, 55, 45)),
            ("SECONDAIRE", "3e Option A", "H3", humanities[0][0], "Option A", ())):
        if section not in sections:
            sections[section] = uuid.uuid4()
            sql(c, "INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,:k,:l)", i=sections[section], s=sid, k=section, l=section.title())
        opt = None
        if option:
            opt = sql(c, """INSERT INTO school_options(school_id,section_id,code,label) SELECT :s,:x,upper(:l),:l WHERE NOT EXISTS (SELECT 1 FROM school_options WHERE school_id=:s AND label=:l) RETURNING id""",
                      s=sid, x=sections[section], l=option).scalar() or sql(c, "SELECT id FROM school_options WHERE school_id=:s AND label=:l", s=sid, l=option).scalar_one()
        cls = uuid.uuid4()
        sql(c, "INSERT INTO school_classes(id,school_id,academic_year_id,section_id,option_id,reference_code,code,label) VALUES(:i,:s,:y,:x,:o,:r,:l,:l)", i=cls, s=sid, y=yid, x=sections[section], o=opt, r=reference, l=label)
        sql(c, "INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code) VALUES(:c,:s,:r)", c=cls, s=sid, r=ref)
        sql(c, "INSERT INTO pedagogy_class_titulars(school_id,class_id,membership_id) VALUES(:s,:c,:m)", s=sid, c=cls, m=teacher)
        if section != "MATERNELLE":
            sql(c, """INSERT INTO pedagogy_programmes(id,school_id,academic_year_id,ref_class_code,structure,status,validated_at) SELECT gen_random_uuid(),:s,:y,code,structure,'VALIDATED',now() FROM ref_classes
                      WHERE code=:r AND NOT EXISTS (SELECT 1 FROM pedagogy_programmes WHERE school_id=:s AND academic_year_id=:y AND ref_class_code=:r)""", s=sid, y=yid, r=ref)
        lines, last = [], ("ABANDON",)
        for place, value in enumerate((*(percents or (None, None)), *last), 1):
            number += 1; pid = uuid.uuid4(); gone = value == "ABANDON"; sex = "F" if number % 2 else "M"; name = f"{('KABEYA', 'ILUNGA', 'MWAMBA', 'NGALULA', 'KASONGO', 'BANZA')[number % 6]} ROBOT Élève {number}"
            sql(c, "INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender,status) VALUES(:i,:s,:f,:m,:l,'ROBOT',:n,:g,:t)", i=pid, s=sid, f=fam, m=f"PL-{number:03d}", l=name.split()[0], n=f"Élève {number}", g=sex, t="ABANDON" if gone else "ACTIVE")
            sql(c, "INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status) VALUES(:i,:s,:p,:y,:c,'VALIDATED')", i=uuid.uuid4(), s=sid, p=pid, y=yid, c=cls)
            if isinstance(value, int):
                first = percents.index(value) + 1
                lines.append({"student_id": str(pid), "name": name, "sex": sex, "status": "CLASSE", "total": value * 10, "maximum": 1000, "percent": f"{value}.0", "place": first, "missing": [], "success": value >= 50})
        if lines:
            for column in ("P1", "TG"):
                snap = {"version": 1, "title": "", "year": "2026-2027", "date": "2027-06-28", "school": {"name": "", "address": "", "city": ""}, "class": label, "section": section.title(), "titular": "Robot Teacher", "statistics": {}, "results": lines}
                sql(c, "INSERT INTO pedagogy_proclamations(school_id,academic_year_id,class_id,column_code,snapshot,classified,non_classified) VALUES(:s,:y,:c,:k,CAST(:j AS jsonb),:n,0)", s=sid, y=yid, c=cls, k=column, j=json.dumps(snap), n=len(lines))
        if label == "4e Option A":
            decided = [{"student_id": x["student_id"], "name": x["name"], "decision": "REUSSITE" if x["total"] >= 550 else "REPECHAGE" if x["total"] >= 450 else "ECHEC", "repechage": ["Mathématiques"] if 450 <= x["total"] < 550 else []} for x in lines]
            second = [{"student_id": x["student_id"], "decision": "A_REUSSI" if k == 0 else "A_ECHOUE"} for k, x in enumerate(x for x in decided if x["decision"] == "REPECHAGE")]
            for turn, proposals in ((1, decided), (2, second)):
                sql(c, "INSERT INTO pedagogy_deliberations(school_id,academic_year_id,class_id,round,criteria,proposals) VALUES(:s,:y,:c,:r,'{}',CAST(:p AS jsonb))", s=sid, y=yid, c=cls, r=turn, p=json.dumps(proposals))
    last_year_of(c, sid, fam, sections["PRIMAIRE"])
    return accounts


def last_year_of(c, sid, fam, section) -> None:
    """The year before, closed: a 4e of 12 (eight are in 5e A today, one left in the first days, one in the last) and a 6e of 5, the
    last class of that school then. Organisations set it beside this year."""
    yid = uuid.uuid4()
    sql(c, "INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status) VALUES(:i,:s,'2025-2026','2025-2026',CURRENT_DATE-665,CURRENT_DATE-305,'CLOSED')", i=yid, s=sid)
    back = [r[0] for r in sql(c, "SELECT e.student_id FROM enrollments e JOIN school_classes k ON k.id=e.class_id JOIN students s ON s.id=e.student_id WHERE k.school_id=:s AND k.label='5e A' ORDER BY s.matricule LIMIT 8", s=sid)]
    for label, reference, ref, pupils, percents in (("4e A", "P4", "4PR", [*back, None, None, None, None], (81, 72, 69, 63, 55, 52, 47, 44, 41, 58)), ("6e A", "P6", "6PR", [None] * 5, (75, 66, 54, 51, 38))):
        cls, lines = uuid.uuid4(), []
        sql(c, "INSERT INTO school_classes(id,school_id,academic_year_id,section_id,reference_code,code,label) VALUES(:i,:s,:y,:x,:r,:l,:l)", i=cls, s=sid, y=yid, x=section, r=reference, l=label)
        sql(c, "INSERT INTO pedagogy_class_links(class_id,school_id,ref_class_code) VALUES(:c,:s,:r)", c=cls, s=sid, r=ref)
        for n, pid in enumerate(pupils):
            if pid is None:
                pid = uuid.uuid4()
                sql(c, "INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender) VALUES(:i,:s,:f,:m,'ANCIEN','ROBOT',:n,:g)", i=pid, s=sid, f=fam, m=f"PLA-{label[0]}{n:02d}", n=f"Élève {n}", g="FM"[n % 2])
            sql(c, "INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status) VALUES(gen_random_uuid(),:s,:p,:y,:c,'VALIDATED')", s=sid, p=pid, y=yid, c=cls)
            if n >= len(percents):
                sql(c, "INSERT INTO student_status_events(school_id,student_id,event_type,effective_date,reason) VALUES(:s,:p,'ABANDON',CURRENT_DATE-:d,'essai')", s=sid, p=pid, d=600 if n == len(percents) else 310)
            else:
                lines.append({"student_id": str(pid), "name": f"ANCIEN ROBOT Élève {n}", "sex": "FM"[n % 2], "status": "CLASSE", "total": percents[n] * 10, "maximum": 1000, "percent": f"{percents[n]}.0", "place": n + 1, "missing": [], "success": percents[n] >= 50})
        snap = {"version": 1, "title": "", "year": "2025-2026", "date": "2026-06-28", "school": {"name": "", "address": "", "city": ""}, "class": label, "section": "Primaire", "titular": "", "statistics": {}, "results": lines}
        sql(c, "INSERT INTO pedagogy_proclamations(school_id,academic_year_id,class_id,column_code,snapshot,classified,non_classified) VALUES(:s,:y,:c,'TG',CAST(:j AS jsonb),:n,0)", s=sid, y=yid, c=cls, j=json.dumps(snap), n=len(lines))


def main(out_path: Path) -> None:
    sid, yid = uuid.uuid4(), uuid.uuid4()
    code = "ROBOT-" + uuid.uuid4().hex[:4].upper()
    out: dict = {"school": NAME, "accounts": {}, "classes": {}, "typed": {}, "left_missing": {},
                 "prefet_classes": ["1re CG A"], "titulaire_proclaims": ["1re A"],
                 "deliberation": {"class": "2e CG", "owes_fees": OWES_FEES, "raised": sorted(WEAK_FIRST), "echec": "DIKA", "repechage": "ELIKIA",
                                  "repechage_fail": "FARAJA"},
                 "model_change": {"class": "3e CG"}, "e13": {"class": "4e CG", "percents": E13, "centre": "40213"},
                 "marks": {"class": "1re CG B"}, "cancel": {"proclaim": "1re CG B", "deliberation": "2e CG B", "e13": "4e CG B",
                 "e13_percents": {"TAMBWE": 66, "UMBA": 58, "VITA": 51}},
                 "reprise": {"class": "1re CG C"},
                 "late": {"class": "1re CG D", "pupil": "TARDIF"}, "move": {"from": "1re CG D", "to": "1re CG A", "pupil": "CHANGE"},
                 "primary": {"class": "2e A", "exam_missed": "EBONGO"}}
    with ENGINE.begin() as c:
        sql(c, """INSERT INTO schools(id,code,name,address,city,province,phone,email,mineduc_code,commune,educational_province)
                  VALUES(:i,:c,:n,'Av. du Robot 7','Lubumbashi','Haut-Katanga','+243 990 000 777','robot@exemple.test',
                         '7-710625','Kampemba','HAUT-KATANGA 1')""", i=sid, c=code, n=NAME)
        GiveModules(PostgresSchoolModules(c)).v1(sid)
        sql(c, "INSERT INTO saas_entitlements(school_id,module_code,source,status,reason) VALUES(:s,'ACADEMIC','MANUAL','ACTIVE','robot bulletins')", s=sid)
        sql(c, """INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status)
                  VALUES(:i,:s,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE')""", i=yid, s=sid)
        sections, classes, options = {}, {}, {}
        for sec, label, level, option in CLASSES:
            if sec not in sections:
                sections[sec] = uuid.uuid4()
                sql(c, "INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,:c,:c)", i=sections[sec], s=sid, c=sec)
            opt = None
            if option and option not in options:
                options[option] = uuid.uuid4()
                sql(c, "INSERT INTO school_options(id,school_id,section_id,code,label) VALUES(:i,:s,:sec,:c,:c)", i=options[option], s=sid, sec=sections[sec], c=option)
            opt = options.get(option)
            classes[label] = uuid.uuid4()
            sql(c, """INSERT INTO school_classes(id,school_id,academic_year_id,section_id,option_id,reference_code,code,label)
                      VALUES(:i,:s,:y,:sec,:o,:r,:c,:c)""", i=classes[label], s=sid, y=yid, sec=sections[sec], o=opt, r=level, c=label)
        pupils: dict = {}
        for label, kids in PUPILS.items():
            for last, first, gender, share in kids:
                fam, pid = uuid.uuid4(), uuid.uuid4()
                sql(c, "INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,:c,:n)", i=fam, s=sid, c=f"F-{last}", n=f"Famille {last.title()}")
                sql(c, """INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender,birth_date,birth_place)
                          VALUES(:i,:s,:f,:m,:l,'ROBOT',:fn,:g,'2015-03-12','Lubumbashi')""", i=pid, s=sid, f=fam, m=f"R-{last}", l=last, fn=first, g=gender)
                sql(c, """INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status,enrolled_on)
                          VALUES(:i,:s,:st,:y,:c,'VALIDATED',:d)""", i=uuid.uuid4(), s=sid, st=pid, y=yid, c=classes[label], d=LATE.get(last, "2026-09-01"))
                pupils[(label, last)] = (pid, share)
        actors = {}
        for slug, (role, scope_type, scope_value) in ROLES.items():
            email, password = f"robot-{slug}@exemple.test", secrets.token_urlsafe(18) + "#7a"
            uid, mid = uuid.uuid4(), uuid.uuid4()
            sql(c, "INSERT INTO users(id,email,full_name,password_hash,active,version) VALUES(:i,:e,:n,:h,true,1)",
                i=uid, e=email, n=f"Robot {role.replace('_', ' ').title()}", h=hash_password(password))
            sql(c, "INSERT INTO school_memberships(id,school_id,user_id,active,version) VALUES(:i,:s,:u,true,1)", i=mid, s=sid, u=uid)
            rid = sql(c, "SELECT id FROM rbac_roles WHERE code=:c AND school_id IS NULL", c=role).scalar_one()
            a = sql(c, """INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,active,reason)
                          VALUES(:u,:r,:s,:m,true,'robot bulletins') RETURNING id""", u=uid, r=rid, s=sid, m=mid).scalar_one()
            sql(c, "INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,:t,:v)", a=a, t=scope_type, v=scope_value)
            caps = set(REG["standard_roles"][role]["capabilities"])
            caps |= {ALIAS[x] for x in caps if x in ALIAS}
            actors[slug] = ActorContext(user_id=uid, school_id=sid, membership_id=mid, permissions=frozenset(caps),
                                        capability_scopes=tuple((x, "SCHOOL", None) for x in sorted(caps)))   # set-up only, whole school
            out["accounts"][slug] = {"email": email, "password": password, "school_code": code}

    with ENGINE.begin() as c:
        out["accounts"].update(school_without_finance(c))
        out["accounts"].update(school_with_late_families(c))
        out["accounts"].update(school_that_calls_the_roll(c))
        out["accounts"].update(school_with_a_portal(c))
        out["accounts"].update(school_with_a_palmares(c))
        out["accounts"].update(platform_manager(c))
        school_of_an_organisation(c)

    # The direction's set-up through the real API, school-wide as in the CI tests (préfet + primary director's work).
    app = create_app()
    current = {"a": actors["prefet"]}
    app.dependency_overrides[require_school_actor] = lambda: current["a"]
    with TestClient(app, raise_server_exceptions=False) as api:
        def ok(r, what):
            assert r.status_code in (200, 201), f"{what} : {r.status_code} {r.text[:300]}"
            return r.json()
        ok(api.post("/api/v1/pedagogy/class-links/accept-suggestions"), "classes reliées")
        ok(api.post("/api/v1/pedagogy/programmes/adopt-official", json={}), "programmes officiels")
        for cal in ok(api.get("/api/v1/pedagogy/calendars"), "calendriers")["calendars"]:
            ok(api.put(f"/api/v1/pedagogy/calendars/{cal['structure']}", json={"periods": [{k: p[k] for k in ("code", "starts_on", "ends_on")} for p in cal["periods"]]}), "calendrier")
            ok(api.post(f"/api/v1/pedagogy/calendars/{cal['structure']}/validate"), "calendrier validé")
        teacher = str(actors["titulaire"].membership_id)
        for label, cid in classes.items():
            ok(api.post(f"/api/v1/pedagogy/teaching/{cid}/assign-all", json={"membership_id": teacher}), f"cours de la {label}")
            ok(api.put(f"/api/v1/pedagogy/teaching/{cid}/titular", json={"membership_id": teacher}), f"titulaire de la {label}")

    with ENGINE.begin() as c:
        for label, cid in classes.items():
            lines = sql(c, """SELECT l.course_code,k.label,l.calculable,l.taught,l.max_p1,l.max_p2,l.max_ex1,l.max_p3,l.max_p4,l.max_ex2,l.max_p5,l.max_p6,l.max_ex3
                FROM pedagogy_programme_lines l JOIN ref_courses k ON k.code=l.course_code
                JOIN pedagogy_programmes p ON p.id=l.programme_id JOIN pedagogy_class_links lk ON lk.ref_class_code=p.ref_class_code AND lk.school_id=p.school_id
                WHERE lk.class_id=:c AND p.status='VALIDATED' AND l.taught ORDER BY l.sort_order""", c=cid).mappings().all()
            calc = [x for x in lines if x["calculable"] and (x["max_p1"] or 0) > 0]
            assert len(calc) >= 5, f"{label} : programme officiel absent ({len(calc)} cours)"
            ref = sql(c, "SELECT ref_class_code FROM pedagogy_class_links WHERE class_id=:c", c=cid).scalar_one()
            out["classes"][label] = {"id": str(cid), "ref": ref, "courses": len(calc), "pupils": [k[0] for k in PUPILS[label]],
                                     "course_labels": [x["label"] for x in calc]}
            # the whole year: every column (semesters P1…EX2, trimesters P1…EX3); else the 1st period only
            columns = tuple(gd.COLUMN_OF.items()) if label in FULL_YEAR else (("P1", "max_p1"),)
            for last, *_ in PUPILS[label]:
                if label == "1re CG C":
                    break                         # the school starts EduSync now: every past mark is still on paper
                if last in LATE:
                    continue                      # arrived after the 1st period: no mark of it yet
                pid, share = pupils[(label, last)]
                for i, line in enumerate(lines if label in FULL_YEAR else calc):
                    if label == "1re CG B" and (i == 1 or (i == 2 and last == PUPILS[label][0][0])):
                        continue                  # course 2 empty for the pasted column; one empty cell for the catch-up
                    if label not in FULL_YEAR and i == 0 and (label, last) in (TYPED, LEFT_MISSING):
                        key = "typed" if (label, last) == TYPED else "left_missing"
                        out[key] = {"class": label, "class_id": str(cid), "pupil": last, "student_id": str(pid), "course_code": line["course_code"],
                                    "course_label": line["label"], "max": int(line["max_p1"]), "value": int(line["max_p1"]) * 3 // 4}
                        continue
                    r = share - (.12 if i == 0 and last in WEAK_FIRST else 0)
                    for per, col in columns:
                        mx = int(line[col] or 0)
                        if not mx:
                            continue
                        missed = (label, last) == EXAM_MISSED and per == "EX1" and i == 0
                        sql(c, """INSERT INTO pedagogy_grades(school_id,academic_year_id,class_id,student_id,course_code,period_code,status,value,max_value,entered_by)
                                  VALUES(:s,:y,:c,:st,:k,:p,:status,:v,:mx,:m)""", s=sid, y=yid, c=cid, st=pid, k=line["course_code"], p=per,
                            status="ABSENT" if missed else "NOTE", v=None if missed else min(mx, round(mx * r)), mx=mx,
                            m=actors["titulaire"].membership_id)
        # the financial rule needs a real debt: ATOU's minerval of September is overdue
        enr = sql(c, "SELECT e.id FROM enrollments e JOIN students s ON s.id=e.student_id WHERE e.school_id=:s AND s.last_name=:l",
                  s=sid, l=OWES_FEES).scalar_one()
        sql(c, """INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,due_date)
                  VALUES(:i,:s,:e,'Minerval — Septembre','CDF',50000,10000,'2026-09-30')""", i=uuid.uuid4(), s=sid, e=enr)
        out["pupil_ids"] = {last: str(pid) for (label, last), (pid, _) in pupils.items()}
        m = out["classes"]["1re CG B"]
        out["marks"].update({"pupils": m["pupils"], "absent_course": m["course_labels"][0], "paste_course": m["course_labels"][1],
                             "catch_up_course": m["course_labels"][2], "catch_up_pupil": m["pupils"][0], "conflict_course": m["course_labels"][3]})
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"École robot bulletins {code} : " + ", ".join(f"{k} ({v['ref']}, {v['courses']} cours)" for k, v in out["classes"].items()))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
