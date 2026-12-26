"""Essai de charge « 120 écoles » — données FICTIVES dans une base PostgreSQL jetable (propriétaire, 20/12/2026 :
« il faut essayer cette charge de plus de 100 écoles »).

Par école : 4 comptes (caissier, gestionnaire, promoteur, secrétariat), 2 sections, 16 classes, des élèves inventés
(2 par famille), le minerval et les frais connexes de septembre à juin, et les paiements déjà faits depuis septembre.
Chaque élève et chaque famille porte la marque de son école (« ZQ037 ») : le robot la cherche dans chaque réponse, une
marque étrangère = des données d'une autre école ont été montrées.

    CI=true python tools/ci/load_schools_seed.py comptes.json [écoles=120] [élèves par école=500]

Refuse toute base qui n'est pas sur 127.0.0.1 / localhost, et exige CI=true.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

URL = os.environ["EDUSYNC_OWNER_DATABASE_URL"]
assert os.environ.get("CI") == "true", "CI jetable seulement"
assert "@127.0.0.1" in URL or "@localhost" in URL, "Base distante interdite"

from sqlalchemy import create_engine, text  # noqa: E402

from edusync.modules.school_modules.application.service import grant_v1_modules  # noqa: E402
from edusync.shared.infrastructure.security import hash_password  # noqa: E402

ROLES = {"caissier": "CAISSIER", "gest": "GESTIONNAIRE", "promoteur": "PROMOTEUR", "secretaire": "SECRETARIAT"}
LAST = ["KABONGO", "MUTOMBO", "ILUNGA", "KASONGO", "MWAMBA", "NGOY", "BANZA", "TSHIBANDA", "KALALA", "MUKENDI", "KAZADI", "LUKUSA",
        "MBUYI", "NTUMBA", "KABEYA", "MULUMBA", "KAPINGA", "TSHILOMBO", "NSENGA", "KYUNGU"]
FIRST = ["Amani", "Bora", "Chiku", "Dunia", "Eza", "Fahari", "Gloire", "Hope", "Imani", "Jolie", "Kito", "Lumbu", "Malaika", "Neema",
         "Olive", "Pendo", "Rehema", "Safi", "Tumaini", "Upendo", "Wema"]

# Deterministic ids (md5 of a readable name): every INSERT is set-based, more than a million rows in a few minutes.
SCHOOLS = """INSERT INTO schools(id,code,name,address,city,province,phone,email)
    SELECT md5('school'||i)::uuid,'CHARGE-'||lpad(i::text,3,'0'),'ÉCOLE DE CHARGE ZQ'||lpad(i::text,3,'0'),'Av. de la Charge '||i,
           'Lubumbashi','Haut-Katanga','+243 990 000 000','charge@exemple.test' FROM generate_series(1,:n) i"""
ACCOUNTS = [
    """INSERT INTO users(id,email,full_name,password_hash,active,version)
        SELECT md5('user'||i||r.slug)::uuid,r.slug||i||'@charge.exemple.test','Charge '||r.slug||' ZQ'||lpad(i::text,3,'0'),:h,true,1
          FROM generate_series(1,:n) i, load_roles r""",
    """INSERT INTO school_memberships(id,school_id,user_id,active,version)
        SELECT md5('mem'||i||r.slug)::uuid,md5('school'||i)::uuid,md5('user'||i||r.slug)::uuid,true,1 FROM generate_series(1,:n) i, load_roles r""",
    """INSERT INTO rbac_assignments(id,user_id,role_id,school_id,membership_id,active,reason)
        SELECT md5('asg'||i||r.slug)::uuid,md5('user'||i||r.slug)::uuid,(SELECT id FROM rbac_roles WHERE code=r.role AND school_id IS NULL),
               md5('school'||i)::uuid,md5('mem'||i||r.slug)::uuid,true,'essai de charge' FROM generate_series(1,:n) i, load_roles r""",
    """INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value)
        SELECT md5('asg'||i||r.slug)::uuid,'SCHOOL',NULL FROM generate_series(1,:n) i, load_roles r""",
]
HISTORY = [
    ("années", """INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status)
        SELECT md5('year'||i)::uuid,md5('school'||i)::uuid,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE' FROM generate_series(1,:n) i"""),
    ("sections", """INSERT INTO school_sections(id,school_id,code,label)
        SELECT md5('sec'||i||s)::uuid,md5('school'||i)::uuid,s,s FROM generate_series(1,:n) i, unnest(ARRAY['PRIMAIRE','SECONDAIRE']) s"""),
    ("classes", """INSERT INTO school_classes(id,school_id,academic_year_id,section_id,code,label)
        SELECT md5('class'||i||'-'||k)::uuid,md5('school'||i)::uuid,md5('year'||i)::uuid,
               md5('sec'||i||CASE WHEN k<=8 THEN 'PRIMAIRE' ELSE 'SECONDAIRE' END)::uuid,'C'||k,'Classe '||k
          FROM generate_series(1,:n) i, generate_series(1,16) k"""),
    ("frais", """INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled)
        SELECT md5('fee'||i||f.code)::uuid,md5('school'||i)::uuid,f.code,f.label,'MONTHLY','CDF',false,true FROM generate_series(1,:n) i, load_fees f"""),
    ("tarifs", """INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
        SELECT md5('sch'||i||'-'||k||f.code||m.o)::uuid,md5('school'||i)::uuid,md5('year'||i)::uuid,md5('class'||i||'-'||k)::uuid,
               md5('fee'||i||f.code)::uuid,m.code,m.label,m.o,m.due,f.amount,'CDF'
          FROM generate_series(1,:n) i, generate_series(1,16) k, load_fees f, load_months m"""),
    ("familles", """INSERT INTO families(id,school_id,code,display_name)
        SELECT md5('fam'||i||'-'||f)::uuid,md5('school'||i)::uuid,'F-'||f,'Famille '||(CAST(:last AS text[]))[1+f%20]||' ZQ'||lpad(i::text,3,'0')
          FROM generate_series(1,:n) i, generate_series(0,(:p-1)/2) f"""),
    ("élèves", """INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender)
        SELECT md5('pupil'||i||'-'||p)::uuid,md5('school'||i)::uuid,md5('fam'||i||'-'||(p/2))::uuid,'C'||lpad(i::text,3,'0')||'-'||p,
               (CAST(:last AS text[]))[1+(p/2)%20],'ZQ'||lpad(i::text,3,'0'),(CAST(:first AS text[]))[1+p%21],CASE WHEN p%2=0 THEN 'M' ELSE 'F' END
          FROM generate_series(1,:n) i, generate_series(0,:p-1) p"""),
    ("inscriptions", """INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status,enrolled_on)
        SELECT md5('enr'||i||'-'||p)::uuid,md5('school'||i)::uuid,md5('pupil'||i||'-'||p)::uuid,md5('year'||i)::uuid,
               md5('class'||i||'-'||(1+p%16))::uuid,'VALIDATED','2026-09-01' FROM generate_series(1,:n) i, generate_series(0,:p-1) p"""),
    # already paid since September: 1 to 4 months according to the pupil
    ("obligations", """INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,paid_amount,periodicity,period_label,period_order,
                                                  due_date,sequence_group,sequence_order,fee_type_id,schedule_id)
        SELECT md5('ch'||i||'-'||p||f.code||m.o)::uuid,md5('school'||i)::uuid,md5('enr'||i||'-'||p)::uuid,f.label||' — '||m.label,'CDF',f.amount,
               CASE WHEN m.o<=1+p%4 THEN f.amount ELSE 0 END,'MONTHLY',m.label,m.o,m.due,'MONTHLY:SCOLARITE',m.o,md5('fee'||i||f.code)::uuid,
               md5('sch'||i||'-'||(1+p%16)||f.code||m.o)::uuid
          FROM generate_series(1,:n) i, generate_series(0,:p-1) p, load_fees f, load_months m"""),
    ("anciennes caisses", """INSERT INTO finance_cash_sessions(id,school_id,membership_id,business_date,opened_at,closed_at,status,counted_cdf,counted_usd)
        SELECT md5('cash'||i)::uuid,md5('school'||i)::uuid,md5('mem'||i||'caissier')::uuid,'2026-12-01','2026-12-01 07:00','2026-12-01 16:00','CLOSED',0,0
          FROM generate_series(1,:n) i"""),
    ("anciens paiements", """INSERT INTO finance_payments(id,school_id,enrollment_id,cash_session_id,actor_user_id,amount,currency,receipt_number,idempotency_key,created_at)
        SELECT md5('pay'||i||'-'||p||'-'||m.o)::uuid,md5('school'||i)::uuid,md5('enr'||i||'-'||p)::uuid,md5('cash'||i)::uuid,
               md5('user'||i||'caissier')::uuid,35000,'CDF','REC-2026-'||lpad((p*4+m.o)::text,6,'0'),'histoire-'||p||'-'||m.o,m.due+interval '9 hours'
          FROM generate_series(1,:n) i, generate_series(0,:p-1) p, load_months m WHERE m.o<=1+p%4"""),
    ("anciennes affectations", """INSERT INTO finance_payment_allocations(school_id,payment_id,charge_id,amount)
        SELECT md5('school'||i)::uuid,md5('pay'||i||'-'||p||'-'||m.o)::uuid,md5('ch'||i||'-'||p||f.code||m.o)::uuid,f.amount
          FROM generate_series(1,:n) i, generate_series(0,:p-1) p, load_fees f, load_months m WHERE m.o<=1+p%4"""),
    ("compteurs de reçus", """INSERT INTO finance_receipt_sequences(school_id,year,last_number)
        SELECT md5('school'||i)::uuid,extract(year FROM CURRENT_DATE)::int,:p*4+4 FROM generate_series(1,:n) i"""),
]


