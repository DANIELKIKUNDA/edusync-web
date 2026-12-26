"""The stewardship without a database: stock, assets, counts, and what each right may read."""
from decimal import Decimal as D
from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.modules.stewardship.application.commands import AssetHandler, CountHandler, ItemCard, NewAsset, NewItem, StockHandler, StockMovement
from edusync.modules.stewardship.application.queries import StewardshipQueries
from edusync.shared.application.errors import NotFound, Refused

ACTOR = SimpleNamespace(user_id=uuid4(), membership_id=uuid4(), school_id=uuid4(), source="WEB")


class Book:
    """In memory; a disabled item has no quantity, exactly like the SQL."""

    def __init__(self):
        self.stock, self.moves, self.events, self.audit, self.lines, self.status = {}, [], [], [], [], "DRAFT"
        self.places, self.found = set(), None

    def append(self, record): self.audit.append(record)
    def location_exists(self, i): return i in self.places
    def code_taken(self, code): return code == "CRAIE"
    def add_item(self, **k): self.saved = k; return {"id": uuid4(), "quantity": D(0), "version": 1, "code": k["code"]}
    def item_version(self, i): return 4 if i in self.stock else None
    def save_item(self, i, **k): return {"id": i, "version": 5, **k}
    def quantity(self, i): return self.stock.get(i)
    def move(self, i, kind, delta, **k): self.stock[i] += delta; self.moves.append((kind, delta, k))
    def asset_type_exists(self, i): return True
    def add_asset(self, **k): self.events.append("CREATE"); return uuid4()
    def asset(self, i): return self.found
    def edit_asset(self, i, **k): self.events.append("UPDATE"); return 8
    def change_status(self, asset, status, place, reason): self.events.append((asset["status"], status, place))
    def record_repair(self, asset, status, reason): self.events.append((status, reason))
    def open(self, notes): return uuid4()
    def count_status(self, i): return self.status
    def write_line(self, c, i, **k): self.lines.append({"item_id": i, "theoretical_quantity": k["theoretical"], "counted_quantity": k["counted"], "reason": k["reason"]})
    def lines_to_validate(self, c): return self.lines
    def validate(self, c): self.status = "VALIDATED"


@pytest.fixture
def book(): return Book()


def test_a_new_item_starts_clean_and_its_code_is_unique(book):
    out = StockHandler(book, book, ACTOR).create_item(NewItem(" stylo ", " Stylo ", " pièce ", D(5)))
    assert book.saved["code"] == "STYLO" and book.saved["label"] == "Stylo" and out["quantity"] == "0" and out["version"] == 1
    assert book.audit[0].action == "INVENTORY_ITEM_CREATED"
    with pytest.raises(Refused, match="existe déjà"):
        StockHandler(book, book, ACTOR).create_item(NewItem("craie", "Craie", "boîte", D(0)))
    with pytest.raises(NotFound, match="Local"):
        StockHandler(book, book, ACTOR).create_item(NewItem("x", "Xx", "b", D(0), uuid4()))


def test_an_item_card_changed_by_someone_else_is_not_overwritten(book):
    item = uuid4(); book.stock[item] = D(3); stock = StockHandler(book, book, ACTOR)
    assert stock.update_item(item, ItemCard("A", "b", D(1)), '"4"')["version"] == 5
    with pytest.raises(Refused, match="autre utilisateur"):
        stock.update_item(item, ItemCard("A", "b", D(1)), '"3"')
    with pytest.raises(NotFound):
        stock.update_item(uuid4(), ItemCard("A", "b", D(1)), None)


def test_stock_never_goes_below_zero_and_a_disabled_item_does_not_move(book):
    item = uuid4(); book.stock[item] = D(3); stock = StockHandler(book, book, ACTOR)
    assert stock.move(StockMovement(item, "ISSUE", D(-2), "classe"))["quantity"] == "1"
    with pytest.raises(Refused, match="Stock insuffisant"):
        stock.move(StockMovement(item, "ISSUE", D(-2), "classe"))
    with pytest.raises(NotFound):
        stock.move(StockMovement(uuid4(), "RECEIPT", D(2), "achat"))
    assert len(book.moves) == 1


