"""Printed lists: register of enrollments (owner decision 2026-10-30) and the criteria written at the top of each list."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable
from uuid import UUID

from edusync.modules.schooling.ports.admission import EnrollmentRows

ENROLL_KIND = {"NEW": "Nouvelle", "REENROLLMENT": "Réinscription", "TRANSFER_IN": "Transfert entrant"}
ENROLL_STATUS = {"DRAFT": "Brouillon", "VALIDATED": "Validée", "CANCELLED": "Annulée", "COMPLETED": "Terminée"}
ENROLL_HEADERS = ["Matricule", "Élève", "Sexe", "Classe", "Section", "Option", "Type", "Date d'inscription", "Statut"]
CHOSEN_YEAR = "Année sélectionnée"


def _chosen(value: Any, none: str = "Toutes") -> str:
    return "sélectionnée" if value else none


@dataclass(slots=True)
class EnrollmentRegister:
    """One business capability for PDF / Excel / print; the reader's scope is applied when the rows are read."""
    rows: EnrollmentRows
    sections: list[str] | None = None           # None for both: the whole school
    classes: list[str] | None = None

    @classmethod
    def within(cls, rows: EnrollmentRows, scopes: Iterable[tuple[str, str | None]]) -> "EnrollmentRegister":
        if not scopes or any(kind == "SCHOOL" for kind, _ in scopes):
            return cls(rows)
        sections = sorted({str(v).upper() for kind, v in scopes if kind == "SECTION" and v})
        classes = sorted({str(v).upper() for kind, v in scopes if kind == "CLASS" and v})
        if not sections and not classes:
            raise PermissionError("Périmètre d’export absent")
        return cls(rows, sections, classes)

    def _read(self, year_id: UUID | None, section_id: UUID | None, class_id: UUID | None, status: str | None) -> list[dict[str, Any]]:
        return self.rows.register(year_id=year_id, section_id=section_id, class_id=class_id, status=status, sections=self.sections, classes=self.classes)

    @staticmethod
    def _line(r: dict[str, Any]) -> list[str]:
        return [r["matricule"], r["student"], r["gender"] or "", r["class_label"], r["section_label"], r["option_label"] or "",
                ENROLL_KIND.get(r["enrollment_kind"], r["enrollment_kind"] or ""), r["enrolled_on"].strftime("%d/%m/%Y") if r["enrolled_on"] else "",
                ENROLL_STATUS.get(r["status"], r["status"])]

    def printed(self, year_id, section_id, class_id, status) -> tuple[list[str], list[list[str]]]:
        rows = self._read(year_id, section_id, class_id, status)
        filters = [f"Année : {(rows[0]['year_label'] if rows else None) or 'année active'}", f"Section : {_chosen(section_id, 'Toutes (de votre périmètre)')}",
                   f"Classe : {_chosen(class_id)}", f"Statut : {ENROLL_STATUS.get(status, 'Tous') if status else 'Tous'}"]
        return filters, [self._line(r) for r in rows]

    def for_the_device(self, year_id, section_id, class_id) -> list[dict[str, Any]]:
        return [{"section_id": str(r["section_id"]), "class_id": str(r["class_id"]), "cells": self._line(r)} for r in self._read(year_id, section_id, class_id, None)]


def student_list_criteria(year_label: str | None, *, all_years: bool, section_id, class_id, option_id, status, gender, kind_label: str | None, q: str | None) -> list[str]:
    out = ["Périmètre : tout l’historique" if all_years else f"Année : {year_label or CHOSEN_YEAR}", f"Section : {_chosen(section_id)}", f"Classe : {_chosen(class_id)}",
           f"Option : {_chosen(option_id)}", f"Statut : {status or 'Tous'}", f"Sexe : {gender or 'M/F'}"]
    return out + ([f"Liste : {kind_label}"] if kind_label else []) + ([f"Recherche : {q}"] if q else [])


def family_list_criteria(year_label: str | None, *, enrolled_only: bool, contact_status: str | None, q: str | None) -> list[str]:
    out = [f"Année : {year_label or CHOSEN_YEAR}", "Inscrits dans l’année consultée" if enrolled_only else "Répertoire global"]
    if contact_status:
        out.append("Contacts à compléter" if contact_status == "TO_COMPLETE" else "Contacts complets")
    return out + ([f"Recherche : {q}"] if q else [])

