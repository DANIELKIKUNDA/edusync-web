"""Modifier la fiche d'un élève — vraie API HTTP + vraie PostgreSQL (propriétaire, 30/11/2026).

Les élèves importés (Riziki : 429 prénoms « À COMPLÉTER ») doivent être corrigés. L'écran envoyait tous les champs d'un coup et
le serveur refusait (« Séparez la correction d'identité… »). L'écran envoie maintenant l'identité, puis le profil, avec la
nouvelle version. Ce test rejoue exactement ces deux demandes et garde la sécurité : une demande mélangée reste refusée.

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/student_edit_postgres_integration.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school  # noqa: E402


def run(A: dict) -> None:
    print("\n== Modifier la fiche d'un élève : prénom puis profil (30/11/2026)")
    pupil = A["pupils"]["SECONDAIRE"]
    c = as_(actor_for("SECRETAIRE", A["id"]) if "SECRETAIRE" in H.REG["standard_roles"] else actor_for("GESTIONNAIRE", A["id"],
                                                                                                    extra={"students.identity.update", "students.profile.complete"}))
    version = lambda: int(one("SELECT version FROM students WHERE id=:i", i=pupil)[0])
    url = f"/api/v1/schooling/students/{pupil}"
    v0 = version()
    r = c.patch(url, json={"first_name": "Jean", "birth_place": "Lubumbashi"}, headers={**key(), "If-Match": str(v0)})
    check("une demande qui mélange le prénom et le profil reste refusée (sécurité des droits)", r.status_code in (403, 422), f"{r.status_code} {r.text[:120]}")
    r = c.patch(url, json={"first_name": "Jean"}, headers={**key(), "If-Match": str(v0)})
    check("1re demande : le prénom seul est corrigé", r.status_code == 200 and r.json().get("first_name") == "Jean", f"{r.status_code} {r.text[:160]}")
    v1 = int(r.json().get("version", 0)) if r.status_code == 200 else 0
    check("la réponse donne la nouvelle version", v1 == v0 + 1 == version(), f"{v0} → {v1}")
    r = c.patch(url, json={"birth_place": "Lubumbashi", "gender": "M"}, headers={**key(), "If-Match": str(v1)})
    check("2e demande : le profil est complété avec la nouvelle version", r.status_code == 200 and r.json().get("birth_place") == "Lubumbashi", f"{r.status_code} {r.text[:160]}")
    row = one("SELECT first_name,birth_place,gender FROM students WHERE id=:i", i=pupil)
    check("la fiche contient les deux corrections", tuple(row) == ("Jean", "Lubumbashi", "M"), str(row))


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