def asset(status="GOOD", **k): return {"id": uuid4(), "version": 7, "asset_tag": "T", "notes": None, "quantity": 1, "status": status, "location_id": None, **k}


def test_nothing_is_written_in_the_history_when_nothing_changes(book):
    register = AssetHandler(book); book.found = asset()
    assert register.change_status(uuid4(), status="GOOD", reason="rien", location_id=None) == {"ok": True, "unchanged": True}
    assert register.edit(uuid4(), tag="T", notes=None, quantity=1, version=7) == {"ok": True, "version": 7} and book.events == []
    assert register.edit(uuid4(), tag="U", notes=None, quantity=1, version=7)["version"] == 8 and book.events == ["UPDATE"]
    with pytest.raises(Refused, match="entre-temps"):
        register.edit(uuid4(), tag="V", notes=None, quantity=1, version=6)


def test_an_asset_out_of_the_inventory_is_frozen_and_a_place_must_exist(book):
    register = AssetHandler(book); book.found = asset("DISPOSED")
    with pytest.raises(Refused, match="sorti du patrimoine"):
        register.change_status(uuid4(), status="GOOD", reason="retour", location_id=None)
    book.found = asset()
    with pytest.raises(NotFound, match="Local"):
        register.change_status(uuid4(), status="LOST", reason="vol", location_id=uuid4())
    assert register.record_repair(uuid4(), completed=False, reason=" pied cassé ")["status"] == "IN_REPAIR" and book.events == [("IN_REPAIR", "pied cassé")]
    book.found = None
    with pytest.raises(NotFound):
        register.record_repair(uuid4(), completed=True, reason="fini")
    assert register.create(NewAsset(uuid4(), 1, "GOOD"))["id"]


def test_validating_a_count_applies_the_gap_to_the_stock_of_today(book):
    item = uuid4(); book.stock[item] = D(10); count = CountHandler(book); c = uuid4()
    with pytest.raises(Refused, match="Aucun comptage"):
        count.validate(c)
    with pytest.raises(Refused, match="Justification"):
        count.write_line(c, item_id=item, counted=D(8), reason=" ")
    assert count.write_line(c, item_id=item, counted=D(8), reason="cassés") == {"variance": "-2"}
    book.stock[item] = D(15)                                  # five arrived between the count and its validation
    assert count.validate(c) == {"status": "VALIDATED"} and book.stock[item] == D(13)
    assert book.moves[0][0] == "COUNT_ADJUSTMENT" and book.moves[0][2]["reference"] == str(c)
    with pytest.raises(Refused, match="déjà validé"):
        count.validate(c)
    with pytest.raises(Refused):
        count.write_line(c, item_id=item, counted=D(8), reason="x")


def test_an_item_disabled_after_the_count_stops_the_validation(book):
    item = uuid4(); book.stock[item] = D(10); count = CountHandler(book)
    count.write_line(uuid4(), item_id=item, counted=D(8), reason="cassés"); del book.stock[item]
    with pytest.raises(Refused, match="désactivé ou introuvable"):
        count.validate(uuid4())
    assert book.status == "DRAFT"


def test_each_right_reads_only_its_figures():
    read = []
    class Reader:
        def __getattr__(self, name): return lambda: read.append(name) or [name]
    q = StewardshipQueries(Reader())
    assert q.dashboard({"inventory.stock.low_alerts.read"}) == {"locations": [], "assets": [], "low_stock": ["lowest_items"], "sale_stock": []} and read == ["lowest_items"]
    assert set(q.dashboard({"inventory.assets.read", "inventory.stock.read"})) == {"locations", "assets", "low_stock", "sale_stock"}
    assert read[1:] == ["locations_by_status", "assets_by_status", "products_for_sale"]
