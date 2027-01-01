"""Money received by the school's cash desks, for the executive home and the letter to the responsibles.

Net cash actually received: receipts + advance funds, minus cancellations / refunds (in a session or by a supervisor),
counted by business date. Same definition as the day summary of the cash desks."""
from __future__ import annotations

from psycopg.rows import dict_row

PILOTAGE_SQL = """
WITH b AS (SELECT CAST(%(today)s AS date) d, date_trunc('week', CAST(%(today)s AS date))::date w,
                  date_trunc('month', CAST(%(today)s AS date))::date m, CAST(%(start)s AS date) y),
mv AS (
  SELECT s.business_date AS bday, p.currency, p.amount, 'R' AS kind FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id
   WHERE s.school_id=%(sid)s AND s.business_date >= (SELECT least(y, w) FROM b)
  UNION ALL
  SELECT s.business_date, f.currency, f.amount, 'R' FROM finance_advance_funds f JOIN finance_cash_sessions s ON s.id=f.cash_session_id
   WHERE s.school_id=%(sid)s AND s.business_date >= (SELECT least(y, w) FROM b)
  UNION ALL
  SELECT r.business_date, r.currency, -r.amount, 'C' FROM finance_payment_reversals r
   WHERE r.school_id=%(sid)s AND r.business_date >= (SELECT least(y, w) FROM b)
  UNION ALL
  SELECT c.business_date, f.currency, -c.amount, 'C' FROM finance_advance_fund_closures c JOIN finance_advance_funds f ON f.id=c.fund_id
   WHERE c.school_id=%(sid)s AND c.business_date >= (SELECT least(y, w) FROM b) AND c.closure_type IN ('ANNULATION','REMBOURSEMENT')
  UNION ALL
  -- Owner, 2026-11-15: the payments taken over from the previous system are real money received by the school, at their
  -- real date. Counted here (kind 'H', one ledger line per source payment) but never in a cash desk balance.
  SELECT l.historical_paid_on, l.currency, l.amount, 'H' FROM financial_history_import_ledger l
   JOIN finance_charges fc ON fc.id=l.charge_id AND fc.school_id=l.school_id JOIN enrollments e ON e.id=fc.enrollment_id
   WHERE l.school_id=%(sid)s AND e.academic_year_id=%(yid)s AND l.historical_paid_on >= (SELECT least(y, w) FROM b) AND NOT EXISTS (SELECT 1 FROM financial_history_cancellations hx WHERE hx.ledger_id=l.id))
SELECT mv.currency,
       COALESCE(sum(amount) FILTER (WHERE bday = b.d),0) AS today,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.w AND bday <= b.d),0) AS week,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.m AND bday <= b.d),0) AS month,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.y AND bday <= b.d),0) AS year,
       COALESCE(sum(amount) FILTER (WHERE bday = b.d AND kind='R'),0) AS today_receipts,
       COALESCE(-sum(amount) FILTER (WHERE bday = b.d AND kind='C'),0) AS today_cancellations,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.y AND bday <= b.d AND kind='H'),0) AS year_history
  FROM mv, b GROUP BY mv.currency"""

