"""Robot bulletins — vérification après le passage du navigateur (propriétaire, 10/12/2026).

Contrôle ce qu'une personne constaterait : la cote tapée à l'écran est dans la base ; l'élève est passé de « non classé » à
classé ; chaque classe est proclamée pour la 1re période ; les PDF reçus sont les vrais bulletins (une page par élève, nom
de l'école, République, identité du bulletin, année scolaire en cours, élève non classé marqué « N.C. ») et les listes de
proclamation. Écrit un tableau dans le résumé de l'exécution GitHub ; sort en erreur au moindre défaut.

    python tools/ci/bulletin_verify.py "$RUNNER_TEMP/robot-bulletins" "$RUNNER_TEMP/bulletin-accounts.json"
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

from pypdf import PdfReader
from sqlalchemy import create_engine, text

out, accounts = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
ENGINE = create_engine(os.environ["EDUSYNC_OWNER_DATABASE_URL"], future=True)
rows: list[tuple[bool, str, str]] = []


def check(name: str, ok: bool, detail="") -> None:
    rows.append((bool(ok), name, str(detail)[:160]))


def pdf_texts(role: str) -> list[tuple[str, list[str]]]:
    docs = []
    for f in sorted((out / role).glob("*.pdf")):
        try:
            docs.append((f.name, [p.extract_text() or "" for p in PdfReader(io.BytesIO(f.read_bytes())).pages]))
        except Exception as e:  # noqa: BLE001 — a broken PDF is a defect, reported
            check(f"{role} : {f.name} se lit", False, e)
    return docs


for role in ("titulaire", "prefet"):
    log = json.loads((out / f"{role}.json").read_text(encoding="utf-8")) if (out / f"{role}.json").exists() else {"steps": [], "errors": ["journal absent"]}
    for s in log["steps"]:
        check(f"{role} — {s['name']}", s["ok"], s.get("detail", ""))
    check(f"{role} : aucune erreur dans la page ni arrêt du robot", not log["errors"], "; ".join(log["errors"])[:160])

t, m = accounts["typed"], accounts["left_missing"]
with ENGINE.connect() as c:
    g = c.execute(text("""SELECT status,value FROM pedagogy_grades WHERE student_id=:s AND course_code=:k AND period_code='P1'"""),
                  {"s": t["student_id"], "k": t["course_code"]}).first()
    check(f"la cote tapée à l'écran est dans la base ({t['pupil']}, {t['course_label']} : {t['value']}/{t['max']})",
          g is not None and g[0] == "NOTE" and int(g[1]) == t["value"], g)
    for label, info in accounts["classes"].items():
        p = c.execute(text("SELECT count(*) FROM pedagogy_proclamations WHERE class_id=:c AND column_code='P1'"), {"c": info["id"]}).scalar()
        who = "le préfet" if label in accounts["prefet_classes"] else "le titulaire"
        check(f"{label} : 1re période proclamée par {who}", p and p > 0, p)

docs = {role: pdf_texts(role) for role in ("titulaire", "prefet")}
year = "2026-2027"
for role, items in docs.items():
    bulletins = [(n, pages) for n, pages in items if any("REPUBLIQUE" in x.upper().replace("É", "E") for x in pages) and "proclamation" not in n.lower()]
    lists = [(n, pages) for n, pages in items if "proclamation" in n.lower()]
    want = len(accounts["titulaire_proclaims"] if role == "titulaire" else accounts["prefet_classes"])
    check(f"{role} : bulletins officiels reçus ({want} classe(s))", len(bulletins) >= want, [n for n, _ in items])
    check(f"{role} : listes de proclamation reçues", len(lists) >= want, [n for n, _ in lists])
    for n, pages in bulletins:
        label = next((lab for lab, info in accounts["classes"].items() if any(k in "".join(pages) for k in info["pupils"])), "?")
        kids = accounts["classes"].get(label, {}).get("pupils", [])
        check(f"{role} · {label} : une page par élève ({len(kids)})", len(pages) == len(kids), len(pages))
        check(f"{role} · {label} : chaque élève a sa page", all(sum(k in x for x in pages) == 1 for k in kids), kids)
        whole = "\n".join(pages)
        check(f"{role} · {label} : identité du bulletin (province éducationnelle, commune)", "HAUT-KATANGA 1" in whole and "Kampemba" in whole)
        check(f"{role} · {label} : année scolaire en cours {year}", year in whole.replace(" ", "") or "2026 - 2027" in whole)
        if label == t["class"]:
            page = next((x for x in pages if t["pupil"] in x), "")
            check(f"{role} · {t['pupil']} classé grâce à la cote tapée (plus de « N.C. »)", page and "N.C." not in page, page[:120])
        if label == m["class"]:
            page = next((x for x in pages if m["pupil"] in x), "")
            check(f"{role} · {m['pupil']} (une cote manque encore) marqué « N.C. »", "N.C." in page, page[:120])
    for n, pages in lists:
        whole = "\n".join(pages)
        check(f"liste de proclamation {n} : titre de la 1re période", "PROCLAMATION" in whole.upper() and "PÉRIODE" in whole.upper(), whole[:100])

bad = [r for r in rows if not r[0]]
summary = ["## Robot bulletins — comme une personne", "", "| | Contrôle | Détail |", "|---|---|---|"]
summary += [f"| {'✅' if ok else '❌'} | {name} | {detail.replace('|', '/')} |" for ok, name, detail in rows]
summary += ["", f"**{len(rows) - len(bad)}/{len(rows)} contrôles réussis**"]
text_out = "\n".join(summary)
print(text_out)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write(text_out + "\n")
sys.exit(1 if bad else 0)
