"""Garde-fou d'architecture (propriétaire, 20/12/2026) : aucun nouvel écart, et chaque nettoyage est acquis."""
import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools/ci/architecture_guard.py"
spec = importlib.util.spec_from_file_location("architecture_guard", TOOL)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
NOTHING = {"sql": {}, "without_application": []}


def module(tmp_path, files: dict[str, str]) -> dict:
    for name, code in {"modules/caisse/application/commands.py": "", "modules/caisse/domain/rules.py": "", **files}.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code, encoding="utf-8")
    return guard.scan(tmp_path)


def test_le_code_respecte_la_liste_des_ecarts_connus():
    bad, stale = guard.compare(guard.scan(), json.loads(guard.BASELINE.read_text(encoding="utf-8")))
    assert not bad, "\n".join(bad)
    assert not stale, "Écarts nettoyés, lancer python tools/ci/architecture_guard.py --update :\n" + "\n".join(stale)


@pytest.mark.parametrize("code", [
    'c.execute(text("SELECT 1 FROM payments"))',
    'c.execute(text("""\n   INSERT INTO payments(id) VALUES(:i)"""))',
    'c.execute(text(f"UPDATE {table} SET a=1"))',
    'q = "WITH t AS (SELECT 1) SELECT * FROM t"',
    'q = "DELETE FROM payments"',
    'q = "select id, count(*) as n from payments where a=1"',
    'q = "insert into payments(id) values(1)"',
    'q = "update payments set a=1"',
])
@pytest.mark.parametrize("layer", ["api", "application"])
def test_nouveau_sql_refuse(tmp_path, layer, code):
    bad, _ = guard.compare(module(tmp_path, {f"modules/caisse/{layer}/router.py": code}), NOTHING)
    assert len(bad) == 1 and "1 requêtes SQL, 0 permises" in bad[0]


def test_une_requete_de_plus_dans_un_fichier_deja_liste_est_refusee(tmp_path):
    now = module(tmp_path, {"modules/caisse/api/router.py": 'a="SELECT 1 FROM x"\nb="SELECT 2 FROM x"'})
    assert guard.compare(now, {"sql": {"modules/caisse/api/router.py": 1}, "without_application": []})[0]


def test_un_nettoyage_doit_etre_enregistre(tmp_path):
    bad, stale = guard.compare(module(tmp_path, {}), {"sql": {"modules/caisse/api/router.py": 3}, "without_application": []})
    assert not bad and stale == ["modules/caisse/api/router.py : 3 → 0"]


@pytest.mark.parametrize("code", ["from sqlalchemy import text", "import fastapi", 'q = "SELECT 1 FROM x"',
                                  "from edusync.adapters.postgres_schooling import X", "from edusync.modules.caisse.api.router import r",
                                  "from ..api import router", "import urllib.request"])
def test_le_domaine_reste_pur(tmp_path, code):
    assert guard.compare(module(tmp_path, {"modules/caisse/domain/models.py": code}), NOTHING)[0]


def test_un_module_sans_application_est_refuse(tmp_path):
    bad, _ = guard.compare(module(tmp_path, {"modules/cantine/api/router.py": "x = 1"}), NOTHING)
    assert bad == ["modules/cantine : pas de couche application (command ou query)", "modules/cantine : pas de couche domain (règles métier)"]


def test_un_read_model_lit_seulement(tmp_path):
    ok = 'q = "SELECT total FROM payments"'
    assert not guard.compare(module(tmp_path, {"adapters/cash_read_model.py": ok}), NOTHING)[0]
    assert guard.compare(module(tmp_path, {"adapters/cash_read_model.py": ok + '\nw = "INSERT INTO payments(id) VALUES(1)"'}), NOTHING)[0]


def test_une_phrase_n_est_pas_du_sql(tmp_path):
    code = 'a = "Select a class"\nb = "Sélectionner un élève"\nc = "UPDATE"\nd = "WITH"\ne = "select a class from the list"\nf = "update the list"'
    assert guard.compare(module(tmp_path, {"modules/caisse/api/router.py": code}), NOTHING) == ([], [])


@pytest.mark.parametrize("layer", ["application", "ports"])
@pytest.mark.parametrize("code", ["from edusync.adapters.postgres_schooling import X", "from sqlalchemy import text", "from reportlab.lib import colors",
                                  "import openpyxl", "from edusync.modules.caisse.api.router import r", "from edusync.shared.infrastructure.school_time import school_now",
                                  "from ....adapters import postgres_schooling", "from edusync import adapters", "import urllib.request",
                                  "from urllib.request import urlopen", "import smtplib"])
def test_l_application_ne_sort_que_par_un_port(tmp_path, layer, code):
    bad, _ = guard.compare(module(tmp_path, {f"modules/caisse/{layer}/x.py": code}), NOTHING)
    assert len(bad) == 1 and "imports vers l'extérieur" in bad[0]


def test_ce_qui_est_ecrit_depuis_la_regle_n_a_aucun_ecart():
    """Portail parents et présences : jamais dans la liste des écarts permis (propriétaire, 25/12/2026)."""
    kept = json.loads(guard.BASELINE.read_text(encoding="utf-8"))
    assert not [f for key in ("sql", "outward") for f in kept[key] if f.startswith(("modules/parents/", "modules/attendance/"))]
