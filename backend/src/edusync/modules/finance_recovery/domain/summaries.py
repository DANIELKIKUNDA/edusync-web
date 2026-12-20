from decimal import Decimal

def total_row(rows,label='TOTAL GÉNÉRAL',sum_counts=True):
    def d(k): return sum((Decimal(str(r.get(k) or 0)) for r in rows),Decimal('0'))
    expected=d('expected'); regularized=d('regularized_total')
    out={'label':label,'expected':expected,'cash_collected':d('cash_collected'),'outside_cash':d('outside_cash'),'regularized_total':regularized,'remaining':d('remaining'),'recovery_rate':Decimal('0') if expected<=0 else (regularized*100/expected).quantize(Decimal('0.1'))}
    for k in ('debtors','in_order','not_in_order'): out[k]=sum(int(r.get(k) or 0) for r in rows) if sum_counts else None
    return out

def _cell_amounts(cell):
    """(net due, regularized capped at the net due) of one register cell."""
    net=Decimal(str(cell.get('net') or 0))
    return net,min(Decimal(str(cell.get('paid') or 0))+Decimal(str(cell.get('advance') or 0)),net)

def _rate(regularized,expected):
    return None if expected<=0 else (regularized*100/expected).quantize(Decimal('0.1'))

def register_footer(students,columns):
    """Register footer, computed ONCE on the server for the screen, the PDF and the Excel (owner, 2026-12-06).

    Global (year) figures as before, plus ``by_column`` — one value per month / fee, exactly under its column:
    debtors (net due > 0, « Abandon » / « Transféré » cells excluded), expected, regularized (paid + advance, capped at
    what is due), remaining, in_order, not_in_order, recovery_rate (None when nothing is expected) — and ``by_student``:
    what each pupil regularized over the year (the « Total » column).
    """
    debtors=in_order=0; expected=regularized=Decimal('0')
    by_column={col['key']:{'debtors':0,'expected':Decimal('0'),'regularized':Decimal('0'),'in_order':0} for col in columns}
    by_student={}
    for st in students:
        se=sr=Decimal('0')
        for col in columns:
            cell=st.get('cells',{}).get(col['key'])
            if not cell or cell.get('status_label'): continue
            net,reg=_cell_amounts(cell)
            se+=net; sr+=reg
            if net>0:
                c=by_column[col['key']]; c['debtors']+=1; c['expected']+=net; c['regularized']+=reg
                if reg>=net: c['in_order']+=1
        if se>0:
            debtors+=1
            if sr>=se: in_order+=1
        expected+=se; regularized+=sr; by_student[str(st.get('student_id'))]=sr
    for c in by_column.values():
        c['remaining']=max(c['expected']-c['regularized'],Decimal('0')); c['not_in_order']=max(c['debtors']-c['in_order'],0); c['recovery_rate']=_rate(c['regularized'],c['expected'])
    remaining=max(expected-regularized,Decimal('0')); rate=_rate(regularized,expected) or Decimal('0')
    return {'debtors':debtors,'expected':expected,'regularized':regularized,'remaining':remaining,'in_order':in_order,'not_in_order':max(debtors-in_order,0),'recovery_rate':rate,
            'by_column':by_column,'by_student':by_student}

_SUMS=('debtors','in_order','not_in_order','expected','cash_collected','outside_cash','regularized_total','remaining')

def by_section(rows):
    """One line per section, added up from its classes."""
    groups={}
    for r in rows:
        g=groups.setdefault(str(r['section_id']),{'label':r['section_label'],**{k:0 for k in _SUMS}})
        for k in _SUMS:g[k]+=r[k] or 0
    for g in groups.values():g['recovery_rate']=0 if not g['expected'] else round(g['regularized_total']*100/g['expected'],1)
    return list(groups.values())

def summary_title(kind,*,whole_school,period_order=None,fee_type_id=None):
    if kind=='class':return 'SYNTHÈSE MENSUELLE PAR CLASSE'
    if kind=='section':return 'SYNTHÈSE CIBLÉE DE LA SECTION' if period_order is not None or fee_type_id else 'SYNTHÈSE DE LA SECTION'
    monthly='MENSUELLE ' if period_order is not None else ''
    return f"SYNTHÈSE {monthly}GLOBALE DE L'ÉCOLE" if whole_school else f'SYNTHÈSE {monthly}DE VOTRE PÉRIMÈTRE'

def summary_scope_line(kind,lab):
    """« Frais : Minerval · Période : Octobre · Section : Secondaire » — never a synthesis that does not say what it counts."""
    parts=[]
    if kind=='class':
        parts.append(f"Classe : {lab.get('class') or '—'}");parts.append('Frais : tous les frais, mois par mois')
    else:
        if kind=='section':parts.append(f"Section : {lab.get('section') or '—'}")
        parts.append(f"Frais : {lab['fee']}" if lab.get('fee') else 'Frais : tous les frais')
        parts.append(f"Période : {lab['period']}" if lab.get('period') else "Période : toute l'année")
    return ' · '.join(parts)
