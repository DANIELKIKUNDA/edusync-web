"""Cash sessions in PostgreSQL: what the screens read, and what opening and closing write."""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import text

from edusync.adapters.postgres_cash_integrity import PostgresCashIntegrityRepository
from edusync.modules.finance_cash.domain.session import Closing, Movements

_MOVEMENTS = {"receipts": "finance_payments", "expenses": "finance_cash_expenses", "reversals": "finance_payment_reversals", "advance_funds": "finance_advance_funds"}
_SUMS = " UNION ALL ".join(f"""SELECT '{kind}' kind,cash_session_id,currency,sum(amount) amount FROM {table}
      WHERE cash_session_id=ANY(CAST(:ids AS uuid[])) GROUP BY cash_session_id,currency""" for kind, table in _MOVEMENTS.items())
_PAGE = """ FROM finance_cash_sessions WHERE school_id=:sid AND business_date BETWEEN :start AND :end
     AND (CAST(:status AS text) IS NULL OR status=CAST(:status AS text)) AND (CAST(:mid AS uuid) IS NULL OR membership_id=CAST(:mid AS uuid))"""


class _Tenant:
    def __init__(self, conn, school_id: UUID):
        self.conn, self.school_id, self.integrity = conn, school_id, PostgresCashIntegrityRepository(conn)

    def _run(self, sql, **params):
        return self.conn.execute(text(sql), {"sid": str(self.school_id), **params})

    def _rows(self, sql, **params):
        return [dict(r) for r in self._run(sql, **params).mappings().all()]


class PostgresSessionReader(_Tenant):
    def current(self, membership_id):
        rows = self._rows("SELECT * FROM finance_cash_sessions WHERE school_id=:sid AND membership_id=:mid AND status='OPEN' ORDER BY opened_at DESC LIMIT 1",
                          mid=str(membership_id))
        return rows[0] if rows else None

    def of_day(self, day, membership_id=None):
        return self._rows("""SELECT * FROM finance_cash_sessions WHERE school_id=:sid AND business_date=COALESCE(CAST(:day AS date),CURRENT_DATE)
              AND (CAST(:mid AS uuid) IS NULL OR membership_id=CAST(:mid AS uuid)) ORDER BY opened_at""", day=day, mid=str(membership_id) if membership_id else None)

    def find(self, session_id):
        rows = self._rows("SELECT * FROM finance_cash_sessions WHERE id=:id AND school_id=:sid", id=str(session_id))
        return rows[0] if rows else None

    def page(self, wanted, limit, offset):
        params = {"start": wanted.start, "end": wanted.end, "status": wanted.status, "mid": str(wanted.membership_id) if wanted.membership_id else None}
        total = self._run("SELECT count(*)" + _PAGE, **params).scalar_one()
        return total, self._rows("SELECT *" + _PAGE + " ORDER BY business_date DESC,opened_at DESC LIMIT :l OFFSET :o", **params, l=limit, o=offset)

    def movements(self, session_ids):
        found: dict = {}
        for r in self._rows(_SUMS, ids=[str(s) for s in session_ids]):
            found.setdefault(r["cash_session_id"], {k: {} for k in _MOVEMENTS})[r["kind"]][r["currency"]] = Decimal(str(r["amount"]))
        return {session: Movements(**sums) for session, sums in found.items()}

    def operations(self, session_id):
        return self.integrity.session_operations(self.school_id, session_id)

    def by_fee(self, session_id):
        """Owner, 2026-11-29: exactly the entries of the session card, by type of fee: each receipt through its allocations
        (minerval, frais de pratique…), the part not put on a fee (article sold or advance), and the advance funds."""
        rows = self._rows("""WITH p AS (SELECT p.id,p.currency,p.amount,EXISTS(SELECT 1 FROM finance_product_sales ps WHERE ps.payment_id=p.id) sale,
                COALESCE((SELECT sum(a.amount) FROM finance_payment_allocations a WHERE a.payment_id=p.id),0) allocated FROM finance_payments p WHERE p.cash_session_id=:id),
              mv AS (SELECT p.currency,COALESCE(ft.label,fc.label) fee,a.amount FROM p JOIN finance_payment_allocations a ON a.payment_id=p.id
                       JOIN finance_charges fc ON fc.id=a.charge_id LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
                     UNION ALL SELECT p.currency,CASE WHEN p.sale THEN 'Ventes d’articles' ELSE 'Avance non encore affectée' END,p.amount-p.allocated FROM p WHERE p.amount<>p.allocated
                     UNION ALL SELECT f.currency,'Fonds anticipés',f.amount FROM finance_advance_funds f WHERE f.cash_session_id=:id)
              SELECT currency,fee,sum(amount) amount FROM mv GROUP BY currency,fee HAVING sum(amount)<>0 ORDER BY currency,sum(amount) DESC,fee""", id=str(session_id))
        return [{**r, "amount": str(r["amount"])} for r in rows]

    def openers(self, session_ids):
        return {r["cash_session_id"]: r["actor_user_id"] for r in self._rows("""SELECT DISTINCT ON (cash_session_id) cash_session_id,actor_user_id FROM finance_cash_events
              WHERE cash_session_id=ANY(CAST(:ids AS uuid[])) AND event_type='OPEN' ORDER BY cash_session_id,created_at""", ids=[str(s) for s in session_ids])}

    def reversals_by_direction(self, day):
        return {currency: Decimal(amount) for currency, amount in self.integrity.supervisor_reversals(self.school_id, day).items()}


