from __future__ import annotations
from contextlib import contextmanager
from uuid import UUID
from psycopg.rows import dict_row

# The pupils of the year inside the actor's scope, settled ONCE (load test of 20/12/2026): joined charge by charge, the
# class and the section were looked up again for each of the 10 000 charges of a school.
_SCOPE_SQL="""scope AS MATERIALIZED (
          SELECT e.id FROM enrollments e
          JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id
          JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=e.school_id
          WHERE e.school_id=%s AND e.academic_year_id=%s AND {scope_sql})"""

class PostgresFinanceRecoveryRepository:
    def __init__(self,conn): self.sa=conn; self.conn=conn.connection.driver_connection
    @contextmanager
    def whole_school_read(self):
        """A read that goes through ALL the charges or payments of a school. Row security hides from PostgreSQL how many rows
        a school has: it expects one and loops thousands of times. Told not to loop, it reads each table once.
        ONLY for a query that can do without any loop: one that cannot (a cross join, see PILOTAGE_BY_FEE_SQL) gets a cost of
        ten billion, PostgreSQL then compiles it (JIT) and it took 17 s instead of 50 ms (load test, 20/12/2026). No JIT here
        either, for the same reason. The settings end with the block: the other reads keep their own plan."""
        self.conn.execute('SET LOCAL enable_nestloop=off; SET LOCAL jit=off')
        yield
        self.conn.execute('SET LOCAL enable_nestloop TO DEFAULT; SET LOCAL jit TO DEFAULT')
    def year(self,school_id:UUID,year_id:UUID|None):
        with self.conn.cursor(row_factory=dict_row) as c:
            if year_id:c.execute("SELECT id,label,start_date,end_date,status,enrollment_start FROM academic_years WHERE school_id=%s AND id=%s",(school_id,year_id))
            else:c.execute("SELECT id,label,start_date,end_date,status,enrollment_start FROM academic_years WHERE school_id=%s ORDER BY (status='ACTIVE') DESC,start_date DESC LIMIT 1",(school_id,))
            r=c.fetchone();return dict(r) if r else None
    def school_identity(self,school_id):
        # Every recovery document prints the full letterhead (owner, 2026-12-08), not the bare name.
        return self.register_identity(school_id)
    def register_identity(self,school_id):
        """Printed class register only (owner, 2026-12-06): logo, address, phone, motto and signatory, like the other school documents."""
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute("SELECT s.id,s.name,s.code,s.email,s.phone,s.address,s.city,s.province,b.logo_object_key FROM schools s LEFT JOIN school_branding b ON b.school_id=s.id WHERE s.id=%s",(school_id,));r=c.fetchone()
        if not r:return {'name':'École'}
        from edusync.adapters.postgres_school_identity import apply_document_preferences
        return apply_document_preferences(self.sa,dict(r))
    def monthly(self,school_id,year_id,currency='CDF',*,scopes=()):
        # Dashboard/recovery reads must never widen an actor scope. A SCHOOL grant sees all;
        # SECTION/CYCLE and CLASS grants are intersected at SQL level.
        school_scope=any(t=='SCHOOL' for t,_ in scopes)
        sections=[str(v).upper() for t,v in scopes if t in ('SECTION','CYCLE') and v]
        classes=[str(v).upper() for t,v in scopes if t=='CLASS' and v]
        scope_sql='TRUE' if school_scope else 'FALSE'; scope_args=[]
        if not school_scope:
            parts=[]
            if sections: parts.append('upper(ss.code)=ANY(%s)'); scope_args.append(sections)
            if classes: parts.append('upper(sc.code)=ANY(%s)'); scope_args.append(classes)
            scope_sql='('+' OR '.join(parts)+')' if parts else 'FALSE'
        sql=f"""WITH {_SCOPE_SQL.format(scope_sql=scope_sql)}, settlements AS MATERIALIZED (
          SELECT ns.charge_id,sum(ns.amount) amount FROM finance_noncash_settlements ns WHERE ns.school_id=%s
             AND NOT EXISTS (SELECT 1 FROM finance_noncash_cancellations nc WHERE nc.settlement_id=ns.id) GROUP BY ns.charge_id
        ), base AS (
          SELECT CASE WHEN fc.periodicity='MONTHLY' THEN COALESCE(fc.period_order,((EXTRACT(MONTH FROM fc.due_date)::int+3)%%12)+1,0) ELSE 100 END ord,
                 CASE WHEN fc.periodicity='MONTHLY' THEN COALESCE(fc.period_label,to_char(fc.due_date,'TMMonth'),'Autres') ELSE fc.label END month_label,
                 fc.enrollment_id,fc.effective_net_amount net_amount,fc.paid_amount,
                 fc.outside_cash_amount outside_cash,
                 -- N3-G (Desktop monthly_recovery_overview): non-cash settlements (payroll deductions) shown apart from cash
                 COALESCE(st.amount,0) noncash
          FROM finance_charge_effective fc JOIN scope ON scope.id=fc.enrollment_id
          LEFT JOIN settlements st ON st.charge_id=fc.id
          WHERE fc.school_id=%s AND fc.status='ACTIVE' AND fc.currency=%s AND fc.effective_net_amount>0
        ), per_student AS (
          SELECT ord,month_label,enrollment_id,bool_and(paid_amount+outside_cash>=net_amount) settled,
                 sum(net_amount) expected,sum(paid_amount-noncash) cash_collected,sum(noncash) noncash,sum(outside_cash) outside_cash
          FROM base GROUP BY ord,month_label,enrollment_id
        ), agg AS (
          SELECT ord,month_label,count(*) debtors,
                 count(*) FILTER (WHERE settled) in_order,
                 count(*) FILTER (WHERE NOT settled) not_in_order,
                 sum(expected) expected,sum(cash_collected) cash_collected,sum(noncash) noncash,sum(outside_cash) outside_cash
          FROM per_student GROUP BY ord,month_label
        ) SELECT ord,month_label,debtors,in_order,not_in_order,expected,cash_collected,noncash,outside_cash,
                 cash_collected+noncash+outside_cash regularized_total,
                 greatest(expected-cash_collected-noncash-outside_cash,0) remaining,
                 CASE WHEN expected>0 THEN round((cash_collected+noncash+outside_cash)*100/expected,1) ELSE 0 END recovery_rate,
                 CASE WHEN expected>0 THEN round(cash_collected*100/expected,1) ELSE 0 END cash_recovery_rate
          FROM agg ORDER BY ord,month_label"""
        with self.whole_school_read(),self.conn.cursor(row_factory=dict_row) as c:
            return [dict(r) for r in c.execute(sql,(school_id,year_id,*scope_args,school_id,school_id,currency)).fetchall()]

    def remaining_by_fee(self,school_id,year_id,currency='CDF',*,scopes=()):
        """« Reste à recouvrer » split by fee type (owner, 2026-11-29: « bien répartir par type de frais », minerval / frais
        de pratique / frais connexes). EXACTLY the charges of monthly() (same scope, same effective amounts), so the lines
        add up to the card; 'overdue' = the part already due today (the rest is not yet due)."""
        school_scope=any(t=='SCHOOL' for t,_ in scopes)
        sections=[str(v).upper() for t,v in scopes if t in ('SECTION','CYCLE') and v]
        classes=[str(v).upper() for t,v in scopes if t=='CLASS' and v]
        scope_sql='TRUE' if school_scope else 'FALSE'; scope_args=[]
        if not school_scope:
            parts=[]
            if sections: parts.append('upper(ss.code)=ANY(%s)'); scope_args.append(sections)
            if classes: parts.append('upper(sc.code)=ANY(%s)'); scope_args.append(classes)
            scope_sql='('+' OR '.join(parts)+')' if parts else 'FALSE'
        sql=f"""WITH {_SCOPE_SQL.format(scope_sql=scope_sql)}
          SELECT ft.id fee_type_id,COALESCE(ft.label,fc.label) fee,sum(fc.effective_net_amount) expected,
                 sum(fc.paid_amount+fc.outside_cash_amount) regularized,
                 sum(greatest(fc.effective_net_amount-fc.paid_amount-fc.outside_cash_amount,0)) remaining,
                 sum(greatest(fc.effective_net_amount-fc.paid_amount-fc.outside_cash_amount,0)) FILTER (WHERE
                   (fc.periodicity='MONTHLY' AND fc.due_date IS NOT NULL
                    AND date_trunc('month',fc.due_date)<date_trunc('month',CURRENT_DATE))
                   OR (fc.periodicity<>'MONTHLY' AND (fc.due_date IS NULL OR fc.due_date<=CURRENT_DATE))) overdue,
                 count(DISTINCT fc.enrollment_id) FILTER (WHERE fc.effective_net_amount>fc.paid_amount+fc.outside_cash_amount) debtors
          FROM finance_charge_effective fc JOIN scope ON scope.id=fc.enrollment_id
          LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
          WHERE fc.school_id=%s AND fc.status='ACTIVE' AND fc.currency=%s AND fc.effective_net_amount>0
          GROUP BY ft.id,COALESCE(ft.label,fc.label) ORDER BY remaining DESC,fee"""
        with self.whole_school_read(),self.conn.cursor(row_factory=dict_row) as c:
            c.execute(sql,(school_id,year_id,*scope_args,school_id,currency))
            return [{k:(str(v) if k not in ('fee','debtors') else v) for k,v in dict(r).items()} for r in c.fetchall() if (r['remaining'] or 0)>0]

    def classes(self,school_id,year_id):
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute("""SELECT DISTINCT sc.id,sc.label,sec.id section_id,sec.label section_label
              FROM school_classes sc JOIN school_sections sec ON sec.id=sc.section_id AND sec.school_id=sc.school_id
              JOIN enrollments e ON e.class_id=sc.id AND e.school_id=sc.school_id
             WHERE sc.school_id=%s AND e.academic_year_id=%s AND e.status<>'CANCELLED'
             ORDER BY sec.label,sc.label""",(school_id,year_id));return [dict(r) for r in c.fetchall()]

    def fees(self,school_id,year_id,section_id=None):
        """Fees that really generated obligations in the requested scope, with only their available periods."""
        extra=" AND sc.section_id=%s" if section_id else "";params=[school_id,year_id]+([section_id] if section_id else [])
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute(f"""SELECT ft.id,ft.label,fc.periodicity,fc.period_order,fc.period_label
              FROM finance_charge_effective fc JOIN enrollments e ON e.id=fc.enrollment_id AND e.school_id=fc.school_id
              JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id
              JOIN fee_types ft ON ft.id=fc.fee_type_id AND ft.school_id=fc.school_id
             WHERE fc.school_id=%s AND e.academic_year_id=%s AND fc.status='ACTIVE' AND fc.effective_net_amount>0 {extra}
             GROUP BY ft.id,ft.label,fc.periodicity,fc.period_order,fc.period_label
             ORDER BY ft.label,fc.period_order NULLS LAST,fc.period_label""",tuple(params));rows=c.fetchall()
        out={}
        for row in rows:
            item=out.setdefault(str(row['id']),{'id':row['id'],'label':row['label'],'periodicity':row['periodicity'],'periods':[]})
            if row['period_order'] is not None and not any(p['order']==row['period_order'] for p in item['periods']):
                item['periods'].append({'order':row['period_order'],'label':row['period_label'] or f"Période {row['period_order']}"})
        return list(out.values())

    def class_register(self,school_id,year_id,class_id,currency='CDF'):
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute("""SELECT sc.label class_label,sec.label section_label FROM school_classes sc LEFT JOIN school_sections sec ON sec.id=sc.section_id AND sec.school_id=sc.school_id WHERE sc.school_id=%s AND sc.id=%s""",(school_id,class_id)); cr=c.fetchone()
            if not cr:return None
            # Paid = cash + outside cash (payments taken over from the previous system, regularizations) — owner, 2026-11-16:
            # « Qui est en ordre ? » showed APN pupils who had paid September and October as « Non payé ».
            # One charge = one financial obligation. We never manufacture an 'inscription' value from an enrollment payment aimed at June.
            c.execute("""SELECT e.id enrollment_id,e.enrolled_on,s.id student_id,s.matricule,concat_ws(' ',s.last_name,s.middle_name,s.first_name) student_name,
              fc.id charge_id,fc.label,fc.effective_net_amount net_amount,(fc.paid_amount+fc.outside_cash_amount) paid_amount,fc.due_date,fc.periodicity,fc.period_label,fc.period_order,fc.sequence_group,fc.sequence_order,
              coalesce(ft.code,CASE WHEN fc.periodicity='MONTHLY' THEN 'MINERVAL' ELSE 'OTHER' END) fee_code,
              coalesce(ft.label,fc.label) fee_label,coalesce(ft.regulatory,false) regulatory,
              coalesce((SELECT sum(at.amount) FROM finance_advance_targets at WHERE at.school_id=fc.school_id AND at.charge_id=fc.id),0) advance_amount
             FROM enrollments e JOIN students s ON s.id=e.student_id
             JOIN finance_charge_effective fc ON fc.enrollment_id=e.id AND fc.school_id=e.school_id AND fc.currency=%s
             LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
             WHERE e.school_id=%s AND e.academic_year_id=%s AND e.class_id=%s AND e.status<>'CANCELLED' AND fc.status='ACTIVE'
             ORDER BY s.last_name,s.middle_name,s.first_name,coalesce(fc.period_order,999),coalesce(fc.sequence_order,999),fc.label""",(currency,school_id,year_id,class_id)); charges=[dict(r) for r in c.fetchall()]
            c.execute("""SELECT e.student_id,coalesce(ev.cause,ev.event_type) AS event_type,ev.effective_date FROM enrollments e JOIN student_status_events ev ON ev.student_id=e.student_id AND ev.school_id=e.school_id WHERE e.school_id=%s AND e.academic_year_id=%s AND e.class_id=%s AND ev.event_type IN('ABANDON','TRANSFER') AND ev.effective_date BETWEEN (SELECT start_date FROM academic_years WHERE id=%s) AND (SELECT end_date FROM academic_years WHERE id=%s) ORDER BY ev.effective_date""",(school_id,year_id,class_id,year_id,year_id)); events={str(r['student_id']):dict(r) for r in c.fetchall()}
        students={}; columns={}
        for r in charges:
            sid=str(r['student_id']);students.setdefault(sid,{'student_id':sid,'matricule':r['matricule'],'student_name':r['student_name'],'enrolled_on':r['enrolled_on'],'cells':{}})
            code=r['fee_code']; periodic=r['periodicity'] in ('MONTHLY','PERIODIC','INSTALLMENT')
            if code=='MINERVAL' or r['periodicity']=='MONTHLY': group='MONTHLY'; key=f"MONTH:{r['period_order'] or r['sequence_order'] or 0}:{r['period_label'] or r['label']}"; label=r['period_label'] or r['label']; parent='Frais mensuels'
            elif code in ('INSCRIPTION','REINSCRIPTION'): group='REGISTRATION';key='REGISTRATION';label='Inscription';parent=''
            else: group='FEE';key=f"FEE:{code}:{r['sequence_order'] or r['period_order'] or 0}:{r['period_label'] or r['label']}";label=r['period_label'] or (f"{r['sequence_order']}e tranche" if periodic and r['sequence_order'] else r['fee_label']);parent=r['fee_label']
            columns.setdefault(key,{'key':key,'group':group,'parent':parent,'label':label,'order':r['period_order'] or r['sequence_order'] or 999,'regulatory':r['regulatory']})
            students[sid]['cells'][key]={'net':r['net_amount'],'paid':r['paid_amount'],'advance':r['advance_amount'],'period_order':r['period_order'],'due_date':r['due_date'],'label':label}
        # Terminal status fills only obligations whose period is on/after the effective date; cancelled post-status charges should normally already be absent.
        from edusync.modules.finance_recovery.domain.class_register import terminal_label
        for sid,st in students.items():
            ev=events.get(sid)
            if ev:
                st['terminal']={'type':ev['event_type'],'effective_date':ev['effective_date']}
                for cell in st['cells'].values():
                    if cell.get('due_date') and cell['due_date']>=ev['effective_date']:
                        cell['status_label']=terminal_label(ev['event_type'])
        cols=sorted(columns.values(),key=lambda x:(0 if x['group']=='REGISTRATION' else 1 if x['group']=='MONTHLY' else 2,x['order'],x['parent'],x['label']))
        
        from edusync.modules.finance_recovery.domain.summaries import register_footer
        student_rows=list(students.values())
        return {'class_label':cr['class_label'],'section_label':cr['section_label'] or '','columns':cols,'students':student_rows,'currency':currency,'footer':register_footer(student_rows,cols)}

    def class_monthly(self,school_id,year_id,class_id,currency='CDF'):
        sql="""WITH base AS (
          SELECT CASE WHEN fc.periodicity='MONTHLY' THEN COALESCE(fc.period_order,((EXTRACT(MONTH FROM fc.due_date)::int+3)%%12)+1,0) ELSE 100 END ord,CASE WHEN fc.periodicity='MONTHLY' THEN COALESCE(fc.period_label,to_char(fc.due_date,'TMMonth'),'Autres') ELSE fc.label END month_label,
          fc.enrollment_id,fc.effective_net_amount net_amount,fc.paid_amount,fc.outside_cash_amount outside_cash
          FROM finance_charge_effective fc JOIN enrollments e ON e.id=fc.enrollment_id WHERE fc.school_id=%s AND e.academic_year_id=%s AND e.class_id=%s AND fc.status='ACTIVE' AND fc.currency=%s AND fc.effective_net_amount>0
        ), agg AS (SELECT ord,month_label,count(DISTINCT enrollment_id) debtors,count(DISTINCT enrollment_id) FILTER (WHERE paid_amount+outside_cash>=net_amount) in_order,count(DISTINCT enrollment_id) FILTER (WHERE paid_amount+outside_cash<net_amount) not_in_order,sum(net_amount) expected,sum(paid_amount) cash_collected,sum(outside_cash) outside_cash FROM base GROUP BY ord,month_label)
        SELECT ord,month_label,debtors,in_order,not_in_order,expected,cash_collected,outside_cash,cash_collected+outside_cash regularized_total,greatest(expected-cash_collected-outside_cash,0) remaining,CASE WHEN expected>0 THEN round((cash_collected+outside_cash)*100/expected,1) ELSE 0 END recovery_rate FROM agg ORDER BY ord,month_label"""
        with self.conn.cursor(row_factory=dict_row) as c:c.execute(sql,(school_id,year_id,class_id,currency));return [dict(r) for r in c.fetchall()]

    def section_list(self,school_id,year_id):
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute("""SELECT DISTINCT sec.id,sec.label FROM school_sections sec JOIN school_classes sc ON sc.section_id=sec.id AND sc.school_id=sec.school_id JOIN enrollments e ON e.class_id=sc.id AND e.school_id=sc.school_id WHERE sec.school_id=%s AND e.academic_year_id=%s AND e.status<>'CANCELLED' ORDER BY sec.label""",(school_id,year_id));return [dict(r) for r in c.fetchall()]

    MONTHS=('Septembre','Octobre','Novembre','Décembre','Janvier','Février','Mars','Avril','Mai','Juin','Juillet','Août')
    def summary_scope(self,school_id,year_id,*,class_id=None,section_id=None,fee_type_id=None,period_order=None):
        """Owner, 2026-12-09: the synthesis says which fee, which period and which section / class it covers."""
        out={'fee':None,'period':None,'section':None,'class':None}
        with self.conn.cursor(row_factory=dict_row) as c:
            if fee_type_id is not None:
                c.execute("SELECT label FROM fee_types WHERE id=%s AND school_id=%s",(fee_type_id,school_id));r=c.fetchone();out['fee']=r['label'] if r else None
            if period_order is not None:
                if fee_type_id is not None:
                    c.execute("""SELECT fc.period_label FROM finance_charge_effective fc JOIN enrollments e ON e.id=fc.enrollment_id AND e.school_id=fc.school_id
                                 WHERE fc.school_id=%s AND e.academic_year_id=%s AND fc.fee_type_id=%s AND fc.period_order=%s
                                   AND fc.period_label IS NOT NULL LIMIT 1""",(school_id,year_id,fee_type_id,period_order));r=c.fetchone()
                    out['period']=r['period_label'] if r else None
                if not out['period']:out['period']=self.MONTHS[period_order-1] if 1<=period_order<=12 else f"Période {period_order}"
            if section_id is not None:
                c.execute("SELECT label FROM school_sections WHERE id=%s AND school_id=%s",(section_id,school_id));r=c.fetchone();out['section']=r['label'] if r else None
            if class_id is not None:
                c.execute("SELECT label FROM school_classes WHERE id=%s AND school_id=%s",(class_id,school_id));r=c.fetchone();out['class']=r['label'] if r else None
        return out
    def scope_summary(self,school_id,year_id,currency='CDF',section_id=None,period_order=None,fee_type_id=None):
        extra=" AND sc.section_id=%s" if section_id else ""; params=[school_id,year_id,currency]+([section_id] if section_id else [])
        if fee_type_id is not None:
            extra += " AND fc.fee_type_id=%s";params.append(fee_type_id)
        if period_order is not None:
            # Backward compatibility: the old month-only API still derives a missing monthly order from the due date.
            # With the professional fee selector, periods belong to that fee and use their explicit order.
            extra += (" AND fc.period_order=%s" if fee_type_id is not None else
                      " AND fc.periodicity='MONTHLY' AND COALESCE(fc.period_order,((EXTRACT(MONTH FROM fc.due_date)::int+3)%%12)+1,0)=%s")
            params.append(period_order)
        sql=f"""WITH b AS (SELECT sc.id class_id,sc.label class_label,sec.id section_id,sec.label section_label,e.id enrollment_id,fc.effective_net_amount net_amount,fc.paid_amount,fc.outside_cash_amount outside_cash FROM school_classes sc JOIN school_sections sec ON sec.id=sc.section_id JOIN enrollments e ON e.class_id=sc.id AND e.school_id=sc.school_id JOIN finance_charge_effective fc ON fc.enrollment_id=e.id AND fc.school_id=e.school_id WHERE sc.school_id=%s AND e.academic_year_id=%s AND fc.currency=%s AND fc.status='ACTIVE' AND fc.effective_net_amount>0 {extra}), per_student AS (SELECT class_id,class_label,section_id,section_label,enrollment_id,sum(net_amount) expected,sum(paid_amount) cash_collected,sum(outside_cash) outside_cash FROM b GROUP BY class_id,class_label,section_id,section_label,enrollment_id) SELECT class_id,class_label,section_id,section_label,count(*) debtors,count(*) FILTER(WHERE cash_collected+outside_cash>=expected) in_order,count(*) FILTER(WHERE cash_collected+outside_cash<expected) not_in_order,sum(expected) expected,sum(cash_collected) cash_collected,sum(outside_cash) outside_cash,sum(cash_collected+outside_cash) regularized_total,sum(greatest(expected-cash_collected-outside_cash,0)) remaining,CASE WHEN sum(expected)>0 THEN round(sum(cash_collected+outside_cash)*100/sum(expected),1) ELSE 0 END recovery_rate FROM per_student GROUP BY class_id,class_label,section_id,section_label ORDER BY class_label"""
        with self.conn.cursor(row_factory=dict_row) as c:c.execute(sql,tuple(params));return [dict(r) for r in c.fetchall()]

    # ------------------------------------------------------------ rapport de recouvrement de direction (14/11/2026)
    @staticmethod
    def _scope_filter(scopes):
        """Same rule as monthly(): SCHOOL sees all; SECTION/CYCLE and CLASS grants are intersected, never widened."""
        if any(t=='SCHOOL' for t,_ in scopes): return 'TRUE',[]
        sections=[str(v).upper() for t,v in scopes if t in ('SECTION','CYCLE') and v]
        classes=[str(v).upper() for t,v in scopes if t=='CLASS' and v]
        parts,args=[],[]
        if sections: parts.append('upper(ss.code)=ANY(%s)'); args.append(sections)
        if classes: parts.append('upper(sc.code)=ANY(%s)'); args.append(classes)
        return ('('+' OR '.join(parts)+')' if parts else 'FALSE'),args

    # ------------------------------------------------------------ rapport de la semaine / du mois (owner, 2026-11-19)
    def digest_cash(self,school_id,currency,start,end,prev_start,prev_end):
        """Net cash received by the school's desks (receipts + advance funds − cancellations / refunds), per business day.
        School-wide only: the desks serve every section."""
        sql="""WITH mv AS (
          SELECT s.business_date d,p.amount a FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id
           WHERE s.school_id=%(s)s AND p.currency=%(c)s AND s.business_date BETWEEN %(ps)s AND %(e)s
          UNION ALL SELECT s.business_date,f.amount FROM finance_advance_funds f JOIN finance_cash_sessions s ON s.id=f.cash_session_id
           WHERE s.school_id=%(s)s AND f.currency=%(c)s AND s.business_date BETWEEN %(ps)s AND %(e)s
          UNION ALL SELECT r.business_date,-r.amount FROM finance_payment_reversals r
           WHERE r.school_id=%(s)s AND r.currency=%(c)s AND r.business_date BETWEEN %(ps)s AND %(e)s)
          SELECT d,sum(a) a FROM mv GROUP BY d ORDER BY d"""
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute(sql,{"s":school_id,"c":currency,"ps":prev_start,"e":end});days=[dict(r) for r in c.fetchall()]
            c.execute("""SELECT count(*) n FROM finance_payment_reversals WHERE school_id=%s AND business_date BETWEEN %s AND %s""",(school_id,start,end))
            reversals=c.fetchone()["n"]
            c.execute("""SELECT count(*) n FROM finance_cash_sessions WHERE school_id=%s AND status='OPEN' AND business_date<CURRENT_DATE""",(school_id,))
            open_sessions=c.fetchone()["n"]
            # Management evidence attached to the automatic report. Keep the collection figure above unchanged
            # (receipts net of reversals); the ledger below explains the physical cash balance: entries − outflows.
            c.execute("""SELECT * FROM (
              SELECT s.business_date d,p.created_at at,'ENTREE' direction,
                     CASE WHEN EXISTS (SELECT 1 FROM finance_product_sales ps WHERE ps.payment_id=p.id)
                          THEN 'Vente article' ELSE 'Paiement élève' END operation,
                     concat_ws(' ',st.last_name,st.middle_name,st.first_name) party,
                     p.receipt_number reference,NULL::text reason,p.amount
                FROM finance_payments p JOIN finance_cash_sessions s ON s.id=p.cash_session_id
                LEFT JOIN enrollments e ON e.id=p.enrollment_id LEFT JOIN students st ON st.id=e.student_id
               WHERE s.school_id=%(s)s AND p.currency=%(c)s AND s.business_date BETWEEN %(a)s AND %(e)s
              UNION ALL
              SELECT s.business_date,e.created_at,'SORTIE','Dépense',e.label,coalesce(e.reference,e.label),e.reason,e.amount
                FROM finance_cash_expenses e JOIN finance_cash_sessions s ON s.id=e.cash_session_id
               WHERE s.school_id=%(s)s AND e.currency=%(c)s AND s.business_date BETWEEN %(a)s AND %(e)s
              UNION ALL
              SELECT r.business_date,r.performed_at,'SORTIE',
                     CASE WHEN r.reversal_type='REMBOURSEMENT' THEN 'Remboursement' WHEN r.reversal_type='REAFFECTATION' THEN 'Réaffectation (élève corrigé)' ELSE 'Annulation' END,
                     NULL,p.receipt_number,r.reason,r.amount
                FROM finance_payment_reversals r JOIN finance_payments p ON p.id=r.payment_id
               WHERE r.school_id=%(s)s AND r.currency=%(c)s AND r.business_date BETWEEN %(a)s AND %(e)s
              UNION ALL
              SELECT s.business_date,f.received_at,'ENTREE','Fonds anticipé',NULL,f.receipt_number,NULL,f.amount
                FROM finance_advance_funds f JOIN finance_cash_sessions s ON s.id=f.cash_session_id
               WHERE s.school_id=%(s)s AND f.currency=%(c)s AND f.origin_type='PAYMENT_ADVANCE'
                 AND s.business_date BETWEEN %(a)s AND %(e)s
              UNION ALL
              SELECT cl.business_date,cl.performed_at,'SORTIE','Restitution fonds anticipé',NULL,
                     coalesce(f.receipt_number,f.reference),cl.reason,cl.amount
                FROM finance_advance_fund_closures cl JOIN finance_advance_funds f ON f.id=cl.fund_id
               WHERE cl.school_id=%(s)s AND f.currency=%(c)s AND cl.closure_type IN ('ANNULATION','REMBOURSEMENT')
                 AND cl.business_date BETWEEN %(a)s AND %(e)s
            ) ledger ORDER BY d,at,reference""",{"s":school_id,"c":currency,"a":start,"e":end})
            movements=[dict(r) for r in c.fetchall()]
        cur=[x for x in days if start<=x["d"]<=end];prev=[x for x in days if prev_start<=x["d"]<=prev_end]
        best=max(cur,key=lambda x:x["a"]) if cur else None
        entries=sum((r["amount"] for r in movements if r["direction"]=='ENTREE'),0)
        outflows=sum((r["amount"] for r in movements if r["direction"]=='SORTIE'),0)
        return {"total":sum((x["a"] for x in cur),0),"previous":sum((x["a"] for x in prev),0),
                "best_day":(best["d"],best["a"]) if best and best["a"]>0 else None,
                "entries":entries,"outflows":outflows,"net":entries-outflows,"movements":movements},\
               {"reversals":int(reversals),"open_sessions":int(open_sessions)}

    def digest_pupils(self,school_id,year_id,start,end,class_ids=None):
        """Active pupils and departures of the period, limited to the reader's classes (None = whole school)."""
        cls="" if class_ids is None else " AND e.class_id=ANY(%(cls)s)"
        args={"s":school_id,"y":year_id,"a":start,"b":end,"cls":list(class_ids or [])}
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute(f"""SELECT count(DISTINCT e.student_id) n FROM enrollments e JOIN students st ON st.id=e.student_id
                          WHERE e.school_id=%(s)s AND e.academic_year_id=%(y)s AND e.status='VALIDATED' AND st.status='ACTIVE'{cls}""",args)
            active=c.fetchone()["n"]
            c.execute(f"""SELECT coalesce(ev.cause,ev.event_type) AS event_type,sc.label FROM student_status_events ev
                          JOIN enrollments e ON e.student_id=ev.student_id AND e.school_id=ev.school_id AND e.academic_year_id=%(y)s
                          JOIN school_classes sc ON sc.id=e.class_id
                          WHERE ev.school_id=%(s)s AND ev.event_type IN ('ABANDON','TRANSFER') AND ev.effective_date BETWEEN %(a)s AND %(b)s{cls}
                          ORDER BY ev.effective_date""",args)
            rows=c.fetchall()
        return {"active":int(active),"abandons":[r["label"] for r in rows if r["event_type"]=="ABANDON"],
                "deaths":[r["label"] for r in rows if r["event_type"]=="DEATH"],
                "transfers":[r["label"] for r in rows if r["event_type"]=="TRANSFER"]}

    def scope_classes(self,school_id,scopes):
        """None = the whole school; otherwise the ids of the classes the actor may see (same rule as _scope_filter).
        Owner, 2026-11-17: a préfet must see only HIS section in the class registers and the summaries."""
        from edusync.adapters.class_scope import visible_class_ids
        return visible_class_ids(getattr(self,'conn',None),school_id,scopes)

    def direction_report_rows(self,school_id,year_id,currency,*,as_of,fee_type_id=None,period_order=None,scopes=()):
        """Rows for the direction report: (charges in scope, pupils for whom the period is not due).
        Without an explicit period, only obligations already due at `as_of` are kept. A charge after an abandon or a
        transfer is not owed (same rule as the class register)."""
        scope_sql,scope_args=self._scope_filter(scopes)
        f_charge,f_args=[],[]
        if fee_type_id is not None: f_charge.append('fc.fee_type_id=%s'); f_args.append(fee_type_id)
        if period_order is not None: f_charge.append('fc.period_order=%s'); f_args.append(period_order)
        else:
            f_charge.append("""((fc.periodicity='MONTHLY' AND fc.due_date IS NOT NULL
                              AND date_trunc('month',fc.due_date)<date_trunc('month',%s::date))
                             OR (fc.periodicity<>'MONTHLY' AND (fc.due_date IS NULL OR fc.due_date<=%s)))""")
            f_args.extend((as_of,as_of))
        charge_filter=' AND '.join(f_charge)
        common="""s.matricule,concat_ws(' ',s.last_name,s.middle_name,s.first_name) student_name,e.enrolled_on,
              sc.id class_id,sc.label class_label,ss.id section_id,ss.label section_label"""
        sql=f"""SELECT e.id enrollment_id,{common},fc.id charge_id,fc.periodicity,s.id student_id,s.family_id,fa.display_name family_name,
              coalesce(ft.label,fc.label) fee_label,coalesce(fc.period_label,fc.label) period_label,fc.period_order,fc.due_date,
              fc.effective_net_amount net,fc.net_amount gross_net,fc.decision_amount,fc.paid_amount paid,fc.outside_cash_amount outside,
              coalesce((SELECT sum(at.amount) FROM finance_advance_targets at WHERE at.school_id=fc.school_id AND at.charge_id=fc.id),0) advance,
              coalesce(g.full_name,fa.display_name) contact_name,coalesce(nullif(g.phone,''),nullif(fa.phone,'')) contact_phone
            FROM enrollments e JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id
            JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id
            JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=e.school_id
            JOIN finance_charge_effective fc ON fc.enrollment_id=e.id AND fc.school_id=e.school_id
            LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id AND ft.school_id=fc.school_id
            LEFT JOIN families fa ON fa.id=s.family_id AND fa.school_id=s.school_id
            LEFT JOIN LATERAL (SELECT gg.full_name,gg.phone FROM family_guardians fg JOIN guardians gg ON gg.id=fg.guardian_id AND gg.school_id=fg.school_id
                                WHERE fg.school_id=s.school_id AND fg.family_id=s.family_id AND fg.active
                                ORDER BY fg.is_primary DESC,(nullif(gg.phone,'') IS NOT NULL) DESC,fg.created_at LIMIT 1) g ON TRUE
           WHERE e.school_id=%s AND e.academic_year_id=%s AND e.status<>'CANCELLED' AND fc.status='ACTIVE' AND fc.currency=%s
             AND {charge_filter} AND {scope_sql}
             AND NOT EXISTS (SELECT 1 FROM student_status_events ev WHERE ev.school_id=e.school_id AND ev.student_id=e.student_id
                   AND ev.event_type IN ('ABANDON','TRANSFER') AND fc.due_date IS NOT NULL AND ev.effective_date<=fc.due_date
                   AND ev.effective_date BETWEEN (SELECT start_date FROM academic_years WHERE id=e.academic_year_id)
                                             AND (SELECT end_date FROM academic_years WHERE id=e.academic_year_id))"""
        f_sched,fs_args=[],[]
        if fee_type_id is not None: f_sched.append('fs.fee_type_id=%s'); fs_args.append(fee_type_id)
        if period_order is not None: f_sched.append('fs.period_order=%s'); fs_args.append(period_order)
        else:
            f_sched.append("""((ft.periodicity='MONTHLY' AND fs.due_date IS NOT NULL
                             AND date_trunc('month',fs.due_date)<date_trunc('month',%s::date))
                            OR (ft.periodicity<>'MONTHLY' AND (fs.due_date IS NULL OR fs.due_date<=%s)))""")
            fs_args.extend((as_of,as_of))
        # Monthly periods the annual policy did not make due (arrival after the cut-off day): no charge exists for them.
        arrivals=f"""SELECT DISTINCT e.id enrollment_id,{common},coalesce(fs.period_label,ft.label) period_label,fs.period_order,'ARRIVAL' reason
            FROM finance_exigibility_assessments a JOIN fee_schedules fs ON fs.id=a.schedule_id AND fs.school_id=a.school_id
            JOIN fee_types ft ON ft.id=fs.fee_type_id AND ft.school_id=fs.school_id
            JOIN enrollments e ON e.id=a.enrollment_id AND e.school_id=a.school_id
            JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id
            JOIN school_classes sc ON sc.id=e.class_id AND sc.school_id=e.school_id
            JOIN school_sections ss ON ss.id=sc.section_id AND ss.school_id=e.school_id
           WHERE a.school_id=%s AND e.academic_year_id=%s AND e.status<>'CANCELLED' AND fs.currency=%s AND a.status IN ('NOT_APPLICABLE','NOT_EXIGIBLE')
             AND {' AND '.join(f_sched)} AND {scope_sql}
             AND NOT EXISTS (SELECT 1 FROM finance_charges c WHERE c.school_id=a.school_id AND c.enrollment_id=a.enrollment_id
                               AND c.schedule_id=a.schedule_id AND c.status='ACTIVE' AND c.net_amount>0)"""
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute(sql,(school_id,year_id,currency,*f_args,*scope_args)); charges=[dict(r) for r in c.fetchall()]
            c.execute(arrivals,(school_id,year_id,currency,*fs_args,*scope_args)); arrived=[dict(r) for r in c.fetchall()]
        exempt=[{**{k:r[k] for k in ('enrollment_id','matricule','student_name','enrolled_on','class_id','class_label','section_id','section_label','period_label')},'reason':'EXEMPTION'}
                for r in charges if r['net']<=0]
        return charges,arrived+exempt

    def period_label(self,school_id,period_order):
        with self.conn.cursor() as c:
            c.execute("SELECT period_label FROM finance_charges WHERE school_id=%s AND period_order=%s AND period_label IS NOT NULL LIMIT 1",(school_id,period_order))
            r=c.fetchone();return r[0] if r else None

    def fee_label(self,school_id,fee_type_id,period_order=None):
        with self.conn.cursor(row_factory=dict_row) as c:
            c.execute("SELECT label FROM fee_types WHERE school_id=%s AND id=%s",(school_id,fee_type_id)); f=c.fetchone()
            if not f: return None,None
            period=None
            if period_order is not None:
                c.execute("SELECT period_label FROM fee_schedules WHERE school_id=%s AND fee_type_id=%s AND period_order=%s AND period_label IS NOT NULL LIMIT 1",(school_id,fee_type_id,period_order))
                p=c.fetchone(); period=p['period_label'] if p else f"Période {period_order}"
            return f['label'],period
