"""How the school prints its receipts and reports."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PrintSettings:
    receipt_policy: str = "NONE"
    receipt_format: str = "80MM"
    receipt_prefix: str = "REC"
    receipt_copies: int = 1
    report_prefix: str = "RAP"
    signatory_name: str | None = None
    signatory_title: str | None = None
    show_school_logo: bool = True


@dataclass(frozen=True, slots=True)
class PrintSettingsChange:
    """What the screen sends; a signatory or a logo left out (None) keeps the stored value, an empty text clears it."""
    receipt_policy: str
    receipt_format: str
    receipt_prefix: str
    receipt_copies: int
    report_prefix: str
    signatory_name: str | None = None
    signatory_title: str | None = None
    show_school_logo: bool | None = None

    def applied_to(self, current: PrintSettings) -> PrintSettings:
        def kept(new: str | None, old: str | None) -> str | None:
            return old if new is None else (new.strip() or None)
        return PrintSettings(self.receipt_policy, self.receipt_format, self.receipt_prefix.upper(), self.receipt_copies, self.report_prefix.upper(),
                             kept(self.signatory_name, current.signatory_name), kept(self.signatory_title, current.signatory_title),
                             current.show_school_logo if self.show_school_logo is None else self.show_school_logo)
