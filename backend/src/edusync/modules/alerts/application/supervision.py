"""Vigie EduSync — deterministic school supervision.

The engine measures facts, opens one durable incident per fingerprint, resolves it when the condition disappears,
and routes notifications by capability + RBAC scope. Role names are deliberately absent: a custom/delegated role
inherits the alerts as soon as it receives the corresponding capability.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID


from edusync.adapters.postgres_alert_supervision import PostgresAlertSupervisionDesk
from edusync.modules.alerts.application.school_alerts import capability_alert
from edusync.modules.school_modules.application.service import finance_active

log = logging.getLogger("edusync.supervision")
LOCK_KEY = 7_202_611_009
_started = False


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


MONEY_RULES = frozenset({"ENROLLMENTS_WITHOUT_CHARGES"})


def _is_money(finding: Finding) -> bool:
    return finding.domain in ("FINANCE", "CASH") or finding.rule in MONEY_RULES


def measure(conn, school_id: UUID) -> list[Finding]:
    findings: list[Finding] = []
    # A class is unusual when at least 3 pupils and 35% of its validated enrolments have >=2 overdue monthly charges.
    rows = PostgresAlertSupervisionDesk(conn).select_enrollments({"s": str(school_id)})
    for r in rows:
        findings.append(Finding("FINANCE_CLASS_INSOLVENCY", str(r["id"]), "FINANCE",
            "CRITICAL" if float(r["rate"]) >= 60 else "WARNING", f"Risque financier élevé — {r['label']}",
            f"{r['late']} élève(s) sur {r['total']} ont au moins deux mensualités impayées ({r['rate']} %).",
            "La proportion dépasse le seuil de surveillance de 35 % et concerne au moins trois élèves.",
            "Ouvrez le recouvrement de cette classe, vérifiez les causes et assignez une action de relance.",
            "finance.recovery.monthly.read", f"/finance?view=recovery&class={r['id']}",
            {"late": r["late"], "total": r["total"], "rate": str(r["rate"])}, "SECTION", r["section_code"]))

    rows = PostgresAlertSupervisionDesk(conn).select_finance_cash_sessions({"s": str(school_id)})
    for r in rows:
        hours = max(1, int((datetime.now(timezone.utc) - r["opened_at"]).total_seconds() // 3600))
        findings.append(Finding("CASH_SESSION_NOT_CLOSED", str(r["id"]), "CASH", "CRITICAL",
            "Caisse non clôturée", f"La caisse de {r['cashier']} est ouverte depuis {hours} heure(s).",
            "Une caisse d'une journée antérieure est toujours ouverte et compromet le contrôle quotidien.",
            "Demandez la clôture et vérifiez le journal avant toute réouverture.", "finance.cash.other.read",
            f"/finance?view=cash&session={r['id']}", {"hours_open": hours, "cashier": r["cashier"]}))

    row = PostgresAlertSupervisionDesk(conn).count_enrollments({"s": str(school_id)})
    if row["n"]:
        findings.append(Finding("ENROLLMENTS_WITHOUT_CHARGES", "school", "CONFIGURATION", "CRITICAL",
            "Obligations financières manquantes", f"{row['n']} inscription(s) validée(s) n'ont aucune obligation financière active.",
            "Ces élèves peuvent apparaître comme en ordre alors qu'aucun frais n'a été généré.",
            "Vérifiez les barèmes et régénérez les obligations avant les prochains encaissements.",
            "settings.tariffs.read", "/settings?view=tariffs", {"enrollments": row["n"]}))

    # Operational backlogs are aggregated: the Vigie opens one actionable incident instead of flooding managers.
    row = PostgresAlertSupervisionDesk(conn).count_enrollment_dossiers({"s": str(school_id)})
    if row["n"]:
        age = max(2, (datetime.now(timezone.utc) - row["oldest"]).days)
        findings.append(Finding("STALE_ENROLLMENT_DOSSIERS", "school", "SCHOOLING",
            "CRITICAL" if age >= 7 else "WARNING", "Dossiers d'inscription en attente",
            f"{row['n']} dossier(s) attendent depuis plus de 48 heures ; le plus ancien a {age} jour(s).",
            "Un dossier non finalisé peut cacher un paiement attendu, une pièce manquante ou une famille sans réponse.",
            "Ouvrez les dossiers, attribuez chaque blocage et clôturez ou relancez les familles concernées.",
            "students.read", "/enrollments?view=pending", {"pending": row["n"], "oldest_days": age}))

    row = PostgresAlertSupervisionDesk(conn).count_finance_receipt_print_jobs({"s": str(school_id)})
    if row["n"]:
        findings.append(Finding("RECEIPT_PRINT_BACKLOG", "school", "FINANCE", "WARNING",
            "Reçus à imprimer ou en échec", f"{row['n']} reçu(s) demandent une intervention, dont {row['failed']} en échec.",
            "La preuve papier d'un encaissement n'est pas confirmée tant que le travail d'impression reste en attente ou en échec.",
            "Relancez l'impression, vérifiez l'imprimante puis confirmez la remise des reçus.",
            "finance.receipts.read", "/finance?view=receipts", {"backlog": row["n"], "failed": row["failed"]}))

    row = PostgresAlertSupervisionDesk(conn).count_communication_deliveries({"s": str(school_id)})
    if row["n"] >= 3:
        findings.append(Finding("COMMUNICATION_DELIVERY_FAILURES", "school", "TECHNICAL", "CRITICAL",
            "Messages non remis", f"{row['n']} envoi(s) ont échoué pendant les dernières 24 heures.",
            "Plusieurs échecs rapprochés indiquent un problème de fournisseur, de crédit ou de coordonnées destinataires.",
            "Vérifiez le fournisseur, le solde et les erreurs, puis relancez uniquement les envois corrigés.",
            "communications.read", "/communications?view=deliveries", {"failed": row["n"], "attempts": row["attempts"]}))

    row = PostgresAlertSupervisionDesk(conn).count_sync_inbox({"s": str(school_id)})
    if row["n"] >= 3:
        findings.append(Finding("SYNC_CONFLICT_BACKLOG", "school", "TECHNICAL", "CRITICAL",
            "Conflits de synchronisation à traiter", f"{row['n']} opération(s) hors ligne ont été rejetées ou mises en conflit cette semaine.",
            "Ces opérations ne sont pas silencieusement perdues, mais leur résultat métier doit être arbitré.",
            "Ouvrez les conflits, comparez les versions et réconciliez prioritairement les opérations financières.",
            "sync.conflicts.read", "/settings?view=sync-conflicts", {"conflicts": row["n"]}))

    row = PostgresAlertSupervisionDesk(conn).count_finance_payment_reversals({"s": str(school_id)})
    if row["n"] >= 3:
        findings.append(Finding("PAYMENT_REVERSAL_SPIKE", "school", "FINANCE", "CRITICAL",
            "Volume inhabituel d'annulations", f"{row['n']} annulation(s) ou remboursement(s) ont été enregistrés en 24 heures.",
            "Une concentration d'annulations peut être légitime, mais elle exige une revue du journal et des motifs.",
            "Contrôlez les auteurs, les motifs et les pièces justificatives avant la clôture de caisse.",
            "audit.school.read", "/finance?view=audit", {"reversals": row["n"], "amount": str(row["amount"])}))
    return findings


def evaluate_school(conn, school_id: UUID, *, services=None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    findings = measure(conn, school_id)
    if not finance_active(conn, school_id):              # no money alert in a school without the finance module
        findings = [f for f in findings if not _is_money(f)]
    keys = {(f.rule, f.fingerprint) for f in findings}
    opened = notified = resolved = 0
    existing = {(r["rule_code"], r["fingerprint"]): dict(r) for r in PostgresAlertSupervisionDesk(conn).select_supervision_incidents({"s": str(school_id)})}
    for f in findings:
        old = existing.get((f.rule, f.fingerprint))
        if old:
            PostgresAlertSupervisionDesk(conn).update_supervision_incidents({"now": now, "sev": f.severity, "title": f.title, "summary": f.summary, "ex": f.explanation,
               "rec": f.recommendation, "metric": __import__('json').dumps(f.metric), "target": f.target, "id": old["id"]})
            # Unacknowledged incidents escalate after 48 h and remind every 12 h; owned work remains on a daily cadence.
            unowned = old["response_status"] == "NEW"
            overdue = unowned and (now-old["opened_at"]).total_seconds() >= 172800
            reminder_delay = 43200 if overdue else 86400
            should_notify = old["last_notified_at"] is None or (now-old["last_notified_at"]).total_seconds() >= reminder_delay
            if overdue and f.severity != "CRITICAL":
                PostgresAlertSupervisionDesk(conn).update_supervision_incidents_2({"id": old["id"]})
            incident_id = old["id"]
        else:
            incident_id = PostgresAlertSupervisionDesk(conn).insert_supervision_incidents({"s": str(school_id), "rule": f.rule, "fp": f.fingerprint, "domain": f.domain, "sev": f.severity,
               "title": f.title, "summary": f.summary, "ex": f.explanation, "rec": f.recommendation,
               "metric": __import__('json').dumps(f.metric), "target": f.target, "cap": f.capability,
               "st": f.scope_type, "sv": f.scope_value, "now": now})
            opened += 1; should_notify = True
        if should_notify:
            count = capability_alert(conn, services=services, school_id=school_id, required_capability=f.capability,
                title=f.title, body=f"{f.summary}\n{f.recommendation}", link_path=f.target, severity=f.severity,
                scope_type=f.scope_type, scope_value=f.scope_value, dedupe_key=f"vigie:{incident_id}:{now.date()}")
            PostgresAlertSupervisionDesk(conn).update_supervision_incidents_3({"now": now, "id": incident_id})
            notified += count
    for key, old in existing.items():
        if key not in keys:
            PostgresAlertSupervisionDesk(conn).update_supervision_incidents_4({"now": now, "id": old["id"]})
            resolved += 1
    return {"findings": len(findings), "opened": opened, "notified": notified, "resolved": resolved}


def evaluate_all(services) -> dict:
    # Session-level advisory lock stays held for the complete cross-school pass; multiple API replicas cannot race.
    with services.platform_db.engine.connect() as pc:
        if not PostgresAlertSupervisionDesk(pc).select_evaluate_all({"k": LOCK_KEY}):
            return {"skipped": True, "schools": 0}
        try:
            schools = [r[0] for r in PostgresAlertSupervisionDesk(pc).select_schools()]
            out = {"skipped": False, "schools": 0, "opened": 0, "notified": 0, "resolved": 0}
            for sid in schools:
                try:
                    with services.tenant_db.tenant_transaction(school_id=sid) as conn:
                        r = evaluate_school(conn, sid, services=services)
                    out["schools"] += 1
                    for k in ("opened", "notified", "resolved"): out[k] += r[k]
                except Exception:
                    log.exception("Vigie evaluation failed school=%s", sid)
                # V2 lot 3c: grade-entry reminders 3 days before a period ends — only for schools with the pedagogy module
                try:
                    if PostgresAlertSupervisionDesk(pc).select_saas_entitlements({"s": str(sid)}):
                        from edusync.modules.pedagogy.application.followup import automatic_reminders
                        with services.tenant_db.tenant_transaction(school_id=sid) as conn:
                            out["pedagogy_reminders"] = out.get("pedagogy_reminders", 0) + automatic_reminders(conn, sid)
                        # V2 lot 4g: the assistant warns by itself (class ready, catch-up marks, lists not proclaimed)
                        from edusync.modules.pedagogy.application.assistant import run as assistant_pass
                        with services.tenant_db.tenant_transaction(school_id=sid) as conn:
                            out["pedagogy_assistant"] = out.get("pedagogy_assistant", 0) + assistant_pass(conn, sid)
                except Exception:
                    log.exception("Pedagogy reminders failed school=%s", sid)
            return out
        finally:
            PostgresAlertSupervisionDesk(pc).select_evaluate_all_2({"k": LOCK_KEY})


def start_supervision_loop(services) -> None:
    global _started
    if _started or not services.settings.supervision_enabled: return
    _started = True
    def loop():
        time.sleep(30)
        while True:
            try: evaluate_all(services)
            except Exception: log.exception("Vigie evaluation failed")
            time.sleep(max(300, services.settings.supervision_interval_seconds))
    threading.Thread(target=loop, name="edusync-vigie", daemon=True).start()