# « Comment l'argent perçu est réparti » (owner, 2026-11-22: « on encaisse 1 000 000 FC mais il y a 350 000 FC pour le
# frais de l'État ; quand il pointe sur le montant, qu'un petit bandeau montre comment les frais sont répartis »).
# EXACTLY the movements of PILOTAGE_SQL (so the parts always add up to the card), attributed to their fee type through
# the payment allocations: receipts (+), cancellations/refunds (−, in proportion to the reversed payment), advance funds
# and their restitutions, the part of a payment not allocated to a charge (product sales or advance), and the payments
# taken over from the previous system (by the fee of their charge).
PILOTAGE_BY_FEE_SQL = """
WITH b AS (SELECT CAST(%(today)s AS date) d, date_trunc('week', CAST(%(today)s AS date))::date w,
                  date_trunc('month', CAST(%(today)s AS date))::date m, CAST(%(start)s AS date) y),
p AS (SELECT p.id, p.currency, p.amount, s.business_date AS bday,
             EXISTS (SELECT 1 FROM finance_product_sales ps WHERE ps.payment_id=p.id) AS sale,
             COALESCE((SELECT sum(a.amount) FROM finance_payment_allocations a WHERE a.payment_id=p.id),0) AS allocated
        FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id
       WHERE s.school_id=%(sid)s AND s.business_date >= (SELECT least(y, w) FROM b)),
mv AS (
  SELECT p.bday, p.currency, COALESCE(ft.label, fc.label) AS fee, a.amount
    FROM p JOIN finance_payment_allocations a ON a.payment_id=p.id JOIN finance_charges fc ON fc.id=a.charge_id
    LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
  UNION ALL
  SELECT p.bday, p.currency, CASE WHEN p.sale THEN 'Ventes d’articles' ELSE 'Avance non encore affectée' END, p.amount-p.allocated
    FROM p WHERE p.amount<>p.allocated
  UNION ALL
  SELECT s.business_date, f.currency, 'Fonds anticipés', f.amount FROM finance_advance_funds f JOIN finance_cash_sessions s ON s.id=f.cash_session_id
   WHERE s.school_id=%(sid)s AND s.business_date >= (SELECT least(y, w) FROM b)
  UNION ALL
  SELECT r.business_date, r.currency, COALESCE(ft.label, fc.label), -a.amount*r.amount/NULLIF(op.amount,0)
    FROM finance_payment_reversals r JOIN finance_payments op ON op.id=r.payment_id
    JOIN finance_payment_allocations a ON a.payment_id=op.id JOIN finance_charges fc ON fc.id=a.charge_id LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
   WHERE r.school_id=%(sid)s AND r.business_date >= (SELECT least(y, w) FROM b)
  UNION ALL
  SELECT r.business_date, r.currency,
         CASE WHEN EXISTS (SELECT 1 FROM finance_product_sales ps WHERE ps.payment_id=op.id) THEN 'Ventes d’articles' ELSE 'Avance non encore affectée' END,
         -(op.amount-COALESCE((SELECT sum(a.amount) FROM finance_payment_allocations a WHERE a.payment_id=op.id),0))*r.amount/NULLIF(op.amount,0)
    FROM finance_payment_reversals r JOIN finance_payments op ON op.id=r.payment_id
   WHERE r.school_id=%(sid)s AND r.business_date >= (SELECT least(y, w) FROM b)
     AND op.amount<>COALESCE((SELECT sum(a.amount) FROM finance_payment_allocations a WHERE a.payment_id=op.id),0)
  UNION ALL
  SELECT c.business_date, f.currency, 'Fonds anticipés', -c.amount FROM finance_advance_fund_closures c JOIN finance_advance_funds f ON f.id=c.fund_id
   WHERE c.school_id=%(sid)s AND c.business_date >= (SELECT least(y, w) FROM b) AND c.closure_type IN ('ANNULATION','REMBOURSEMENT')
  UNION ALL
  SELECT l.historical_paid_on, l.currency, COALESCE(ft.label, fc.label), l.amount FROM financial_history_import_ledger l
    JOIN finance_charges fc ON fc.id=l.charge_id AND fc.school_id=l.school_id JOIN enrollments e ON e.id=fc.enrollment_id
    LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
   WHERE l.school_id=%(sid)s AND e.academic_year_id=%(yid)s AND l.historical_paid_on >= (SELECT least(y, w) FROM b) AND NOT EXISTS (SELECT 1 FROM financial_history_cancellations hx WHERE hx.ledger_id=l.id))
SELECT mv.currency, mv.fee,
       COALESCE(sum(amount) FILTER (WHERE bday = b.d),0) AS today,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.w AND bday <= b.d),0) AS week,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.m AND bday <= b.d),0) AS month,
       COALESCE(sum(amount) FILTER (WHERE bday >= b.y AND bday <= b.d),0) AS year
  FROM mv, b GROUP BY mv.currency, mv.fee"""


