"""Backend regression guards for Intendance exports and tenant ownership."""
from pathlib import Path

from _adapter_calls import index_of
from _adapter_calls import with_called_methods

_ADAPTERS = ('postgres_stewardship',)

def _adapters() -> str:
    """The SQL moved to adapters (architecture of 20/12/2026): the checks look there too."""
    return "".join((Path(__file__).resolve().parents[1] / "src/edusync/adapters" / f"{n}.py").read_text(encoding="utf-8")
                   for n in _ADAPTERS)


ROOT = Path(__file__).resolve().parents[1] / "src/edusync/modules/stewardship/api"
ROUTER = (ROOT / "router.py").read_text(encoding="utf-8")


def _section(marker: str) -> str:
    return ROUTER.split(marker, 1)[1].split("\n@router.", 1)[0]


def test_stock_export_has_dedicated_capability_and_school_filter():
    section = _section("@router.get('/stock/export.xlsx')")
    assert "need(actor,'inventory.stock.export_xlsx')" in section
    assert "school_id=:sid" in (section + _adapters())
    assert "no-store" in section


def test_count_export_checks_ownership_before_reading_lines():
    section = _section("@router.get('/counts/{count_id}/export.xlsx')")
    assert "need(actor,'inventory.counts.export')" in section
    assert "inventory_counts WHERE id=:id AND school_id=:sid" in (section + _adapters())
    assert "if head is None:raise HTTPException(404" in section
    assert "l.school_id=:sid" in (section + _adapters())


def test_asset_relocation_checks_school_location():
    section = _section("@router.post('/assets/{asset_id}/status')")
    assert "inventory_locations WHERE id=:id AND school_id=:sid" in (section + _adapters())


def test_stock_card_update_checks_school_location():
    section = _section("@router.put('/items/{item_id}')")
    assert "inventory_locations WHERE id=:id AND school_id=:sid" in (section + _adapters())


def test_count_line_rejects_unexplained_variance():
    section = _section("@router.post('/counts/{count_id}/lines')")
    assert "Justification requise pour chaque écart" in with_called_methods(section)


def test_workbook_escapes_formula_like_user_values():
    from edusync.modules.stewardship.api.workbook import workbook_bytes
    from openpyxl import load_workbook
    from io import BytesIO
    data = workbook_bytes("Stock", ["Article"], [("=1+1",), ("+SUM(1,2)",)])
    sheet = load_workbook(BytesIO(data)).active
    assert sheet["A2"].value == "=1+1"
    assert sheet["A2"].data_type == "s"
    assert sheet["A3"].value == "+SUM(1,2)"


def test_repair_completion_requires_repairable_status():
    section = _section("@router.post('/assets/{asset_id}/repairs')")
    assert "rules.repair_target(old['status'], completed=b.completed)" in with_called_methods(section)
    from edusync.modules.stewardship.domain.rules import repair_target
    from edusync.shared.domain.errors import RuleViolation
    assert repair_target("IN_REPAIR", completed=True) == "GOOD" and repair_target("GOOD", completed=False) == "IN_REPAIR"
    for status, completed, message in (("GOOD", True, "Aucune réparation en cours à clôturer"),
                                       ("DISPOSED", False, "Réparation impossible pour un bien perdu ou sorti du patrimoine")):
        try:
            repair_target(status, completed=completed)
        except RuleViolation as e:
            assert str(e) == message
        else:
            raise AssertionError((status, completed))


def test_asset_edit_uses_distinct_audit_event():
    section = _section("@router.put('/assets/{asset_id}')")
    assert "'UPDATE',:reason" in (section + _adapters())
    migration = (Path(__file__).resolve().parents[1] / "migrations/0099_stewardship_asset_update_event.sql").read_text(encoding="utf-8")
    assert "'UPDATE'" in migration


def test_inventory_detail_joins_items_with_tenant_key():
    section = _section("@router.get('/counts/{count_id}')")
    assert "i.id=l.item_id AND i.school_id=l.school_id" in (section + _adapters())


def test_movement_list_joins_items_with_tenant_key():
    section = _section("@router.get('/stock/movements')")
    assert "i.id=m.item_id AND i.school_id=m.school_id" in (section + _adapters())


