"""The automatic invoices and their reminders on PostgreSQL (platform role only)."""
from __future__ import annotations

import logging
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text

from edusync.adapters.postgres_messaging import messages
from edusync.adapters.postgres_platform_health_alerts import PostgresOnCallDirectory
from edusync.adapters.postgres_school_alerts import school_alerts
from edusync.adapters.postgres_subscriptions_admin import PostgresSubscriptionsAdminDesk, invoice_rows
from edusync.modules.alerts.domain.alerts import Alert, Target
from edusync.modules.communications.domain.outbound import Message, Recipient
from edusync.modules.subscriptions.application.renewal import RenewalHandler
from edusync.modules.subscriptions.domain.reminders import Claim
from edusync.modules.subscriptions.domain.renewal import Period, Renewal, Step
from edusync.modules.subscriptions.domain.subscription import BillingCycle, SubscriptionStatus
from edusync.modules.subscriptions.ports.renewal import Running, Unpaid
from edusync.shared.infrastructure.realtime import note_inbox_changed

log = logging.getLogger("edusync.subscriptions")
LOCK_KEY = 8_311_202_702
SCHOOL_DESK, PLATFORM_DESK = "/subscription", "/?billing=factures"


class PostgresRenewalBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)

    def take_turn(self):
        return bool(self._run("SELECT pg_try_advisory_xact_lock(:key)", key=LOCK_KEY).scalar())

    def running(self):
        rows = self._run("""SELECT s.id,s.school_id,s.status,s.billing_cycle,s.current_period_start,s.current_period_end,s.auto_renew,v.amount
            FROM saas_subscriptions s JOIN saas_plan_versions v ON v.id=s.plan_version_id JOIN schools sc ON sc.id=s.school_id AND sc.status='ACTIVE'
            WHERE s.status NOT IN ('CANCELLED','EXPIRED','SUSPENDED') ORDER BY s.id FOR UPDATE OF s""").mappings().all()
        return [Running(r["id"], r["school_id"], Renewal(SubscriptionStatus(r["status"]), BillingCycle(r["billing_cycle"]),
                                                        Period(r["current_period_start"], r["current_period_end"]), r["auto_renew"], r["amount"]),
                        billed_periods(self.connection, r["id"])) for r in rows]

    def issue(self, subscription_id, period, due_on):
        desk = PostgresSubscriptionsAdminDesk(self.connection)
        subscription = desk.select_saas_subscriptions_4({"id": subscription_id})
        invoice, line = invoice_rows(uuid4(), subscription, number=desk.select_action(), start=period.start, end=period.end, subtotal=subscription["amount"],
                                     discount=0, fee=0, total=subscription["amount"], automatic=True)
        desk.insert_saas_invoices({**invoice, "days": 0})
        self._run("UPDATE saas_invoices SET due_at=(CAST(:due AS timestamp) AT TIME ZONE 'Africa/Lubumbashi') WHERE id=:id", due=datetime(due_on.year, due_on.month, due_on.day, 12), id=invoice["id"])
        desk.insert_saas_invoice_lines(line)

    def unpaid(self):
        rows = self._run("""SELECT i.id,i.school_id,i.invoice_number,i.total-i.paid_total AS left,i.currency,i.period_start,i.period_end,
                (i.due_at AT TIME ZONE 'Africa/Lubumbashi')::date AS due_on,sc.name,coalesce(nullif(sc.contact_phone,''),sc.phone) AS phone,
                coalesce((SELECT array_agg(r.step::text) FROM saas_invoice_reminders r WHERE r.invoice_id=i.id),'{}') AS told
            FROM saas_invoices i JOIN saas_subscriptions s ON s.id=i.subscription_id AND s.status NOT IN ('CANCELLED','EXPIRED')
            JOIN schools sc ON sc.id=i.school_id AND sc.status='ACTIVE'
            WHERE i.status IN ('ISSUED','PARTIALLY_PAID','OVERDUE') AND i.total>i.paid_total ORDER BY i.due_at,i.id FOR UPDATE OF i""").mappings().all()
        return [Unpaid(r["id"], r["school_id"], r["phone"], Claim(r["invoice_number"], r["name"], r["left"], r["currency"], Period(r["period_start"], r["period_end"]), r["due_on"]),
                       frozenset(Step(x) for x in r["told"])) for r in rows]

    def note(self, invoice_id, step, people):
        self._run("INSERT INTO saas_invoice_reminders(invoice_id,step,people) VALUES(:i,:s,:n) ON CONFLICT DO NOTHING", i=invoice_id, s=step.value, n=people)


def billed_periods(connection, subscription_id) -> list[Period]:
    return [Period(*r) for r in connection.execute(text("""SELECT period_start,period_end FROM saas_invoices
        WHERE subscription_id=:s AND status NOT IN ('VOID','REFUNDED')"""), {"s": subscription_id}).all()]


class PostgresBell:
    """The school: its EduSync inbox, the phones and the e-mail of those who read the subscription. The platform: its managers."""
    def __init__(self, connection, services):
        self.connection, self.services = connection, services

    def school(self, unpaid, step, title, body):
        alert = Alert(Target(("subscription.account.read",), "ABONNEMENT"), title, body, f"saas:{unpaid.id}:{step.value}", SCHOOL_DESK, "WARNING" if step.late else "INFO", email=True)
        # Written in the space of the school: the platform role may not write the messages of a school, and that stays so.
        with self.services.tenant_db.tenant_transaction(school_id=unpaid.school_id) as conn:
            return school_alerts(conn, self.services).tell(unpaid.school_id, alert)

    def managers(self, unpaid, step, title, body):
        try:
            with self.connection.begin_nested():
                people = PostgresOnCallDirectory(self.connection).managers()
                for p in people:
                    self.connection.execute(text("INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path) VALUES(NULL,:u,'SYSTEM_WARNING','WARNING',:t,:b,:l)"),
                                            {"u": p.user_id, "t": title, "b": body, "l": PLATFORM_DESK})
                    note_inbox_changed(p.user_id, None)
                if people:
                    messages(self.connection).request(None, Message("PLATFORM", ["PUSH"], body[:240], [Recipient("USER", p.ref, p.name, email=p.email, user_id=p.user_id) for p in people],
                                                                    f"saas:{unpaid.id}:{step.value}", subject=title[:120], template_code="INVOICE_LATE", link_path=PLATFORM_DESK))
        except Exception:  # what the school received stays recorded
            log.exception("managers not told of invoice %s", unpaid.claim.number)


def run_renewals(services, *, now: datetime | None = None) -> dict:
    """Two transactions: a message is written in the space of the school, which would wait for ever on the rows locked by the invoice."""
    now, done = now or datetime.now(ZoneInfo("Africa/Lubumbashi")), {}
    for name, step in (("invoices", lambda h: h.issue(now.date())), ("reminders", lambda h: h.remind(now))):
        with services.platform_db.platform_transaction() as conn:
            done[name] = step(RenewalHandler(PostgresRenewalBook(conn), PostgresBell(conn, services)))
    return done
