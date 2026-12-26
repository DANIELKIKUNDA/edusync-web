"""Guard granular permissions for Intendance dashboard queries."""
from pathlib import Path

ROUTER = (Path(__file__).resolve().parents[1] / "src/edusync/modules/stewardship/api/router.py").read_text(encoding="utf-8")
DASHBOARD = ROUTER.split("@router.get('/dashboard')", 1)[1].split("@router.get('/stock')", 1)[0]


def test_dashboard_requires_inventory_permission():
    assert "'inventory.stock.read','inventory.assets.read','inventory.counts.read','inventory.stock.low_alerts.read'" in DASHBOARD


def test_low_alert_permission_can_access_dashboard_without_stock_read():
    # Each figure stays behind its own right: test_stewardship_rules_20261226.
    assert "'inventory.stock.low_alerts.read'} & set(actor.permissions)" in DASHBOARD

