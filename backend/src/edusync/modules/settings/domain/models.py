from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4


class AcademicYearStatus(StrEnum):
    PREPARED = "PREPARED"
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"
    ARCHIVED = "ARCHIVED"


@dataclass(slots=True)
class AcademicYear:
    school_id: UUID
    code: str
    label: str
    start_date: date
    end_date: date
    id: UUID = field(default_factory=uuid4)
    status: AcademicYearStatus = AcademicYearStatus.PREPARED
    version: int = 1
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        self.code = self.code.strip().upper()
        self.label = self.label.strip()
        if not self.code or not self.label:
            raise ValueError("Code et libellé d'année scolaire obligatoires")
        if self.end_date <= self.start_date:
            raise ValueError("La fin de l'année scolaire doit être postérieure au début")

    def activate(self) -> None:
        if self.status != AcademicYearStatus.PREPARED:
            raise ValueError(f"Impossible d'activer une année {self.status}; réouvrez-la d'abord si nécessaire")
        self.status = AcademicYearStatus.ACTIVE

    def close(self) -> None:
        if self.status != AcademicYearStatus.ACTIVE:
            raise ValueError("Seule l'année active peut être clôturée")
        self.status = AcademicYearStatus.CLOSED

    def archive(self) -> None:
        if self.status != AcademicYearStatus.CLOSED:
            raise ValueError("Une année doit être clôturée avant archivage")
        self.status = AcademicYearStatus.ARCHIVED

    def reopen(self) -> None:
        if self.status not in {AcademicYearStatus.CLOSED, AcademicYearStatus.ARCHIVED}:
            raise ValueError("Seule une année clôturée/archivée peut être réouverte")
        self.status = AcademicYearStatus.PREPARED


@dataclass(frozen=True, slots=True)
class ReadinessItem:
    code: str
    label: str
    state: str
    detail: str
    blocking_only_for: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReadinessSnapshot:
    school_id: UUID
    items: tuple[ReadinessItem, ...]

    @property
    def ready_count(self) -> int:
        return sum(1 for x in self.items if x.state == "READY")

    @property
    def percent(self) -> int:
        # A NOT_APPLICABLE item (e.g. external SMS for a school that sends none) is neither done nor to do: it never
        # lowers the percentage (owner report 2026-10-24: « Tout est prêt » shown with 86 %).
        counted = [x for x in self.items if x.state != "NOT_APPLICABLE"]
        if not counted:
            return 100
        return round(sum(1 for x in counted if x.state == "READY") * 100 / len(counted))


def _money_rules(*, priced: bool, monthly: bool, arrivals_missing: bool, admission_reviewed: bool, payment_rules_set: bool, cashiers: int) -> tuple[ReadinessItem, ...]:
    """What the school alone can decide: a default is never taken for its decision."""
    if priced and not monthly:
        arrivals = ("NOT_APPLICABLE", "Aucun frais mensuel : rien à régler.")
    elif priced and not arrivals_missing:
        arrivals = ("READY", "L’école a dit ce que paie un élève qui arrive en cours d’année.")
    else:
        arrivals = ("TO_CONFIRM", "Dites ce que paie un élève qui arrive en cours d’année." if priced else "Fixez d’abord les tarifs, puis dites ce que paie un élève qui arrive en cours d’année.")
    return (
        ReadinessItem("LATE_ARRIVALS", "Arrivée en cours d’année", *arrivals),
        ReadinessItem("ENROLLMENT_POLICY", "Conditions d’inscription", "READY" if admission_reviewed else "TO_CONFIRM",
                      "L’école a validé ce qu’il faut payer pour être inscrit." if admission_reviewed else "Dites ce qu’il faut payer pour être inscrit, même si la réponse est « rien »."),
        ReadinessItem("PAYMENT_POLICY", "Règles d’encaissement", "READY" if payment_rules_set else "TO_CONFIRM",
                      "L’école a choisi ses règles d’encaissement." if payment_rules_set else "Vérifiez les acomptes, les mois futurs et les modes de paiement, puis enregistrez."),
        ReadinessItem("CASHIER", "Compte du caissier", "READY" if cashiers else "TO_CONFIRM",
                      "Une personne peut encaisser." if cashiers else "Personne ne peut encore encaisser. Donnez son compte au caissier."),
    )


