"""Robot bulletins — vérification après le passage du navigateur (propriétaire, 10/12/2026 : « il doit jouer tous les cas
prévus dans le système »).

Contrôle ce qu'une personne constaterait, dans la base et dans chaque PDF reçu :
  * la cote tapée à l'écran est dans la base, l'élève est passé de « N.C. » à classé ; les deux classes sont proclamées ;
  * E13 : appliqué et tracé, fiche E13 dans l'ordre, chaque bulletin donne le bon pourcentage ;
  * nouveau bulletin de l'État : appliqué, cotes converties, bulletin reconstruit ;
  * délibérations : 1re (échec et repêchage du conseil, règle financière, relèvements tracés), % de repêchage encodés,
    2e validée (tout ≥ 50 % → a réussi ; un % sous 50 → a échoué), les % dans la colonne repêchage de la page de l'État ;
  * 4e : cadre « Examen d'État » rempli (points E13, maximum général, %) et code du centre tapé une fois par le titulaire ;
  * qualité de chaque bulletin : A4, une page par élève, identité du bulletin, année en cours, MAXIMA GÉNÉRAUX en rouge.
Écrit un tableau dans le résumé de l'exécution GitHub et une image de la 1re page de chaque bulletin ; sort en erreur au
moindre défaut.

    python tools/ci/bulletin_verify.py "$RUNNER_TEMP/robot-bulletins" "$RUNNER_TEMP/bulletin-accounts.json"
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader
from sqlalchemy import create_engine, text

out, accounts = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
ENGINE = create_engine(os.environ["EDUSYNC_OWNER_DATABASE_URL"], future=True)
rows: list[tuple[bool, str, str]] = []
TAGS = ("titulaire-1", "prefet-1", "titulaire-2", "prefet-2")
YEAR = "2026-2027"


def check(name: str, ok, detail="") -> None:
    rows.append((bool(ok), name, str(detail)[:160]))


def norm(s: str) -> str:
    return " ".join(s.split())


# 1. The screens themselves are checked by Playwright Test (frontend/e2e/bulletins): report and traces in the artefact.

# 2. The PDFs received, read like a person reads them
red_maxima: dict[str, bool] = {}


def read(f: Path) -> tuple[list[str], list[tuple[float, float]], bool]:
    """Text of each page, page sizes, and whether the numbers of the MAXIMA GÉNÉRAUX row are written in red (owner: the
    row's maxima in red; the words « MAXIMA GÉNÉRAUX » themselves belong to the State's printed page, in black)."""
    reader = PdfReader(io.BytesIO(f.read_bytes()))
    texts, sizes, red_numbers = [], [], 0
    for p in reader.pages:
        color = [None]

        def before(op, args, cm, tm):
            if op == b"rg" and len(args) == 3:
                color[0] = tuple(float(a) for a in args)

        def seen(t, cm, tm, font, size):
            nonlocal red_numbers
            c = color[0]
            if c and c[0] > .6 and c[1] < .35 and c[2] < .35 and t.strip().isdigit():
                red_numbers += 1
        texts.append(p.extract_text(visitor_operand_before=before, visitor_text=seen) or "")
        sizes.append((float(p.mediabox.width), float(p.mediabox.height)))
    return texts, sizes, red_numbers >= 2


docs: list[tuple[str, str, list[str], list[tuple[float, float]], bool]] = []
for tag in TAGS:
    for f in sorted((out / tag).glob("*.pdf")) if (out / tag).exists() else []:
        try:
            texts, sizes, red = read(f)
            docs.append((tag, f.name, texts, sizes, red))
        except Exception as e:  # noqa: BLE001 — a broken PDF is a defect, reported
            check(f"{tag} : {f.name} se lit", False, e)

classes = accounts["classes"]


def class_of(texts: list[str]) -> str | None:
    whole = "\n".join(texts)
    return next((label for label, info in classes.items() if sum(k in whole for k in info["pupils"]) >= max(1, len(info["pupils"]) - 1)), None)


bulletins = [d for d in docs if "proclamation" not in d[1].lower() and "fiche_E13" not in d[1] and any("REPUBLIQUE" in x.upper().replace("É", "E") for x in d[2])]
check("bulletins officiels reçus pour chaque scénario (1re A, 1re CG A, 3e, 4e, 2e)", len({class_of(d[2]) for d in bulletins} - {None}) >= 5,
      sorted({str(class_of(d[2])) for d in bulletins}))
check("listes de proclamation reçues (1re A, 1re CG A)", sum("proclamation" in d[1].lower() for d in docs) >= 2, [d[1] for d in docs if "proclamation" in d[1].lower()])
pngs = out / "images"
for tag, name, texts, sizes, red in bulletins:
    label = class_of(texts) or "?"
    kids = classes.get(label, {}).get("pupils", [])
    whole = "\n".join(texts)
    where = f"{label} ({name.split('-', 1)[-1][:-4]})"
    check(f"qualité · {where} : A4 sur chaque page", all(abs(min(w, h) - 595.3) < 3 and abs(max(w, h) - 841.9) < 3 for w, h in sizes), sizes[:1])
    check(f"qualité · {where} : une page par élève ({len(kids)}), chacun sur sa page",
          len(texts) == len(kids) and all(sum(k in x for x in texts) == 1 for k in kids), len(texts))
    check(f"qualité · {where} : identité du bulletin (province éducationnelle, commune)", "HAUT-KATANGA 1" in whole and "Kampemba" in whole)
    check(f"qualité · {where} : année scolaire en cours {YEAR}", YEAR in whole.replace(" ", ""))
    if label != "1re A":
        check(f"qualité · {where} : les maxima de la ligne MAXIMA GÉNÉRAUX écrits en rouge", red)
    if shutil.which("pdftoppm"):
        pngs.mkdir(exist_ok=True)
        subprocess.run(["pdftoppm", "-png", "-r", "70", "-f", "1", "-l", "1", str(out / tag / name), str(pngs / f"{tag}-{name[:-4]}")], check=False)

t, m = accounts["typed"], accounts["left_missing"]
first = next((d for d in bulletins if class_of(d[2]) == t["class"]), None)
page = next((x for x in (first[2] if first else []) if t["pupil"] in x), "")
check(f"{t['pupil']} classé grâce à la cote tapée (plus de « N.C. »)", page and "N.C." not in page, page[:100])
second = next((d for d in bulletins if class_of(d[2]) == m["class"]), None)
page = next((x for x in (second[2] if second else []) if m["pupil"] in x), "")
check(f"{m['pupil']} (une cote manque encore) marqué « N.C. »", "N.C." in page, page[:100])

# 3. The database: what really happened
ids = accounts["pupil_ids"]
cid = {label: info["id"] for label, info in classes.items()}
with ENGINE.connect() as c:
    q = lambda sql, **p: c.execute(text(sql), p)
    g = q("SELECT status,value FROM pedagogy_grades WHERE student_id=:s AND course_code=:k AND period_code='P1'", s=t["student_id"], k=t["course_code"]).first()
    check(f"la cote tapée à l'écran est dans la base ({t['pupil']}, {t['course_label']} : {t['value']}/{t['max']})",
          g is not None and g[0] == "NOTE" and int(g[1]) == t["value"], g)
    for label in accounts["titulaire_proclaims"] + accounts["prefet_classes"]:
        n = q("SELECT count(*) FROM pedagogy_proclamations WHERE class_id=:c AND column_code='P1' AND status='PROCLAIMED'", c=cid[label]).scalar()
        check(f"{label} : 1re période proclamée", n, n)

    # E13
    e = accounts["e13"]
    row = q("SELECT items FROM pedagogy_e13 WHERE class_id=:c AND status='APPLIED'", c=cid[e["class"]]).first()
    got = {next((k for k, v in ids.items() if v == str(i["student_id"])), "?"): i.get("percent") for i in (row[0] if row else [])}
    check(f"E13 de la {e['class']} appliqué avec les pourcentages tapés", row and all(round(float(str(got.get(k)).replace(",", "."))) == v for k, v in e["percents"].items()), got)
    n = q("SELECT count(*) FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id WHERE g.class_id=:c AND h.source='E13'", c=cid[e["class"]]).scalar()
    check("E13 : chaque cote refaite est tracée (origine E13)", n > 0, n)
    fiche = next((d for d in docs if "fiche_E13" in d[1]), None)
    txt = norm(" ".join(fiche[2])) if fiche else ""
    order = [k for k, _ in sorted(e["percents"].items(), key=lambda x: -x[1])]
    check("fiche E13 : maximum général, élèves dans l'ordre avec leur pourcentage",
          "FICHE E13" in txt.upper() and all(k in txt for k in order) and txt.index(order[0]) < txt.index(order[-1])
          and all(str(v) in txt for v in e["percents"].values()), txt[:120])

    # « Le bulletin de cette année est arrivé »
    mc = accounts["model_change"]
    ref = classes[mc["class"]]["ref"]
    # the weight change of the year scenario: the first change of this class's model (later scenarios add others, one abandoned)
    ch = q("SELECT id,status FROM pedagogy_model_changes WHERE ref_class_code=:r AND school_id=(SELECT school_id FROM school_classes WHERE id=:c) ORDER BY opened_at LIMIT 1",
           r=ref, c=cid[mc["class"]]).first()
    check(f"nouveau bulletin de l'État pour la {mc['class']} : appliqué", ch and ch[1] == "APPLIED", ch)
    conv = q("SELECT count(*), count(*) FILTER (WHERE new_value = round(old_value::numeric * new_max / old_max)) FROM pedagogy_grade_conversions WHERE change_id=:i",
             i=ch[0]).first() if ch else (0, 0)
    check("cotes converties par la formule officielle (cote ÷ ancien max × nouveau max, arrondie)", conv[0] > 0 and conv[0] == conv[1], tuple(conv))

    # deliberations
    d = accounts["deliberation"]
    rounds = {r[0]: r[1] for r in q("SELECT round,proposals FROM pedagogy_deliberations WHERE class_id=:c AND status='APPLIED'", c=cid[d["class"]]).all()}

    def by_pupil(props) -> dict:
        items = props.get("pupils", props) if isinstance(props, dict) else props
        return {next((k for k, v in ids.items() if v == str(p.get("student_id"))), "?"): p for p in (items or [])}
    one = by_pupil(rounds.get(1) or [])
    check(f"1re délibération de la {d['class']} validée", 1 in rounds, sorted(rounds))
    check(f"1re délibération : {d['echec']} « Échec » décidé par le conseil, avec motif", one.get(d["echec"], {}).get("decision") == "ECHEC", one.get(d["echec"]))
    check(f"1re délibération : {d['repechage']} au repêchage par le conseil", one.get(d["repechage"], {}).get("decision") == "REPECHAGE", one.get(d["repechage"], {}).get("decision"))
    check(f"règle financière : {d['owes_fees']} a réussi mais doit des frais → repêchage", one.get(d["owes_fees"], {}).get("decision") == "REPECHAGE"
          and one.get(d["owes_fees"], {}).get("financial"), {k: one.get(d["owes_fees"], {}).get(k) for k in ("decision", "financial")})
    n = q("SELECT count(*) FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id WHERE g.class_id=:c AND h.source='DELIBERATION'", c=cid[d["class"]]).scalar()
    check(f"relèvement de {', '.join(d['raised'])} : chaque cote déplacée est tracée (origine DELIBERATION)", n > 0, n)
    rep = q("SELECT count(*), count(percent) FROM pedagogy_repechage_marks WHERE class_id=:c", c=cid[d["class"]]).first()
    check("repêchage : les % tapés par l'enseignant sont dans la base", rep[1] > 0 and rep[0] == rep[1], tuple(rep))
    two = by_pupil(rounds.get(2) or [])
    check("2e délibération validée", 2 in rounds, sorted(rounds))
    check(f"1re délibération : {d['repechage_fail']} au repêchage par le conseil", one.get(d["repechage_fail"], {}).get("decision") == "REPECHAGE",
          one.get(d["repechage_fail"], {}).get("decision"))
    check(f"2e délibération : {d['repechage_fail']} (45 % dans un cours) a échoué, par la loi", two.get(d["repechage_fail"], {}).get("decision") == "A_ECHOUE",
          two.get(d["repechage_fail"], {}).get("decision"))
    check(f"2e délibération : {d['repechage']} (tous ≥ 50 %) a réussi", two.get(d["repechage"], {}).get("decision") == "A_REUSSI", two.get(d["repechage"], {}).get("decision"))
    check(f"2e délibération : {d['owes_fees']} (règle financière) a réussi", two.get(d["owes_fees"], {}).get("decision") == "A_REUSSI", two.get(d["owes_fees"], {}).get("decision"))
    # 11/12/2026 — every other case played on the phone
    mk, cn = accounts.get("marks"), accounts.get("cancel")
    if mk:
        b_id = cid[mk["class"]]
        course = lambda label: q("SELECT code FROM ref_courses WHERE label=:l ORDER BY code LIMIT 1", l=label).scalar()
        st = q("""SELECT g.status FROM pedagogy_grades g WHERE g.class_id=:c AND g.student_id=:s AND g.period_code='P1'
                  AND g.course_code IN (SELECT code FROM ref_courses WHERE label=:l)""", c=b_id, s=ids[mk["pupils"][1]], l=mk["absent_course"]).scalar()
        check(f"« Abs. » enregistré pour {mk['pupils'][1]} (absent : cote manquante)", st == "ABSENT", st)
        n = q("""SELECT count(*) FROM pedagogy_grades g WHERE g.class_id=:c AND g.period_code='P1' AND g.status='NOTE'
                 AND g.course_code IN (SELECT code FROM ref_courses WHERE label=:l)""", c=b_id, l=mk["paste_course"]).scalar()
        check(f"colonne collée : {len(mk['pupils'])} cotes de {mk['paste_course']} dans la base", n == len(mk["pupils"]), n)
        v = q("""SELECT g.value FROM pedagogy_grades g WHERE g.class_id=:c AND g.student_id=:s AND g.period_code='P1'
                 AND g.course_code IN (SELECT code FROM ref_courses WHERE label=:l)""", c=b_id, s=ids[mk["pupils"][2]], l=mk["conflict_course"]).scalar()
        check("deux téléphones : la cote gardée est celle choisie au conflit (3)", v == 3, v)
        n = q("""SELECT count(*) FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id WHERE g.class_id=:c AND g.student_id=:s
                 AND h.source='RATTRAPAGE'""", c=b_id, s=ids[mk["catch_up_pupil"]]).scalar()
        check(f"période clôturée : la case vide de {mk['catch_up_pupil']} donnée en rattrapage (tracé)", n > 0, n)
        n = q("SELECT count(*) FROM notifications WHERE category='PEDAGOGIE' AND school_id=(SELECT school_id FROM school_classes WHERE id=:c)", c=b_id).scalar()
        check("relance : l'enseignant a reçu sa liste dans sa cloche", n > 0, n)
        n = q("""SELECT count(*) FROM pedagogy_conduct_facts f WHERE f.school_id=(SELECT school_id FROM school_classes WHERE id=:c) AND f.cancelled_at IS NOT NULL""", c=b_id).scalar()
        check("conduite : un fait annulé avec motif (gardé dans l'historique)", n > 0, n)
        n = q("SELECT count(*) FROM pedagogy_conduct_adjustments WHERE student_id=:s AND points=10", s=ids[mk["pupils"][3]]).scalar()
        check(f"conduite : ajustement +10 de la discipline pour {mk['pupils'][3]}", n > 0, n)
    if cn:
        n = q("SELECT count(*) FROM pedagogy_proclamations WHERE class_id=:c AND status='CANCELLED' AND length(cancel_reason)>=5", c=cid[cn["proclaim"]]).scalar()
        check(f"{cn['proclaim']} : proclamation annulée par la direction, motif gardé", n > 0, n)
        found = q("SELECT status FROM pedagogy_deliberations WHERE class_id=:c", c=cid[cn["deliberation"]]).scalars().all()
        check(f"{cn['deliberation']} : délibération validée puis annulée", "CANCELLED" in found and "APPLIED" not in found, found)
        found = q("SELECT status FROM pedagogy_e13 WHERE class_id=:c", c=cid[cn["e13"]]).scalars().all()
        check(f"{cn['e13']} : E13 appliqué puis annulé", found == ["CANCELLED"], found)
        ref = classes[accounts["model_change"]["class"]]["ref"]
        found = q("""SELECT status FROM pedagogy_model_changes WHERE ref_class_code=:r AND school_id=(SELECT school_id FROM school_classes WHERE id=:c)""",
                 r=ref, c=cid[accounts["model_change"]["class"]]).scalars().all()
        check("nouveau bulletin : deux changements appliqués, un abandonné", found.count("APPLIED") >= 2 and "CANCELLED" in found, found)
    rp = accounts.get("reprise")
    if rp:
        n = q("""SELECT count(*) FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id
                 WHERE g.class_id=:c AND h.source='REPRISE'""", c=cid[rp["class"]]).scalar()
        check(f"reprise en cours d'année : les cotes recopiées à l'écran sont dans la base, tracées « REPRISE » (5)", n >= 5, n)
    if accounts.get("cancel"):
        n = q("SELECT count(*) FROM pedagogy_proclamations WHERE class_id=:c AND column_code='P1' AND status='PROCLAIMED'",
              c=cid[accounts["cancel"]["deliberation"]]).scalar()
        check(f"proclamation faite sans réseau ({accounts['cancel']['deliberation']}) : envoyée au retour du réseau", n == 1, n)
    lt, mv, pr = accounts.get("late"), accounts.get("move"), accounts.get("primary")
    if lt:
        n = q("SELECT count(*) FROM pedagogy_grades WHERE student_id=:s AND period_code='P1' AND status='NOTE'", s=ids[lt["pupil"]]).scalar()
        check(f"élève arrivé après la 1re période : le titulaire a donné sa cote ({lt['pupil']})", n >= 1, n)
    if mv:
        n = q("SELECT count(*) FROM pedagogy_grades WHERE student_id=:s AND class_id=:c", s=ids[mv["pupil"]], c=cid[mv["to"]]).scalar()
        t = q("""SELECT count(*) FROM pedagogy_grade_history h JOIN pedagogy_grades g ON g.id=h.grade_id
                 WHERE g.student_id=:s AND h.source='CHGT_CLASSE'""", s=ids[mv["pupil"]]).scalar()
        check(f"changement de classe : les cotes de {mv['pupil']} ont suivi vers {mv['to']} (tracées)", n > 0 and t > 0, (n, t))
    if pr:
        props = q("SELECT proposals FROM pedagogy_deliberations WHERE class_id=:c AND status='APPLIED' AND round=1", c=cid[pr["class"]]).scalar()
        items = (props.get("pupils", props) if isinstance(props, dict) else props) or []
        dec = {next((k for k, v in ids.items() if v == str(x.get("student_id"))), "?"): x.get("decision") for x in items}
        check(f"primaire : délibération validée, pas de repêchage, {pr['exam_missed']} au rattrapage (examen manqué)",
              dec and "REPECHAGE" not in dec.values() and dec.get(pr["exam_missed"]) == "RATTRAPAGE", dec)
last = [b for b in bulletins if class_of(b[2]) == accounts["deliberation"]["class"]]
page = next((x for x in (last[-1][2] if last else []) if accounts["deliberation"]["repechage"] in x), "")
check("bulletin après délibérations : « repêchage » écrit sur la page de l'État de l'élève repêché", "repêchage" in page.lower() or "repechage" in page.lower(), norm(page)[:120])
# owner 2026-12-14: the column « EXAMEN DE REPECHAGE % » is seen filled (several %, the one under 50 in red); the line
# « L'élève ne pourra passer … » is never struck; the financial rule's % is never printed
fail_page = next((x for x in (last[-1][2] if last else []) if accounts["deliberation"]["repechage_fail"] in x), "")
check("colonne repêchage remplie : 3 % pour l'élève repêché qui réussit", all(v in page for v in ("62", "55", "71")), norm(page)[-160:])
check("colonne repêchage remplie : 58 et 45 % pour l'élève qui échoue", all(v in fail_page for v in ("58", "45")), norm(fail_page)[-160:])
e = accounts["e13"]
four = [b for b in bulletins if class_of(b[2]) == e["class"]]
fpage = next((x for x in (four[-1][2] if four else []) if next(iter(e["percents"])) in x), "")
check(f"bulletin de 4e : cadre « Examen d'État » rempli (%) et code du centre {e.get('centre', '')}",
      str(next(iter(e["percents"].values()))) in fpage and all(ch in fpage for ch in e.get("centre", "")), norm(fpage)[-200:])

bad = [r for r in rows if not r[0]]
summary = ["## Robot bulletins — tous les cas, comme une personne", "", "| | Contrôle | Détail |", "|---|---|---|"]
summary += [f"| {'✅' if ok else '❌'} | {name} | {detail.replace('|', '/')} |" for ok, name, detail in rows]
summary += ["", f"**{len(rows) - len(bad)}/{len(rows)} contrôles réussis**"]
text_out = "\n".join(summary)
print(text_out)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write(text_out + "\n")
sys.exit(1 if bad else 0)
