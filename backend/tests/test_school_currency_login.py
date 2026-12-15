"""Owner 2026-12-15 (ASDI LA BONNE SEMENCE, école en dollars) : les écrans d'argent s'ouvrent dans la devise de l'école
— celle de son minerval — et non toujours en FC. La connexion école la donne ; elle ne doit jamais faire échouer la connexion."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from edusync.modules.iam.api.router import _school_currency

ROOT = Path(__file__).resolve().parents[2]


def services(rows=None, fail=False):
    class Conn:
        def execute(self, sql, params):
            assert "app.current_school_id" not in str(sql) and "fee_types" in str(sql) and params == {"s": "s-1"}
            return SimpleNamespace(first=lambda: rows)

    @contextmanager
    def tenant_transaction(*, school_id):
        assert school_id == "s-1"           # lu dans le contexte de l'école elle-même (fee_types est sous RLS forcée)
        if fail: raise RuntimeError("base indisponible")
        yield Conn()

    return SimpleNamespace(tenant_db=SimpleNamespace(tenant_transaction=tenant_transaction))


def test_school_currency_is_the_tuition_currency_and_falls_back_to_fc():
    assert _school_currency(services(("USD",)), "s-1") == "USD"
    assert _school_currency(services(("CDF",)), "s-1") == "CDF"
    assert _school_currency(services(None), "s-1") == "CDF"          # école sans frais encore
    assert _school_currency(services(fail=True), "s-1") == "CDF"     # la connexion ne dépend jamais de cette lecture


def test_money_screens_start_in_the_school_currency():
    src = ROOT / "frontend" / "src"
    assert "setSchoolCurrency(session.school.currency)" in (src / "App.tsx").read_text(encoding="utf-8")
    for f in ("recovery.tsx", "finance.tsx", "finance_followup.tsx", "cash_controls.tsx", "funds_ui.tsx", "payment_rhythm_panel.tsx",
              "platform/recovery_chart.tsx", "settings_fees.tsx", "settings_products.tsx", "settings_tariffs.tsx", "settings_tariff_assistant.tsx"):
        s = (src / f).read_text(encoding="utf-8")
        assert "(schoolCurrency)" in s and "('CDF')" not in s, f


def test_session_renewal_keeps_the_school_currency():
    """Owner 2026-12-15 : « après la mise à jour c'est toujours le FC ». À chaque ouverture ou rechargement, la session est
    renouvelée et l'école renvoyée remplace celle de la connexion : elle doit porter la devise elle aussi."""
    src = (ROOT / "backend" / "src" / "edusync" / "modules" / "iam" / "api" / "router.py").read_text(encoding="utf-8")
    renewal = src[src.index("def refresh_session("):]
    assert "'currency':_school_currency(services,row['school_id'])" in renewal
    app = (ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert "openSchool({token:d.access_token,school:d.school," in app   # l'école du renouvellement est reprise telle quelle


def test_whole_system_follows_the_school_currency():
    """Owner 2026-12-15 : « même le graphique du tableau de bord, donc tout le système doit complètement dépendre de la vraie
    devise ». L'accueil, son briefing, les copies hors ligne (préparées à l'adresse que l'écran demande), la liste des caisses
    et les assistants de frais partent de la devise de l'école ; plus aucun appel ne demande FC en dur."""
    src = ROOT / "frontend" / "src"
    home = (src / "home.tsx").read_text(encoding="utf-8")
    assert "currency:'CDF'" not in home and "sum('CDF'))} FC" not in home
    assert "recoveryMonthly(token,yearId,schoolCurrency())" in (src / "home_briefing.tsx").read_text(encoding="utf-8")
    assert "currency: 'CDF'" not in (src / "offline" / "screen_copies.ts").read_text(encoding="utf-8")
    api = (src / "api.ts").read_text(encoding="utf-8")
    assert "currency='CDF'" not in api and "??'CDF'" not in api
    assert "||'CDF'" not in (src / "finance.tsx").read_text(encoding="utf-8")
    assert "schoolCurrency() === 'USD'" in (src / "cash_desk.tsx").read_text(encoding="utf-8")
    for f in ("settings_tariff_assistant.tsx", "settings_wizards.tsx"):
        assert "default_currency: 'CDF'" not in (src / f).read_text(encoding="utf-8") and "default_currency:'CDF'" not in (src / f).read_text(encoding="utf-8"), f