def test_assets_join_types_and_locations_with_tenant_key():
    section = _section("@router.get('/assets')")
    assert "t.id=a.asset_type_id AND t.school_id=a.school_id" in (section + _adapters())
    assert "l.id=a.location_id AND l.school_id=a.school_id" in (section + _adapters())


def test_stock_print_requires_independent_permission():
    section = _section("@router.get('/stock/print.pdf')")
    assert "need(actor,'inventory.stock.sheet.print')" in section
    assert "school_id=:sid" in (section + _adapters())
    assert "application/pdf" in section


def test_inventory_print_requires_ownership_and_print_capability():
    section = _section("@router.get('/counts/{count_id}/print.pdf')")
    assert "need(actor,'inventory.counts.export')" in section
    assert "inventory_counts WHERE id=:id AND school_id=:sid" in (section + _adapters())
    assert "if code is None:raise HTTPException(404" in section
    assert "l.school_id=:sid" in (section + _adapters())


def test_pdf_renderer_escapes_user_content():
    assert "escape(str(v)" in ROUTER
    assert "repeatRows=1" in ROUTER


def test_disposed_asset_cannot_be_reactivated():
    section = _section("@router.post('/assets/{asset_id}/status')")
    assert "rules.editable_asset(old['status']," in with_called_methods(section)
    from edusync.modules.stewardship.domain.rules import editable_asset
    from edusync.shared.domain.errors import RuleViolation
    editable_asset("GOOD")
    try:
        editable_asset("DISPOSED")
    except RuleViolation:
        pass
    else:
        raise AssertionError("a disposed asset must stay frozen")


def test_asset_status_noop_does_not_append_event():
    section = _section("@router.post('/assets/{asset_id}/status')")
    assert "return {'ok':True,'unchanged':True}" in with_called_methods(section)
    commands = (ROOT.parent / "application/commands.py").read_text(encoding="utf-8")
    run = commands[commands.index("def asset_status_run("):]
    run = run[:run.find("\ndef ", 1) if "\ndef " in run[1:] else len(run)]
    assert run.index("unchanged") < index_of(run, "UPDATE inventory_assets")    # no event when nothing changes


def test_stock_movement_rejects_disabled_items():
    commands = (ROOT.parent / "application/commands.py").read_text(encoding="utf-8")
    section = commands.split("def apply_movement(", 1)[1].split(chr(10) + "def ", 1)[0]
    assert "AND enabled FOR UPDATE" in (section + _adapters())


def test_inventory_validation_handles_disabled_items_without_server_error():
    section = _section("@router.post('/counts/{count_id}/validate')")
    assert "AND enabled FOR UPDATE" in (section + _adapters())
    assert "scalar_one_or_none()" in (section + _adapters())
    assert "Article désactivé ou introuvable" in with_called_methods(section)


def test_inventory_validation_uses_deterministic_item_lock_order():
    section = _section("@router.post('/counts/{count_id}/validate')")
    assert "WHERE count_id=:cid AND school_id=:sid ORDER BY item_id" in (section + _adapters())


def test_asset_history_is_bounded_and_tenant_scoped():
    section = _section("@router.get('/assets/{asset_id}/history')")
    assert "Query(100,ge=1,le=500)" in section
    assert "LIMIT :limit OFFSET :offset" in (section + _adapters())
    assert "inventory_assets WHERE id=:id AND school_id=:sid" in (section + _adapters())


def test_count_line_snapshot_locks_active_item():
    section = _section("@router.post('/counts/{count_id}/lines')")
    assert "AND enabled FOR UPDATE" in (section + _adapters())
    assert "SELECT status FROM inventory_counts" in (section + _adapters())


def test_stock_writes_normalize_and_bound_idempotency_keys():
    for marker in ("@router.post('/items'", "def movement("):
        section = _section(marker)
        assert "Idempotency-Key trop longue" in section
        assert "idempotency_key=idempotency_key.strip()" in section


def test_workbook_preserves_numeric_quantities():
    from decimal import Decimal
    from io import BytesIO
    from openpyxl import load_workbook
    from edusync.modules.stewardship.api.workbook import workbook_bytes
    sheet = load_workbook(BytesIO(workbook_bytes("Stock", ["Quantity"], [(Decimal("12.5"),)]))).active
    assert sheet["A2"].data_type == "n"
    assert sheet["A2"].value == 12.5
