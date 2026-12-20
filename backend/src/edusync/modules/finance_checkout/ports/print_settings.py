"""Where the print settings of the school are kept."""
from __future__ import annotations

from typing import Any, Protocol

from edusync.modules.finance_checkout.domain.print_settings import PrintSettings


class PrintSettingsStore(Protocol):
    def current(self) -> PrintSettings: ...

    def save(self, settings: PrintSettings) -> dict[str, Any]:
        """The settings as stored, with their version."""


class AuditTrail(Protocol):
    def record(self, action: str, entity_type: str, entity_id: Any, facts: dict[str, Any]) -> None: ...
