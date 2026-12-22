"""Guard granular permissions for Intendance dashboard queries."""
from pathlib import Path
from _adapter_calls import with_called_methods

ROUTER = (Path(__file__).resolve().parents[1] / "src/edusync/modules/stewardship/api/router.py").read_text(encoding="utf-8")
QUERIES = (Path(__file__).resolve().parents[1] / "src/edusync/modules/stewardship/application/queries.py").read_text(encoding="utf-8")
# the route (permission gate) and the dashboard query it runs (each dataset gated before its SQL)
DASHBOARD = (ROUTER.split("@router.get('/dashboard')", 1)[1].split("@router.get('/stock')", 1)[0]
             + QUERIES[QUERIES.index("def dashboard("):].split("\ndef ", 1)[0])


def test_dashboard_requires_inventory_permission():
    assert "'inventory.stock.read','inventory.assets.read','inventory.counts.read','inventory.stock.low_alerts.read'" in DASHBOARD


def test_low_alert_permission_can_access_dashboard_without_stock_read():
    # The dashboard guard must admit the dedicated alert capability;
    # each SQL dataset remains protected by its own permission.
    assert "'inventory.stock.low_alerts.read'} & set(actor.permissions)" in DASHBOARD
    assert "if 'inventory.stock.read' in permissions else []" in with_called_methods(DASHBOARD)


def test_dashboard_authorizes_queries_before_execution():
    for permission, dataset in (
        ("inventory.assets.read", "locations"),
        ("inventory.assets.read", "assets"),
        ("inventory.stock.low_alerts.read", "low"),
        ("inventory.stock.read", "sales"),
    ):
        query_line = next(line for line in DASHBOARD.splitlines() if line.strip().startswith(dataset + "=PostgresStewardshipDesk(c)."))
        assert "if '" + permission + "' in permissions else []" in query_line


def test_dashboard_keeps_response_contract():
    assert "return {'locations':locations,'assets':assets,'low_stock':low,'sale_stock':sales}" in with_called_methods(DASHBOARD)
