"""Vigie EduSync: from measured facts to the anomalies a school must handle. Pure rules.

Role names are deliberately absent: a custom or delegated role is told as soon as it receives the capability."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from edusync.shared.domain.errors import RuleViolation

Row = Mapping[str, Any]
_HOUR = 3600
FLOOD = 3                       # below this number, failures or reversals are ordinary life


@dataclass(frozen=True)
class Finding:
    rule: str
    fingerprint: str
    domain: str
    severity: str
    title: str
    summary: str
    explanation: str
    recommendation: str
    capability: str
    target: str
    metric: dict
    scope_type: str | None = None
    scope_value: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return self.rule, self.fingerprint

    @property
    def about_money(self) -> bool:
        return self.domain in ("FINANCE", "CASH") or self.rule == "ENROLLMENTS_WITHOUT_CHARGES"


@dataclass(frozen=True)
class SchoolFacts:
    late_classes: Sequence[Row]              # at least 3 pupils and 35 % with two overdue months or more
    forgotten_sessions: Sequence[Row]        # opened on an earlier day
    without_charges: int
    waiting_dossiers: Row                    # n, oldest
    unprinted_receipts: Row                  # n, failed
    failed_messages: Row                     # n, attempts
    sync_conflicts: int
    reversals: Row                           # n, amount


def anomalies(facts: SchoolFacts, now: datetime) -> list[Finding]:
    """Backlogs are aggregated: one actionable incident instead of flooding the managers."""
    found = [_late_class(r) for r in facts.late_classes] + [_forgotten_session(r, now) for r in facts.forgotten_sessions]
    if n := facts.without_charges:
        found.append(Finding("ENROLLMENTS_WITHOUT_CHARGES", "school", "CONFIGURATION", "CRITICAL",
            "Obligations financières manquantes", f"{n} inscription(s) validée(s) n'ont aucune obligation financière active.",
            "Ces élèves peuvent apparaître comme en ordre alors qu'aucun frais n'a été généré.",
            "Vérifiez les barèmes et régénérez les obligations avant les prochains encaissements.",
            "settings.tariffs.read", "/settings?view=tariffs", {"enrollments": n}))
    if n := facts.waiting_dossiers["n"]:
        age = max(2, (now - facts.waiting_dossiers["oldest"]).days)
        found.append(Finding("STALE_ENROLLMENT_DOSSIERS", "school", "SCHOOLING",
            "CRITICAL" if age >= 7 else "WARNING", "Dossiers d'inscription en attente",
            f"{n} dossier(s) attendent depuis plus de 48 heures ; le plus ancien a {age} jour(s).",
            "Un dossier non finalisé peut cacher un paiement attendu, une pièce manquante ou une famille sans réponse.",
            "Ouvrez les dossiers, attribuez chaque blocage et clôturez ou relancez les familles concernées.",
            "students.read", "/enrollments?view=pending", {"pending": n, "oldest_days": age}))
    if n := facts.unprinted_receipts["n"]:
        failed = facts.unprinted_receipts["failed"]
        found.append(Finding("RECEIPT_PRINT_BACKLOG", "school", "FINANCE", "WARNING",
            "Reçus à imprimer ou en échec", f"{n} reçu(s) demandent une intervention, dont {failed} en échec.",
            "La preuve papier d'un encaissement n'est pas confirmée tant que le travail d'impression reste en attente ou en échec.",
            "Relancez l'impression, vérifiez l'imprimante puis confirmez la remise des reçus.",
            "finance.receipts.read", "/finance?view=receipts", {"backlog": n, "failed": failed}))
    if (n := facts.failed_messages["n"]) >= FLOOD:
        found.append(Finding("COMMUNICATION_DELIVERY_FAILURES", "school", "TECHNICAL", "CRITICAL",
            "Messages non remis", f"{n} envoi(s) ont échoué pendant les dernières 24 heures.",
            "Plusieurs échecs rapprochés indiquent un problème de fournisseur, de crédit ou de coordonnées destinataires.",
            "Vérifiez le fournisseur, le solde et les erreurs, puis relancez uniquement les envois corrigés.",
            "communications.read", "/communications?view=deliveries", {"failed": n, "attempts": facts.failed_messages["attempts"]}))
    if (n := facts.sync_conflicts) >= FLOOD:
        found.append(Finding("SYNC_CONFLICT_BACKLOG", "school", "TECHNICAL", "CRITICAL",
            "Conflits de synchronisation à traiter", f"{n} opération(s) hors ligne ont été rejetées ou mises en conflit cette semaine.",
            "Ces opérations ne sont pas silencieusement perdues, mais leur résultat métier doit être arbitré.",
            "Ouvrez les conflits, comparez les versions et réconciliez prioritairement les opérations financières.",
            "sync.conflicts.read", "/settings?view=sync-conflicts", {"conflicts": n}))
    if (n := facts.reversals["n"]) >= FLOOD:
        found.append(Finding("PAYMENT_REVERSAL_SPIKE", "school", "FINANCE", "CRITICAL",
            "Volume inhabituel d'annulations", f"{n} annulation(s) ou remboursement(s) ont été enregistrés en 24 heures.",
            "Une concentration d'annulations peut être légitime, mais elle exige une revue du journal et des motifs.",
            "Contrôlez les auteurs, les motifs et les pièces justificatives avant la clôture de caisse.",
            "audit.school.read", "/finance?view=audit", {"reversals": n, "amount": str(facts.reversals["amount"])}))
    return found


def _late_class(r: Row) -> Finding:
    return Finding("FINANCE_CLASS_INSOLVENCY", str(r["id"]), "FINANCE",
        "CRITICAL" if float(r["rate"]) >= 60 else "WARNING", f"Risque financier élevé — {r['label']}",
        f"{r['late']} élève(s) sur {r['total']} ont au moins deux mensualités impayées ({r['rate']} %).",
        "La proportion dépasse le seuil de surveillance de 35 % et concerne au moins trois élèves.",
        "Ouvrez le recouvrement de cette classe, vérifiez les causes et assignez une action de relance.",
        "finance.recovery.monthly.read", f"/finance?view=recovery&class={r['id']}",
        {"late": r["late"], "total": r["total"], "rate": str(r["rate"])}, "SECTION", r["section_code"])


def _forgotten_session(r: Row, now: datetime) -> Finding:
    hours = max(1, int((now - r["opened_at"]).total_seconds() // _HOUR))
    return Finding("CASH_SESSION_NOT_CLOSED", str(r["id"]), "CASH", "CRITICAL",
        "Caisse non clôturée", f"La caisse de {r['cashier']} est ouverte depuis {hours} heure(s).",
        "Une caisse d'une journée antérieure est toujours ouverte et compromet le contrôle quotidien.",
        "Demandez la clôture et vérifiez le journal avant toute réouverture.", "finance.cash.other.read",
        f"/finance?view=cash&session={r['id']}", {"hours_open": hours, "cashier": r["cashier"]})


@dataclass(frozen=True)
class Reminder:
    remind: bool
    escalate: bool


def reminder(incident: Row, severity: str, now: datetime) -> Reminder:
    """Unacknowledged incidents escalate after 48 h and remind every 12 h; owned work remains on a daily cadence."""
    overdue = incident["response_status"] == "NEW" and (now - incident["opened_at"]).total_seconds() >= 48 * _HOUR
    last = incident["last_notified_at"]
    due = last is None or (now - last).total_seconds() >= (12 if overdue else 24) * _HOUR
    return Reminder(due, overdue and severity != "CRITICAL")


STATES = ("active", "resolved", "all")
READ, EVALUATE = "notifications.internal.read", "notifications.internal.configure"


def check_action(incident: Row, action: str) -> None:
    if action == "close" and incident["condition_status"] == "OPEN":
        raise RuleViolation("L'anomalie existe encore : traitez-la avant de la fermer.")
