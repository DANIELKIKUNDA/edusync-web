from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable
from uuid import UUID

NON_SEQUENTIAL='NONE'
MONTH_ORDER={"SEPTEMBRE":1,"OCTOBRE":2,"NOVEMBRE":3,"DECEMBRE":4,"JANVIER":5,"FEVRIER":6,"FÉVRIER":6,"MARS":7,"AVRIL":8,"MAI":9,"JUIN":10,"JUILLET":11,"AOUT":12,"AOÛT":12}

@dataclass(frozen=True,slots=True)
class DueCharge:
    id:UUID; label:str; currency:str; net:Decimal; paid:Decimal=Decimal('0'); periodicity:str='ONE_OFF'; period_label:str|None=None; period_order:int|None=None; sequence_group:str|None=None; sequence_order:int|None=None
    @property
    def remaining(self)->Decimal:return max(Decimal('0'),self.net-self.paid)
    @property
    def settled(self)->bool:return self.remaining==0
    @property
    def chain(self)->str|None:
        # N3-E / G-FIN-1 (Desktop _validate_allocations): only the monthly tuition (SCOLARITE family) and the tranches are
        # sequential; another monthly fee is marked NON_SEQUENTIAL and may be paid in any order.
        if self.sequence_group==NON_SEQUENTIAL:return None
        if self.sequence_group:return self.sequence_group
        if self.periodicity=='MONTHLY':return 'MONTHLY'
        if self.periodicity in {'INSTALLMENT','PERIODIC'}:return self.label.split(' · ')[0]
        return None
    @property
    def order(self)->int:
        if self.sequence_order is not None:return self.sequence_order
        if self.period_order is not None:return self.period_order
        return MONTH_ORDER.get((self.period_label or '').upper(),999)

def sequential_eligibility(charges:Iterable[DueCharge])->dict[UUID,tuple[bool,str|None]]:
    rows=list(charges); result={c.id:(not c.settled,None if not c.settled else 'Déjà soldé') for c in rows}
    groups:dict[str,list[DueCharge]]={}
    for c in rows:
        if c.chain:groups.setdefault(c.chain,[]).append(c)
    for chain,items in groups.items():
        ordered=sorted(items,key=lambda c:(c.order,str(c.id)))
        first_due=next((c for c in ordered if not c.settled),None)
        for c in ordered:
            if c.settled:result[c.id]=(False,'Déjà soldé')
            # same month (minerval + frais de pratique / connexes, owner 2026-11-29): eligible together, never one before the other
            elif first_due and c.order!=first_due.order:result[c.id]=(False,f"{first_due.period_label or first_due.label} doit être soldé d’abord")
            else:result[c.id]=(True,None)
    return result

def next_sequential_charge(charges:Iterable[DueCharge])->DueCharge|None:
    rows=list(charges); elig=sequential_eligibility(rows)
    seq=sorted((c for c in rows if c.chain),key=lambda c:(c.chain or '',c.order,str(c.id)))
    return next((c for c in seq if elig[c.id][0]),None)

def next_monthly_charge(charges:Iterable[DueCharge])->DueCharge|None:
    rows=[c for c in charges if c.periodicity=='MONTHLY']; elig=sequential_eligibility(rows)
    return next((c for c in sorted(rows,key=lambda c:(c.order,str(c.id))) if elig[c.id][0]),None)

def predecessors(charges:Iterable[DueCharge])->dict[UUID,list[UUID]]:
    """Unsettled earlier periods of the same sequential chain, per charge."""
    rows=list(charges); out={c.id:[] for c in rows}; groups:dict[str,list[DueCharge]]={}
    for c in rows:
        if c.chain:groups.setdefault(c.chain,[]).append(c)
    for items in groups.values():
        ordered=sorted(items,key=lambda c:(c.order,str(c.id)))
        for pos,c in enumerate(ordered):out[c.id]=[p.id for p in ordered[:pos] if not p.settled and p.order<c.order]
    return out

# Owner 2026-11-29 (EXCELLENCIA COLLEGE RIZIKI): a month's tuition may be cut into several fees of the SCOLARITE family
# (minerval 63 000 + frais de pratique 20 000; in 4e minerval 70 000 + frais connexes 50 000). The parent pays « the month »:
# its fees are selected together and the money is shared between them in proportion, never one fee paid and the other open.
LINKED_CHAIN='MONTHLY:SCOLARITE'