# The money of the cash desks DAY BY DAY (owner, 31/12/2026, « l'assistant doit trouver les données hors connexion »):
# the device keeps these rows and adds the days of any period itself. They are built from the VERY movements of
# PILOTAGE_SQL / PILOTAGE_BY_FEE_SQL (the text is taken from them, not rewritten), so a sum of days is, to the franc,
# the figure of the card and of the question engine for the same period.
_MOVEMENTS = PILOTAGE_SQL[PILOTAGE_SQL.index("mv AS ("):PILOTAGE_SQL.index("\nSELECT mv.currency,")]
_MOVEMENTS_BY_FEE = PILOTAGE_BY_FEE_SQL[PILOTAGE_BY_FEE_SQL.index("p AS ("):PILOTAGE_BY_FEE_SQL.index("\nSELECT mv.currency, mv.fee,")]
_DAYS = """WITH b AS (SELECT CAST(%(today)s AS date) d, CAST(%(start)s AS date) w, CAST(%(start)s AS date) m, CAST(%(start)s AS date) y),
"""
DAILY_RECEIVED_SQL = _DAYS + _MOVEMENTS + """
SELECT mv.bday AS day, mv.currency, sum(amount) AS amount FROM mv, b WHERE bday >= b.y AND bday <= b.d
 GROUP BY mv.bday, mv.currency ORDER BY mv.bday, mv.currency"""
DAILY_RECEIVED_BY_FEE_SQL = _DAYS + _MOVEMENTS_BY_FEE + """
SELECT mv.bday AS day, mv.currency, mv.fee, sum(amount) AS amount FROM mv, b WHERE bday >= b.y AND bday <= b.d
 GROUP BY mv.bday, mv.currency, mv.fee ORDER BY mv.bday, mv.currency, mv.fee"""
DAILY_EXPENSES_SQL = """SELECT s.business_date AS day, e.currency, COALESCE(sum(e.amount),0) AS amount
  FROM finance_cash_expenses e JOIN finance_cash_sessions s ON s.id=e.cash_session_id
 WHERE s.school_id=%(sid)s AND s.business_date >= %(start)s AND s.business_date <= %(today)s
 GROUP BY s.business_date, e.currency ORDER BY s.business_date, e.currency"""

class PostgresCashMovements:
    def __init__(self, conn, school_id):
        self.conn, self.school_id = conn.connection.driver_connection, school_id

    def _rows(self, sql, **params):
        with self.conn.cursor(row_factory=dict_row) as c:
            return c.execute(sql, {"sid": self.school_id, **params}).fetchall()

    def business_day(self):
        """« Today » is the business day of the cash desks themselves (sessions open on the database's CURRENT_DATE), so the
        promoteur's day and the cashier's day are always the same day."""
        return self._rows("SELECT CURRENT_DATE AS today")[0]["today"]

    def received(self, year_id, today, start):
        return {r["currency"]: r for r in self._rows(PILOTAGE_SQL, yid=year_id, today=today, start=start)}

    def expenses(self, today):
        return {r["cur"]: r["amt"] for r in self._rows("""SELECT e.currency AS cur, COALESCE(sum(e.amount),0) AS amt
            FROM finance_cash_expenses e JOIN finance_cash_sessions s ON s.id=e.cash_session_id
            WHERE s.school_id=%(sid)s AND s.business_date=%(today)s GROUP BY e.currency""", today=today)}

    def received_by_fee(self, year_id, today, start):
        return self._rows(PILOTAGE_BY_FEE_SQL, yid=year_id, today=today, start=start)

    def daily(self, year_id, today, start):
        """Received (and by fee) and expenses of each business day from `start` to `today`: same movements as above."""
        p = {"yid": year_id, "today": today, "start": start}
        return {"received": self._rows(DAILY_RECEIVED_SQL, **p), "received_by_fee": self._rows(DAILY_RECEIVED_BY_FEE_SQL, **p),
                "expenses": self._rows(DAILY_EXPENSES_SQL, today=today, start=start)}
