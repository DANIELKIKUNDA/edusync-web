"""What the school's leaders are told when something happens, and who is told. Pure rules and words."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

# Audience → capabilities (standard roles, CAPABILITY_REGISTRY):
#   FINANCE   gestionnaire, promoteur, responsable financier          (finance.cash.other.read)
#   ACADEMIC  préfet des études, direction de section, directeur des études, gestionnaire, promoteur (headcounts.by_option.read)
#   DECISIONS ceux qui accordent dérogations et réductions             (finance.decisions.create)
AUDIENCES: dict[str, tuple[str, ...]] = {
    "FINANCE": ("finance.cash.other.read",),
    "ACADEMIC": ("headcounts.by_option.read",),
    "DECISIONS": ("finance.decisions.create",),
}
SEVERITIES = ("INFO", "WARNING", "CRITICAL")
SUPERVISION = "SUPERVISION"


@dataclass(frozen=True, slots=True)
class Target:
    """Who is told: the people who hold one of these rights, a section-scoped role only for its own section."""
    capabilities: tuple[str, ...]
    category: str
    scope_type: str | None = None
    scope_value: str | None = None


def audience(name: str, section: str | None = None) -> Target:
    return Target(AUDIENCES[name], f"ALERT_{name}", "SECTION" if section else None, section)


def holders_of(capability: str, scope_type: str | None = None, scope_value: str | None = None) -> Target:
    """From capability and delegated scope, never from a hard-coded role name."""
    return Target((capability,), SUPERVISION, scope_type, scope_value)


@dataclass(frozen=True, slots=True)
class Alert:
    target: Target
    title: str
    body: str
    dedupe_key: str
    link_path: str | None = None
    severity: str = "INFO"
    email: bool = False
    caused_by: UUID | None = None        # never told about their own action

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError("Gravité inconnue")


def money_text(amount, currency: str) -> str:
    v = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    s = f"{v:,.2f}".replace(",", " ").replace(".", ",")
    s = s[:-3] if s.endswith(",00") else s
    return f"{s} {'FC' if currency == 'CDF' else currency}"


def _amount(value) -> Decimal:
    return Decimal(str(value or 0))


def cash_session_closed(session: Mapping[str, Any], *, cashier: str, receipts: int, fees: Sequence[Mapping[str, Any]], by: UUID) -> Alert:
    """Owner 2026-11-30: the leaders read the split by fee type (minerval, frais de pratique, frais connexes…) in the alert."""
    lines, variance = [], []
    for currency, key in (("CDF", "cdf"), ("USD", "usd")):
        part = session.get(key) or {}
        if _amount(part.get("receipts")) or _amount(part.get("expenses")):
            lines.append(f"{money_text(part.get('receipts'), currency)} encaissés")
        gap = _amount(part.get("variance"))
        if gap:
            variance.append(f"{'manque' if gap < 0 else 'excédent'} de {money_text(abs(gap), currency)}")
    body = f"{cashier} a clôturé sa caisse : {', '.join(lines) or 'aucun encaissement'} · {receipts} reçu{'s' if receipts > 1 else ''}."
    if fees:
        body += " Dont " + ", ".join(f"{f['fee']} {money_text(f['amount'], f['currency'])}" for f in fees) + "."
    if variance:
        body += f" Écart au comptage : {', '.join(variance)}."
    return Alert(audience("FINANCE"), "Écart à la clôture de caisse" if variance else "Caisse clôturée", body, f"cash-close:{session['id']}", "/finance",
                 "WARNING" if variance else "INFO", email=bool(variance), caused_by=by)


def cash_day_closed(report: Mapping[str, Any], *, school_id: UUID, three_months_late: int, by: UUID) -> Alert:
    """report totals: [{currency, entries, outflows, net}]"""
    parts = [f"{money_text(t['entries'], t['currency'])} encaissés (net {money_text(t['net'], t['currency'])})"
             for t in (report.get("totals") or []) if _amount(t.get("entries"))]
    body = f"Journée de caisse du {report.get('day')} clôturée : {', '.join(parts) or 'aucun encaissement'}."
    if three_months_late:
        body += f" {three_months_late} élève{'s ont' if three_months_late > 1 else ' a'} au moins 3 mois de retard de paiement (voir Recouvrement)."
    return Alert(audience("FINANCE"), "Journée de caisse clôturée", body, f"cash-day:{school_id}:{report.get('day')}", "/finance", email=True, caused_by=by)


def payment_reversed(*, reversal_id, receipt: str | None, amount, currency: str, kind: str, reason: str, actor_name: str, by: UUID) -> Alert:
    label = "annulé" if kind == "ANNULATION" else "remboursé"
    return Alert(audience("FINANCE"), f"Reçu {label}", f"Reçu {receipt or '—'} ({money_text(amount, currency)}) {label} par {actor_name}. Motif : {reason}",
                 f"reversal:{reversal_id}", "/finance", "WARNING", email=True, caused_by=by)


_LEFT = {"ABANDON": "Abandon", "DEATH": "Décès d’un élève", "TRANSFER": "Transfert vers une autre école", "SUSPEND": "Suspension"}


def tells_departure(event: str) -> bool:
    return event in _LEFT


def student_left(pupil: Mapping[str, Any], *, student_id: UUID, event: str, reason: str | None, by: UUID) -> Alert:
    word = _LEFT[event]
    body = f"{word} : {pupil['name']}{f' ({pupil['class_label']})' if pupil['class_label'] else ''}.{f' Motif : {reason}' if reason and event != 'DEATH' else ''}"
    return Alert(audience("ACADEMIC", pupil["section"]), word, body, f"student-{event}:{student_id}:{reason or ''}"[:160], "/students",
                 "WARNING" if event in ("ABANDON", "DEATH") else "INFO", caused_by=by)


def waiver_requested(*, dossier_id, dossier_label: str, child_names: Sequence[str], by: UUID) -> Alert:
    return Alert(audience("DECISIONS"), "Dérogation demandée",
                 f"Dérogation aux conditions d’inscription demandée pour {', '.join(child_names)} ({dossier_label}). À accorder ou refuser dans Élèves → dossiers en attente.",
                 f"waiver-request:{dossier_id}", "/students", "WARNING", caused_by=by)


def device_authorization_asked(*, installation_id, user_id, label: str, member: str | None, day: str, by: UUID) -> Alert:
    """The member asks, from his own device, that the school authorize it (owner, 01/01/2027: « il n’y a pas une action qu’on
    peut effectuer pour demander »). At most once a day per device and member: a reminder, never a flood."""
    who = member or "Un membre de l’école"
    return Alert(holders_of("sync.device.register"), "Demande d’autorisation d’un appareil",
                 f"{who} demande que l’appareil « {label} » soit autorisé : il encaisse sans internet. "
                 "Ouvrez Synchronisation pour l’autoriser.", f"device-asked:{installation_id}:{user_id}:{day}", "/sync", "WARNING", caused_by=by)


def device_to_authorize(*, installation_id, user_id, label: str, member: str | None, by: UUID) -> Alert:
    """A phone or computer that collects cash without network and that the school has not authorized yet (owner, 2026-12-31).
    Told once per device and member, to whoever may authorize devices."""
    who = f" de {member}" if member else ""
    return Alert(holders_of("sync.device.register"), "Nouvel appareil à autoriser",
                 f"L’appareil « {label} »{who} encaisse sans internet et n’est pas encore autorisé. "
                 "Ouvrez Synchronisation pour l’autoriser.", f"device-to-authorize:{installation_id}:{user_id}", "/sync", "WARNING", caused_by=by)