class PostgresSessionLedger(_Tenant):
    def __init__(self, conn, actor):
        super().__init__(conn, actor.school_id)
        self.mid, self.uid = str(actor.membership_id), str(actor.user_id)

    def today(self):
        return self.integrity.today()

    def open_for_update(self):
        rows = self._rows("SELECT * FROM finance_cash_sessions WHERE school_id=:sid AND membership_id=:mid AND status='OPEN' FOR UPDATE", mid=self.mid)
        return rows[0] if rows else None

    def last_closing_today(self):
        rows = self._rows("""SELECT closed_at,to_char(closed_at AT TIME ZONE 'Africa/Lubumbashi','HH24" h "MI') AS hour FROM finance_cash_sessions
              WHERE school_id=:sid AND membership_id=:mid AND status='CLOSED' AND business_date=CURRENT_DATE ORDER BY closed_at DESC LIMIT 1""", mid=self.mid)
        return Closing(**rows[0]) if rows else None

    def require_school_day_open(self, day):
        self.integrity.require_day_open(self.school_id, day)

    def open(self, opening):
        rows = self._rows("""INSERT INTO finance_cash_sessions(school_id,membership_id,business_date,opening_cdf,opening_usd) VALUES(:sid,:mid,CURRENT_DATE,:cdf,:usd)
              ON CONFLICT (school_id,membership_id) WHERE status='OPEN' DO NOTHING RETURNING *""", mid=self.mid, cdf=opening["CDF"], usd=opening["USD"])
        if not rows:
            return None
        self._event(rows[0]["id"], "OPEN", "opening", opening)
        return rows[0]

    def close(self, session_id, counted, note):
        rows = self._rows("UPDATE finance_cash_sessions SET status='CLOSED',closed_at=now(),counted_cdf=:cdf,counted_usd=:usd,close_note=:n WHERE id=:id AND school_id=:sid RETURNING *",
                          id=str(session_id), cdf=counted["CDF"], usd=counted["USD"], n=note)
        self._event(session_id, "CLOSE", "counted", counted)
        return rows[0]

    def _event(self, session_id, kind, what, money):
        self._run(f"""INSERT INTO finance_cash_events(school_id,cash_session_id,actor_user_id,event_type,payload)
              VALUES(:sid,:cs,:uid,:kind,jsonb_build_object('{what}_cdf',:cdf,'{what}_usd',:usd))""", cs=str(session_id), uid=self.uid, kind=kind, cdf=money["CDF"], usd=money["USD"])


class PlatformUserNames:
    """The tenant role only reads the caller's own row of users: the other names come from the platform role."""

    def __init__(self, platform_db):
        self.platform_db = platform_db

    def find(self, user_ids):
        with self.platform_db.platform_transaction() as conn:
            return {str(r[0]): r[1] for r in conn.execute(text("SELECT id,full_name FROM users WHERE id=ANY(CAST(:ids AS uuid[]))"), {"ids": [str(u) for u in user_ids]}).all()}


class SupervisionClosingNotice:
    """Automatic alert to the finance supervision (owner request 2026-11-08)."""

    def __init__(self, conn, services, actor):
        self.conn, self.services, self.actor = conn, services, actor

    def send(self, statement):
        from edusync.modules.alerts.application.school_alerts import cash_session_closed
        name = self.conn.execute(text("SELECT coalesce(nullif(trim(full_name),''),email) FROM users WHERE id=:u"), {"u": str(self.actor.user_id)}).scalar() or "Un caissier"
        cash_session_closed(self.conn, services=self.services, school_id=self.actor.school_id, session=statement, cashier_name=name, actor_user_id=self.actor.user_id)
