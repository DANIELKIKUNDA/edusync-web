"""Read side of the stewardship: it never writes."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.stewardship.ports.stewardship import StewardshipReader
from edusync.shared.application.errors import NotFound


def _page(found: tuple[list[dict[str, Any]], int], limit: int, offset: int) -> dict[str, Any]:
    return {"items": found[0], "total": int(found[1]), "limit": limit, "offset": offset}


@dataclass(slots=True)
class StewardshipQueries:
    reader: StewardshipReader

    def dashboard(self, permissions: Collection[str]) -> dict[str, Any]:
        """Each right is checked before its figures are read, not only before they are shown."""
        may = lambda right, read: read() if right in permissions else []
        return {"locations": may("inventory.assets.read", self.reader.locations_by_status), "assets": may("inventory.assets.read", self.reader.assets_by_status),
                "low_stock": may("inventory.stock.low_alerts.read", self.reader.lowest_items), "sale_stock": may("inventory.stock.read", self.reader.products_for_sale)}

    def stock(self, limit: int, offset: int) -> dict[str, Any]:
        return _page(self.reader.items(limit, offset), limit, offset)

    def low_alerts(self, limit: int, offset: int) -> dict[str, Any]:
        return _page(self.reader.items_under_threshold(limit, offset), limit, offset)

    def movements(self, limit: int, offset: int) -> dict[str, Any]:
        return _page(self.reader.movements(limit, offset), limit, offset)

    def assets(self, limit: int, offset: int) -> dict[str, Any]:
        return _page(self.reader.assets(limit, offset), limit, offset)

    def locations(self, limit: int, offset: int) -> dict[str, Any]:
        return _page(self.reader.locations(limit, offset), limit, offset)

    def sale_stock(self) -> dict[str, Any]:
        return {"items": self.reader.sale_shelf()}

    def asset_types(self) -> dict[str, Any]:
        return {"items": self.reader.asset_types()}

    def asset_history(self, asset_id: UUID, limit: int, offset: int) -> dict[str, Any]:
        if not self.reader.asset_exists(asset_id):
            raise NotFound("Bien introuvable")
        return {"items": self.reader.asset_events(asset_id, limit, offset)}

    def counts(self, limit: int, offset: int) -> dict[str, Any]:
        return {"items": self.reader.counts(limit, offset), "limit": limit, "offset": offset}

    def count(self, count_id: UUID) -> dict[str, Any]:
        head = self.reader.count(count_id)
        if not head:
            raise NotFound("Inventaire introuvable")
        return {"count": head, "items": self.reader.count_lines(count_id)}

    def stock_sheet(self) -> list[dict[str, Any]]:
        return self.reader.stock_sheet()