def month_siblings(charges:Iterable[DueCharge])->dict[UUID,list[UUID]]:
    """For each unsettled monthly tuition charge, the other unsettled tuition charges of the same month."""
    rows=list(charges); out={c.id:[] for c in rows}; groups:dict[int,list[DueCharge]]={}
    for c in rows:
        if c.chain==LINKED_CHAIN and not c.settled:groups.setdefault(c.order,[]).append(c)
    for items in groups.values():
        for c in items:out[c.id]=[o.id for o in items if o.id!=c.id]
    return out

def allocate(selected:Iterable[DueCharge],amount:Decimal)->list[tuple[DueCharge,Decimal]]:
    """The money in chain order; inside a month of linked fees, shared in proportion to what each fee still owes (to the
    centime; the rest of the rounding goes to the largest fee)."""
    left=Decimal(str(amount)); out:list[tuple[DueCharge,Decimal]]=[]; groups:dict[tuple,list[DueCharge]]={}
    for c in sorted(selected,key=lambda x:(x.chain or '',x.order,str(x.id))):
        key=(c.chain or '',c.order) if c.chain==LINKED_CHAIN else (c.chain or '',c.order,str(c.id))
        groups.setdefault(key,[]).append(c)
    for items in groups.values():
        if left<=0:break
        due=sum((c.remaining for c in items),Decimal('0'))
        if due<=0:continue
        if left>=due:
            for c in items:
                part=min(left,c.remaining)                 # same writing as before (« 400 », never « 400.00 »)
                if part>0:out.append((c,part));left-=part
            continue
        if len(items)==1:
            out.append((items[0],left));left=Decimal('0');break
        def part(c:DueCharge)->Decimal:
            v=left*c.remaining/due
            return v.to_integral_value() if v==v.to_integral_value() else v.quantize(Decimal('0.01'),rounding='ROUND_DOWN')
        shares={c.id:part(c) for c in items}
        biggest=max(items,key=lambda c:(c.remaining,str(c.id)))
        shares[biggest.id]+=left-sum(shares.values())
        out+=[(c,shares[c.id]) for c in items if shares[c.id]>0];left=Decimal('0')
    return out

def validate_selection(charges:Iterable[DueCharge],selected:Iterable[UUID],*,exempt_predecessors:Iterable[UUID]=())->Decimal:
    """Desktop _validate_allocations: several consecutive periods may be settled on one receipt, but no later period while
    an earlier one stays open — every unsettled predecessor must be selected too (allocation runs in chain order, so a later
    period only receives money once the earlier ones are fully covered)."""
    rows=list(charges); by={c.id:c for c in rows}; ids=list(selected)
    if not ids:raise ValueError('Sélectionnez au moins un frais à encaisser')
    if any(i not in by for i in ids):raise ValueError('Frais inconnu')
    currencies={by[i].currency for i in ids}
    if len(currencies)!=1:raise ValueError('CDF et USD restent séparés : aucune conversion implicite')
    chosen=set(ids); preds=predecessors(rows); exempt=set(exempt_predecessors)
    for i in ids:
        if by[i].settled:raise ValueError('Déjà soldé')
        missing=[p for p in preds[i] if p not in chosen] if i not in exempt else []
        if missing:
            first=by[missing[0]];target=by[i];kind='La tranche' if (target.chain or '').startswith('TERM:') else 'La mensualité'
            raise ValueError(f"{kind} {target.period_label or target.label} ne peut pas être encaissée avant {first.period_label or first.label}. Réglez d'abord la période antérieure.")
    siblings=month_siblings(rows)
    for i in ids:
        missing=[s for s in siblings[i] if s not in chosen]
        if missing:
            names=', '.join(by[x].label for x in [i,*siblings[i]])
            raise ValueError(f"Les frais de {by[i].period_label or 'ce mois'} se paient ensemble ({names}) : sélectionnez-les tous.")
    return sum((by[i].remaining for i in ids),Decimal('0'))

def split_payment(amount:Decimal,current_due:Decimal,advance_enabled:bool)->tuple[Decimal,Decimal]:
    if amount<=0:raise ValueError('Montant invalide')
    normal=min(amount,current_due)
    advance=amount-normal
    if advance>0 and not advance_enabled:raise ValueError('Le surplus exige un plan anticipé disponible et la confirmation du parent')
    return normal,advance
