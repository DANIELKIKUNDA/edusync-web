"""Command « enregistrer les réglages d'impression »."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from edusync.modules.finance_checkout.domain.print_settings import PrintSettingsChange
from edusync.modules.finance_checkout.ports.print_settings import AuditTrail, PrintSettingsStore


@dataclass(slots=True)
class SavePrintSettingsHandler:
    store: PrintSettingsStore
    audit: AuditTrail
    school_id: UUID

    def __call__(self, change: PrintSettingsChange) -> dict[str, Any]:
        settings = change.applied_to(self.store.current())
        saved = self.store.save(settings)
        self.audit.record("PRINT_SETTINGS_UPDATED", "SchoolPrintSettings", self.school_id,
                          {"receipt_policy": settings.receipt_policy, "receipt_format": settings.receipt_format,
                           "receipt_prefix": settings.receipt_prefix, "receipt_copies": settings.receipt_copies})
        return saved
