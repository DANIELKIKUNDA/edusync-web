"""Import du personnel avec le statut en français — real HTTP + real PostgreSQL (bug du 29/11/2026, reprise Riziki).

The official staff template offers ACTIF / INACTIF / SUSPENDU in its « Statut » drop-down; the analysis used to accept only
the English codes, so a file filled with the template's own list was refused line by line. Here: the template downloaded
over HTTP is filled with those French values, analysed (no error), executed, and the agents are stored with the matching
status codes; an unknown status is refused with a French message listing the template's values.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/staff_import_status_postgres_integration.py

CI=true, localhost only (three_roles_postgres_integration). Exits 1 on any FAIL.
"""
from __future__ import annotations

import sys
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school  # noqa: E402

I = "/api/v1/import/staff"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _filled(template: bytes, rows: list[dict]) -> bytes:
    wb = load_workbook(BytesIO(template))
    ws = wb["Import personnel"]
    headers = [c.value for c in ws[5]]
    for i, row in enumerate(rows, 6):
        for j, h in enumerate(headers, 1):
            if h in row:
                ws.cell(i, j, row[h])
    out = BytesIO(); wb.save(out)
    return out.getvalue()


def run(A: dict) -> None:
    print("\n== Import du personnel — statut ACTIF / INACTIF / SUSPENDU (29/11/2026)")
    sid = A["id"]
    c = as_(actor_for("GESTIONNAIRE", sid, extra={"migration.staff.analyze", "migration.staff.execute"}))
    t = c.get(f"{I}/template.xlsx")
    check("modèle officiel du personnel téléchargé", t.status_code == 200, t.status_code)
    lists = load_workbook(BytesIO(t.content))["Référentiels"]
    offered = None
    for col in lists.iter_cols(values_only=True):
        if col and col[0] == "Statut":
            offered = [v for v in col[1:] if v]
    check("la liste « Statut » du modèle propose ACTIF, INACTIF, SUSPENDU", offered == ["ACTIF", "INACTIF", "SUSPENDU"], offered)

    tag = H.RUN.upper()
    wanted = {f"RZ-A-{tag}": ("ACTIF", "ACTIVE"), f"RZ-I-{tag}": ("INACTIF", "INACTIVE"),
              f"RZ-S-{tag}": ("SUSPENDU", "SUSPENDED"), f"RZ-L-{tag}": ("actif", "ACTIVE")}
    rows = [{"Matricule*": m, "Nom*": f"AGENT{k}", "Catégorie*": "ENSEIGNANT", "Sexe": "F", "Statut": fr}
            for k, (m, (fr, _)) in enumerate(wanted.items())]
    r = c.post(f"{I}/analyze?filename=personnel_riziki.xlsx", content=_filled(t.content, rows), headers={"Content-Type": XLSX})
    body = r.json() if r.status_code == 200 else {}
    errors = [p["issues"] for p in body.get("preview", []) if p["status"] == "ERROR"]
    check("analyse : 4 lignes, aucune erreur de statut", r.status_code == 200 and body.get("total_rows") == 4 and body.get("error_rows") == 0, (r.status_code, errors or r.text[:300]))
    check("lot exécutable", body.get("can_execute") is True, body.get("can_execute"))

    e = c.post(f"{I}/batches/{body.get('batch_id')}/execute", json={"accept_warnings": True}, headers=key())
    check("import définitif des 4 agents", e.status_code == 200 and e.json().get("imported") == 4, e.text[:300])
    for m, (fr, code) in wanted.items():
        got = one("SELECT status FROM staff_members WHERE school_id=:s AND employee_no=:m", s=sid, m=m)
        check(f"« {fr} » enregistré comme {code}", got is not None and got[0] == code, got)

    bad = _filled(t.content, [{"Matricule*": f"RZ-X-{tag}", "Nom*": "AGENTX", "Catégorie*": "ENSEIGNANT", "Statut": "RETRAITE"}])
    r = c.post(f"{I}/analyze?filename=personnel_faux.xlsx", content=bad, headers={"Content-Type": XLSX})
    issues = [i for p in r.json().get("preview", []) for i in p["issues"] if i["code"] == "STATUS"] if r.status_code == 200 else []
    msg = issues[0]["message"] if issues else ""
    check("statut inconnu refusé, message en français avec les valeurs du modèle",
          r.status_code == 200 and r.json().get("error_rows") == 1 and all(w in msg for w in ("Statut attendu", "ACTIF", "INACTIF", "SUSPENDU")), msg or r.text[:300])


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
