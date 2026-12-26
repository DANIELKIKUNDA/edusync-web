"""Write side of the stewardship: read, let the domain decide, write."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from edusync.modules.audit.domain.audit import AuditRecord
from edusync.modules.audit.ports.repositories import AuditRepository
from edusync.modules.stewardship.domain import rules
from edusync.modules.stewardship.ports.stewardship import AssetRegister, CountBook, Locations, StockBook
from edusync.shared.application.context import ActorContext
from edusync.shared.application.errors import NotFound, Refused


@dataclass(frozen=True, slots=True)
class NewItem:
    code: str
    label: str
    unit: str
    low_threshold: Decimal
    location_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ItemCard:
    label: str
    unit: str
    low_threshold: Decimal
    location_id: UUID | None = None
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class StockMovement:
    item_id: UUID
    movement_type: str
    delta: Decimal
    reason: str
    destination: str | None = None
    reference: str | None = None


@dataclass(frozen=True, slots=True)
class NewAsset:
    asset_type_id: UUID
    quantity: int
    status: str
    tag: str | None = None
    location_id: UUID | None = None
    notes: str | None = None


def _known_location(book: Locations, location_id: UUID | None) -> None:
    if location_id and not book.location_exists(location_id):
        raise NotFound("Local introuvable")


@dataclass(slots=True)
class StockHandler:
    book: StockBook
    audit: AuditRepository
    actor: ActorContext

    def create_item(self, item: NewItem) -> dict[str, Any]:
        code = item.code.strip().upper()
        if self.book.code_taken(code):
            raise Refused("Ce code article existe déjà", 409)
        _known_location(self.book, item.location_id)
        saved = self.book.add_item(code=code, label=item.label.strip(), unit=item.unit.strip(), low_threshold=item.low_threshold, location_id=item.location_id)
        return self._audited("INVENTORY_ITEM_CREATED", saved["id"], {k: v if isinstance(v, (int, str)) else str(v) for k, v in saved.items()})

    def update_item(self, item_id: UUID, card: ItemCard, seen_version: str | None) -> dict[str, Any]:
        version = self.book.item_version(item_id)
        if version is None:
            raise NotFound("Article introuvable")
        rules.same_version(version, seen_version, "Article modifié par un autre utilisateur : rechargez")
        _known_location(self.book, card.location_id)
        saved = self.book.save_item(item_id, label=card.label.strip(), unit=card.unit.strip(), low_threshold=card.low_threshold,
                                    location_id=card.location_id, enabled=card.enabled)
        return self._audited("INVENTORY_ITEM_UPDATED", item_id, {k: v if isinstance(v, (int, str)) else str(v) for k, v in saved.items()})

    def move(self, m: StockMovement) -> dict[str, Any]:
        current = self.book.quantity(m.item_id)
        if current is None:
            raise NotFound("Article introuvable")
        after = rules.stock_after(current, m.delta)
        self.book.move(m.item_id, m.movement_type, m.delta, reason=m.reason, destination=m.destination, reference=m.reference)
        return {"ok": True, "quantity": str(after)}

    def _audited(self, action: str, item_id: UUID, facts: dict[str, Any]) -> dict[str, Any]:
        a = self.actor
        self.audit.append(AuditRecord(action=action, entity_type="inventory_item", entity_id=item_id, actor_user_id=a.user_id, membership_id=a.membership_id,
                                      school_id=a.school_id, source=a.source, new_data={k: str(v) if v is not None else None for k, v in facts.items()}))
        return facts


@dataclass(slots=True)
class AssetHandler:
    register: AssetRegister

    def create(self, asset: NewAsset) -> dict[str, Any]:
        if not self.register.asset_type_exists(asset.asset_type_id):
            raise NotFound("Type de bien introuvable")
        _known_location(self.register, asset.location_id)
        return {"id": str(self.register.add_asset(asset_type_id=asset.asset_type_id, tag=asset.tag, quantity=asset.quantity, location_id=asset.location_id,
                                                  status=asset.status, notes=asset.notes))}

    def edit(self, asset_id: UUID, *, tag: str | None, notes: str | None, quantity: int, version: int) -> dict[str, Any]:
        old = self._asset(asset_id)
        rules.editable_asset(old["status"])
        rules.same_version(int(old["version"]), version, "Fiche modifiée entre-temps : actualisez les données")
        if rules.edit_changes_nothing(old, tag=tag, notes=notes, quantity=quantity):
            return {"ok": True, "version": version}
        return {"ok": True, "version": self.register.edit_asset(asset_id, tag=tag, notes=notes, quantity=quantity,
                                                                 reason="Modification de la fiche patrimoniale (référence, quantité ou observations)")}

    def change_status(self, asset_id: UUID, *, status: str, reason: str, location_id: UUID | None) -> dict[str, Any]:
        old = self._asset(asset_id)
        rules.editable_asset(old["status"], "Un bien sorti du patrimoine ne peut plus changer de statut ou de local")
        _known_location(self.register, location_id)
        if rules.status_change_changes_nothing(old, status=status, location_id=location_id):
            return {"ok": True, "unchanged": True}
        self.register.change_status(old, status, location_id, reason)
        return {"ok": True}

    def record_repair(self, asset_id: UUID, *, completed: bool, reason: str) -> dict[str, Any]:
        old = self._asset(asset_id)
        status = rules.repair_target(old["status"], completed=completed)
        self.register.record_repair(old, status, reason.strip())
        return {"ok": True, "status": status}

    def _asset(self, asset_id: UUID):
        found = self.register.asset(asset_id)
        if not found:
            raise NotFound("Bien introuvable")
        return found


@dataclass(slots=True)
class CountHandler:
    book: CountBook

    def open(self, notes: str | None) -> dict[str, Any]:
        return {"id": str(self.book.open(notes))}

    def write_line(self, count_id: UUID, *, item_id: UUID, counted: Decimal, reason: str | None) -> dict[str, Any]:
        rules.open_count(self._status(count_id))
        theoretical = self.book.quantity(item_id)
        if theoretical is None:
            raise NotFound("Article introuvable")
        variance = rules.justified_variance(counted, theoretical, reason)
        self.book.write_line(count_id, item_id, theoretical=theoretical, counted=counted, reason=reason)
        return {"variance": str(variance)}

    def validate(self, count_id: UUID) -> dict[str, Any]:
        rules.open_count(self._status(count_id), "Cet inventaire est déjà validé")
        lines = self.book.lines_to_validate(count_id)
        rules.something_counted(lines)
        for line in lines:
            delta = rules.justified_variance(line["counted_quantity"], line["theoretical_quantity"], line["reason"])
            if not delta:
                continue
            # Apply the variance observed at count time to the CURRENT stock: movements recorded between counting
            # and validation are preserved, and the movement ledger keeps summing to the quantity.
            current = self.book.quantity(line["item_id"])
            if current is None:
                raise Refused("Article désactivé ou introuvable : inventaire à revoir", 409)
            rules.stock_after(current, delta, message="Écart incompatible avec le stock actuel : recomptez cet article")
            self.book.move(line["item_id"], "COUNT_ADJUSTMENT", delta, reason=line["reason"], reference=str(count_id))
        self.book.validate(count_id)
        return {"status": "VALIDATED"}

    def _status(self, count_id: UUID) -> str:
        status = self.book.count_status(count_id)
        if status is None:
            raise NotFound("Inventaire introuvable")
        return status