def only(q: str, values: dict) -> dict:
    """The parameters this statement really names (« ::uuid » is a cast, not a parameter)."""
    names = set(re.findall(r"(?<!:):([a-z]+)\b", q))
    return {k: v for k, v in values.items() if k in names}


def main(out: Path, schools: int, pupils: int) -> None:
    engine = create_engine(URL, future=True)
    password = secrets.token_urlsafe(18) + "#7a"
    values = {"n": schools, "p": pupils, "last": LAST, "first": FIRST, "h": hash_password(password)}
    with engine.begin() as c:
        c.execute(text("""CREATE TEMP TABLE load_months AS SELECT o::int o, lpad((1+(o+7)%12)::text,2,'0') code,
            (ARRAY['Septembre','Octobre','Novembre','Décembre','Janvier','Février','Mars','Avril','Mai','Juin'])[o] label,
            (date '2026-09-01'+make_interval(months=>o-1))::date due FROM generate_series(1,10) o"""))
        c.execute(text("""CREATE TEMP TABLE load_fees AS SELECT * FROM (VALUES('MINERVAL','Minerval',30000),
            ('FRAIS_CONNEXES','Frais connexes',5000)) f(code,label,amount)"""))
        c.execute(text("CREATE TEMP TABLE load_roles(slug text,role text)"))
        c.execute(text("INSERT INTO load_roles VALUES(:s,:r)"), [{"s": s, "r": r} for s, r in ROLES.items()])
        c.execute(text(SCHOOLS), {"n": schools})
        for i in c.execute(text("SELECT id FROM schools WHERE code LIKE 'CHARGE-%'")).scalars().all():
            grant_v1_modules(c, i)
        for q in ACCOUNTS:
            c.execute(text(q), only(q, values))
        # Bulk history only: triggers and foreign keys are skipped here, then the whole is checked just below.
        c.execute(text("SET LOCAL session_replication_role=replica"))
        for label, q in HISTORY:
            t = time.perf_counter()
            n = c.execute(text(q), only(q, values)).rowcount
            print(f"{label:<24}{n:>10}  {time.perf_counter() - t:6.1f} s", flush=True)
        bad = c.execute(text("""SELECT count(*) FROM finance_charges fc LEFT JOIN (SELECT charge_id,sum(amount) a FROM finance_payment_allocations GROUP BY 1) x
                                  ON x.charge_id=fc.id WHERE fc.paid_amount<>coalesce(x.a,0)""")).scalar_one()
        orphans = c.execute(text("""SELECT
             (SELECT count(*) FROM finance_charges x LEFT JOIN enrollments e ON e.id=x.enrollment_id LEFT JOIN fee_schedules s ON s.id=x.schedule_id
               WHERE e.id IS NULL OR s.id IS NULL)
            +(SELECT count(*) FROM enrollments x LEFT JOIN students s ON s.id=x.student_id LEFT JOIN school_classes k ON k.id=x.class_id
               WHERE s.id IS NULL OR k.id IS NULL)
            +(SELECT count(*) FROM students x LEFT JOIN families f ON f.id=x.family_id WHERE f.id IS NULL)""")).scalar_one()
        assert bad == 0 and orphans == 0, f"données de départ incohérentes : {bad} soldes, {orphans} liens"
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM ANALYZE"))
    out.write_text(json.dumps({"password": password, "schools": schools, "pupils": pupils, "roles": list(ROLES)}), encoding="utf-8")
    print(f"{schools} écoles, {schools * pupils} élèves, {schools * len(ROLES)} comptes")


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 120, int(sys.argv[3]) if len(sys.argv) > 3 else 500)
