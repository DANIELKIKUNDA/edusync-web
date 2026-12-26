"""Robot PDF — école d'essai FICTIVE dans une base PostgreSQL jetable (propriétaire, 09/12/2026).

Crée « ÉCOLE ROBOT EDUSYNC » avec une identité complète (adresse, téléphone, e-mail), deux sections, trois classes, six
élèves inventés, le minerval et les frais connexes de septembre à décembre, quelques paiements encaissés par la vraie API,
et un compte par rôle contrôlé (gestionnaire, responsable financier, caissier) avec un mot de passe NEUF tiré au hasard.
Les comptes sont écrits dans le fichier donné en argument (dossier temporaire du runner, jamais dans le dépôt).

    CI=true python tools/ci/pdf_robot_seed.py "$RUNNER_TEMP/robot-accounts.json"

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

ROOT = Path(__file__).resolve().parents[2]
REG = json.loads((ROOT / "contracts/CAPABILITY_REGISTRY.json").read_text(encoding="utf-8"))
ALIAS = {c["code"]: c["alias_of"] for c in REG["capabilities"] if c.get("alias_of")}
ENGINE = create_engine(URL, future=True)
NAME = "ÉCOLE ROBOT EDUSYNC"
IDENTITY = {"address": "Av. du Robot 7", "city": "Lubumbashi", "province": "Haut-Katanga", "phone": "+243 990 000 777",
            "email": "robot@exemple.test"}
ROLES = {"gest": "GESTIONNAIRE", "rf": "RESPONSABLE_FINANCE", "caissier": "CAISSIER"}
PUPILS = [("PRIMAIRE", "1A", "KABONGO", "Amani", "M"), ("PRIMAIRE", "1A", "MUTOMBO", "Bora", "F"), ("PRIMAIRE", "2A", "ILUNGA", "Chiku", "F"),
          ("SECONDAIRE", "7A", "KASONGO", "Dunia", "M"), ("SECONDAIRE", "7A", "MWAMBA", "Eza", "F"), ("SECONDAIRE", "7A", "NGOY", "Fahari", "M")]
MONTHS = [("Septembre", 1, "2026-09-01"), ("Octobre", 2, "2026-10-01"), ("Novembre", 3, "2026-11-01"), ("Décembre", 4, "2026-12-01")]
FEES = [("MINERVAL", "Minerval", 30000), ("FRAIS_CONNEXES", "Frais connexes", 5000)]


def sql(cx, q: str, **p):
    return cx.execute(text(q), p)


def main(out_path: Path) -> None:
    sid, yid = uuid.uuid4(), uuid.uuid4()
    code = "ROBOT-" + uuid.uuid4().hex[:4].upper()
    accounts: dict = {"school": NAME, "hints": [IDENTITY["address"], IDENTITY["phone"]], "accounts": {}}
    enrollments: list[tuple] = []
    with ENGINE.begin() as c:
        sql(c, """INSERT INTO schools(id,code,name,address,city,province,phone,email)
                  VALUES(:i,:c,:n,:a,:ci,:p,:ph,:e)""", i=sid, c=code, n=NAME, a=IDENTITY["address"], ci=IDENTITY["city"],
            p=IDENTITY["province"], ph=IDENTITY["phone"], e=IDENTITY["email"])
        GiveModules(PostgresSchoolModules(c)).v1(sid)
        sql(c, """INSERT INTO academic_years(id,school_id,code,label,start_date,end_date,status)
                  VALUES(:i,:s,'2026-2027','2026-2027','2026-09-01','2027-07-01','ACTIVE')""", i=yid, s=sid)
        fees = {}
        for fcode, label, _ in FEES:
            fees[fcode] = uuid.uuid4()
            sql(c, """INSERT INTO fee_types(id,school_id,code,label,periodicity,default_currency,regulatory,enabled)
                      VALUES(:i,:s,:c,:l,'MONTHLY','CDF',false,true)""", i=fees[fcode], s=sid, c=fcode, l=label)
        sections, classes = {}, {}
        for sec, cls, last, first, gender in PUPILS:
            if sec not in sections:
                sections[sec] = uuid.uuid4()
                sql(c, "INSERT INTO school_sections(id,school_id,code,label) VALUES(:i,:s,:c,:c)", i=sections[sec], s=sid, c=sec)
            if cls not in classes:
                classes[cls] = uuid.uuid4()
                sql(c, "INSERT INTO school_classes(id,school_id,academic_year_id,section_id,code,label) VALUES(:i,:s,:y,:sec,:c,:c)",
                    i=classes[cls], s=sid, y=yid, sec=sections[sec], c=cls)
                for fcode, label, amount in FEES:
                    for period, order, due in MONTHS:
                        sql(c, """INSERT INTO fee_schedules(id,school_id,academic_year_id,class_id,fee_type_id,period_code,period_label,period_order,due_date,amount,currency)
                                  VALUES(:i,:s,:y,:c,:f,:p,:l,:o,:d,:a,'CDF')""", i=uuid.uuid4(), s=sid, y=yid, c=classes[cls], f=fees[fcode],
                            p=f"{order:02d}", l=period, o=order, d=due, a=amount)
            fam, pupil, enr = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            sql(c, "INSERT INTO families(id,school_id,code,display_name) VALUES(:i,:s,:c,:n)", i=fam, s=sid, c=f"F-{last}", n=f"Famille {last.title()}")
            sql(c, """INSERT INTO students(id,school_id,family_id,matricule,last_name,middle_name,first_name,gender)
                      VALUES(:i,:s,:f,:m,:l,'ROBOT',:fn,:g)""", i=pupil, s=sid, f=fam, m=f"R-{last}", l=last, fn=first, g=gender)
            sql(c, "INSERT INTO enrollments(id,school_id,student_id,academic_year_id,class_id,status) VALUES(:i,:s,:st,:y,:c,'VALIDATED')",
                i=enr, s=sid, st=pupil, y=yid, c=classes[cls])
            charges = []
            for fcode, label, amount in FEES:
                for period, order, due in MONTHS:
                    ch = uuid.uuid4()
                    sch = sql(c, "SELECT id FROM fee_schedules WHERE class_id=:c AND fee_type_id=:f AND period_order=:o",
                              c=classes[cls], f=fees[fcode], o=order).scalar_one()
                    sql(c, """INSERT INTO finance_charges(id,school_id,enrollment_id,label,currency,net_amount,periodicity,period_label,period_order,due_date,sequence_group,sequence_order,fee_type_id,schedule_id)
                              VALUES(:i,:s,:e,:l,'CDF',:a,'MONTHLY',:pl,:o,:d,'MONTHLY:SCOLARITE',:o,:f,:sch)""",
                        i=ch, s=sid, e=enr, l=f"{label} — {period}", a=amount, pl=period, o=order, d=due, f=fees[fcode], sch=sch)
                    charges.append((order, str(ch), amount))
            enrollments.append((enr, sorted(charges)))
        actors = {}
        for slug, role in ROLES.items():
            email, password = f"robot-{slug}@exemple.test", secrets.token_urlsafe(18) + "#7a"
            uid, mid = uuid.uuid4(), uuid.uuid4()
            sql(c, "INSERT INTO users(id,email,full_name,password_hash,active,version) VALUES(:i,:e,:n,:h,true,1)",
                i=uid, e=email, n=f"Robot {role.title()}", h=hash_password(password))
            sql(c, "INSERT INTO school_memberships(id,school_id,user_id,active,version) VALUES(:i,:s,:u,true,1)", i=mid, s=sid, u=uid)
            rid = sql(c, "SELECT id FROM rbac_roles WHERE code=:c AND school_id IS NULL", c=role).scalar_one()
            a = sql(c, """INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,active,reason)
                          VALUES(:u,:r,:s,:m,true,'robot PDF') RETURNING id""", u=uid, r=rid, s=sid, m=mid).scalar_one()
            sql(c, "INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,'SCHOOL',NULL)", a=a)
            caps = set(REG["standard_roles"][role]["capabilities"])
            caps |= {ALIAS[x] for x in caps if x in ALIAS}
            actors[slug] = ActorContext(user_id=uid, school_id=sid, membership_id=mid, permissions=frozenset(caps),
                                        capability_scopes=tuple((x, "SCHOOL", None) for x in sorted(caps)))
            accounts["accounts"][slug] = {"email": email, "password": password, "school_code": code}

    # Payments through the real API (the robot's cashier: his cash desk, his receipts, his journal).
    app = create_app()
    app.dependency_overrides[require_school_actor] = lambda: actors["caissier"]
    with TestClient(app, raise_server_exceptions=False) as client:
        key = lambda: {"Idempotency-Key": f"robot-{uuid.uuid4().hex}"}
        r = client.post("/api/v1/finance/cash/open", json={"opening_cdf": "0", "opening_usd": "0"}, headers=key())
        assert r.status_code in (200, 201), f"caisse : {r.status_code} {r.text[:200]}"
        paid = 0
        for i, (enr, charges) in enumerate(enrollments):
            months = 4 - i % 4                       # some pupils in order, others behind
            ids = [ch for order, ch, _ in charges if order <= months]
            amount = sum(a for order, _, a in charges if order <= months) - (2000 if i == 2 else 0)
            r = client.post("/api/v1/finance/checkout/collect", json={"enrollment_id": str(enr), "charge_ids": ids,
                                                                       "amount": str(amount), "currency": "CDF"}, headers=key())
            assert r.status_code in (200, 201), f"paiement : {r.status_code} {r.text[:200]}"
            paid += 1
    out_path.write_text(json.dumps(accounts, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"École robot {code} : {len(PUPILS)} élèves, {paid} paiements, comptes : {', '.join(ROLES)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
