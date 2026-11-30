"""Bascule de rôle « Je travaille comme… » — vraie PostgreSQL (propriétaire, 30/11/2026, école du 02/12).

La femme du promoteur est caissière ET gestionnaire, avec un seul compte. Elle choisit le rôle dans lequel elle travaille :
1. sans choix : l'union de ses deux rôles (comportement d'avant, inchangé) ;
2. « Caissière » : uniquement les droits de caissière (elle encaisse, elle ne décide pas d'exonérations) ;
3. « Gestionnaire » : uniquement les droits de gestionnaire ;
4. un rôle qu'elle n'a pas, ou un identifiant invalide, ne donne jamais plus que ses propres droits ;
5. un ajustement de l'école sur un rôle (droit retiré) reste appliqué en mode bascule ;
6. chaque bascule est tracée dans le journal d'audit ; un rôle non attribué est refusé (403).

    python tools/local/isolated_db.py env <db> -- ../.venv/Scripts/python.exe ../tools/ci/active_role_postgres_integration.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import three_roles_postgres_integration as H  # noqa: E402
from three_roles_postgres_integration import actor_for, as_, check, key, one, school, sql  # noqa: E402
from alerts_postgres_integration import assign  # noqa: E402
from edusync.adapters.postgres_authorization import PostgresAuthorizationRepository  # noqa: E402
from edusync.adapters.postgres_repositories import PostgresMembershipRepository  # noqa: E402
from edusync.bootstrap.dependencies import _narrow_to_role  # noqa: E402


def rights(actor, school_id, role_id=None):
    with H.ENGINE.begin() as conn:
        conn.execute(H.text("SELECT set_config('app.school_id', :s, true), set_config('app.user_id', :u, true)"), {"s": str(school_id), "u": str(actor.user_id)})
        perms = PostgresMembershipRepository(conn).permissions(actor.membership_id)
        scopes = PostgresAuthorizationRepository(conn).effective_capability_grants(actor.user_id, school_id)
        if role_id is not None:
            perms, scopes = _narrow_to_role(conn, actor.membership_id, school_id, str(role_id), perms, scopes)
    return set(perms), scopes


def run(A: dict) -> None:
    print("\n== Bascule de rôle : caissière ↔ gestionnaire, un seul compte (30/11/2026)")
    sid = A["id"]
    me = assign(assign(actor_for("CAISSIER", sid), "CAISSIER", sid), "GESTIONNAIRE", sid)
    cais = one("SELECT id FROM rbac_roles WHERE code='CAISSIER' AND school_id IS NULL")[0]
    gest = one("SELECT id FROM rbac_roles WHERE code='GESTIONNAIRE' AND school_id IS NULL")[0]
    both, _ = rights(me, sid)
    c, c_scopes = rights(me, sid, cais)
    g, _ = rights(me, sid, gest)
    check("1. sans choix : l'union des deux rôles (encaisser ET décider)", "finance.checkout.collect" in both and "finance.decisions.create" in both, "")
    check("2. « Caissière » : encaisse, ne décide plus d'exonération", "finance.checkout.collect" in c and "finance.decisions.create" not in c and c < both,
          f"{len(c)} droits / {len(both)}")
    check("2. « Caissière » : chaque portée restante appartient à un droit de caissière", all(x[0] in c for x in c_scopes), "")
    check("3. « Gestionnaire » : décide, ce sont exactement ses droits de gestionnaire", "finance.decisions.create" in g and g <= both and g != c, f"{len(g)} droits")
    stranger = one("SELECT id FROM rbac_roles WHERE code='PROMOTEUR' AND school_id IS NULL")[0]
    p, _ = rights(me, sid, stranger)
    bad, _ = rights(me, sid, "pas-un-identifiant")
    check("4. un rôle non attribué (Promoteur) ne donne jamais plus : ses propres droits", p == both, "")
    check("4. un identifiant invalide : ses propres droits, rien de plus", bad == both, "")
    sql("""INSERT INTO rbac_school_role_policies(school_id,role_id,capability_code,effect,active,reason)
           VALUES(:s,:r,'finance.checkout.collect','REVOKE',true,'test bascule')""", s=sid, r=cais)
    c2, _ = rights(me, sid, cais)
    check("5. l'école retire « encaisser » au rôle Caissière : retiré aussi en mode Caissière", "finance.checkout.collect" not in c2, "")
    sql("DELETE FROM rbac_school_role_policies WHERE school_id=:s AND reason='test bascule'", s=sid)
    cli = as_(me)
    r = cli.post("/api/v1/access/me/active-role", json={"role_id": str(cais)})
    check("6. bascule vers Caissière acceptée", r.status_code == 200 and r.json().get("role"), f"{r.status_code} {r.text[:120]}")
    r = cli.post("/api/v1/access/me/active-role", json={"role_id": str(gest), "previous_role_id": str(cais)})
    reason = one("SELECT reason FROM audit_events WHERE school_id=:s AND action='ACTIVE_ROLE_SWITCHED' ORDER BY occurred_at DESC LIMIT 1", s=sid)
    check("6. la bascule est tracée : « Caissier → Gestionnaire »", r.status_code == 200 and reason is not None and "→" in reason[0], str(reason))
    r = cli.post("/api/v1/access/me/active-role", json={"role_id": str(stranger)})
    check("6. un rôle non attribué est refusé (403)", r.status_code == 403, f"{r.status_code}")


def main() -> int:
    A = school("A")
    run(A)
    H.CLIENT.__exit__(None, None, None)
    fails = [r for r in H.RESULTS if r[0] == "FAIL"]
    print(f"\n{len(H.RESULTS) - len(fails)}/{len(H.RESULTS)} PASS · {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