def compute_readiness(*, school_id: UUID, has_identity: bool, active_years: int,
                      enabled_sections: int, enabled_classes: int, active_fee_types: int,
                      active_tariffs: int, internal_notifications_enabled: bool,
                      external_sms_enabled: bool, finance: bool = True,
                      pedagogy: bool = False, pedagogy_leaders: int = 0,
                      monthly_tariffs: int = 0, arrivals_missing: bool = False, admission_reviewed: bool = False,
                      payment_rules_set: bool = False, cashiers: int = 0) -> ReadinessSnapshot:
    """Progressive readiness. Never returns a global product lock."""
    items = (
        ReadinessItem("IDENTITY", "Identité de l'école", "READY" if has_identity else "TO_COMPLETE",
                      "L'école possède une identité minimale." if has_identity else "Compléter l'identité.", ()),
        ReadinessItem("ACADEMIC_YEAR", "Année scolaire", "READY" if active_years == 1 else "TO_CONFIRM",
                      "Une année est active." if active_years == 1 else "Confirmer/activer l'année avant une inscription.",
                      ("ENROLL_STUDENT", "GENERATE_FEES")),
        ReadinessItem("STRUCTURE", "Sections et classes", "READY" if enabled_sections and enabled_classes else "TO_COMPLETE",
                      "Structure opérationnelle." if enabled_sections and enabled_classes else "Sélectionner les sections et ouvrir les classes réellement organisées.",
                      ("ENROLL_STUDENT",)),
        ReadinessItem("FEE_TYPES", "Types de frais", "READY" if active_fee_types else "TO_COMPLETE",
                      "Types de frais disponibles." if active_fee_types else "Confirmer au moins un type de frais avant tarification.",
                      ("CONFIGURE_TARIFF",)),
        ReadinessItem("TARIFFS", "Tarifs", "READY" if active_tariffs else "TO_COMPLETE",
                      "Des tarifs positifs sont actifs." if active_tariffs else "Saisissez les tarifs réels de l'école pour pouvoir générer les frais.",
                      ("GENERATE_FEES",)),
        ReadinessItem("INTERNAL_NOTIFICATIONS", "Notifications internes", "READY" if internal_notifications_enabled else "TO_CONFIRM",
                      "Notifications internes actives." if internal_notifications_enabled else "Activer si l'école souhaite les alertes internes.", ()),
        ReadinessItem("EXTERNAL_SMS", "SMS externes", "READY" if external_sms_enabled else "NOT_APPLICABLE",
                      "Canal SMS activé." if external_sms_enabled else "Désactivé tant qu'aucun fournisseur SMS n'est configuré.",
                      ("SEND_SMS",)),
    )
    if not finance:                                       # modules à la carte: no fee to configure without the finance
        items = tuple(i for i in items if i.code not in ("FEE_TYPES", "TARIFFS"))
    else:                                                 # owner's document, 31/12/2026: 100 % means that the first pupil is billed right. None of these blocks anything.
        at = next(n for n, i in enumerate(items) if i.code == "TARIFFS") + 1
        items = items[:at] + _money_rules(priced=bool(active_tariffs), monthly=bool(monthly_tariffs), arrivals_missing=arrivals_missing, admission_reviewed=admission_reviewed,
                                          payment_rules_set=payment_rules_set, cashiers=cashiers) + items[at:]
    if pedagogy:                                          # its roles already hold it: only their accounts are missing (owner, 2026-12-30)
        items += (ReadinessItem("PEDAGOGY_LEADER", "Comptes de la pédagogie", "READY" if pedagogy_leaders else "TO_COMPLETE",
                                "Le préfet ou un directeur a son compte : la pédagogie lui est déjà ouverte." if pedagogy_leaders else
                                "Créez les comptes du préfet, des directeurs et des enseignants : la pédagogie leur est déjà ouverte.", ()),)
    return ReadinessSnapshot(school_id=school_id, items=items)


POLICY_DEFAULTS: dict[str, dict[str, Any]] = {
    "PAYMENT": {"allow_partial_payments": True, "currencies": ["CDF", "USD"], "implicit_currency_conversion": False},
    "DOCUMENTS": {"receipt_numbering": "SERVER_SEQUENCE", "document_history": True},
    "BACKUP": {"enabled": True, "offsite_required": True},
    "COMMUNICATIONS": {"internal_notifications": True, "external_sms_enabled": False},
}
