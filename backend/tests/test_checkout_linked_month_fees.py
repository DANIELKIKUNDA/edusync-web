"""Frais liés d'un même mois (propriétaire, 29/11/2026, EXCELLENCIA COLLEGE RIZIKI) : en option technique, le mois vaut
83 000 = minerval 63 000 + frais de pratique 20 000 ; en 4e, 120 000 = 70 000 + frais connexes 50 000. Le parent paie « le
mois » : les frais du mois sont choisis ensemble, l'argent est partagé au prorata, jamais un frais payé et l'autre ouvert."""
from decimal import Decimal
from uuid import uuid4

import pytest

from edusync.modules.finance_checkout.domain.models import (DueCharge, allocate, month_siblings, predecessors,
                                                            sequential_eligibility, validate_selection)

CHAIN = "MONTHLY:SCOLARITE"


def ch(label, net, order, paid=0, chain=CHAIN):
    return DueCharge(uuid4(), label, "CDF", Decimal(net), Decimal(paid), "MONTHLY", label.split(" — ")[-1], order, chain, order)


def technique():
    return [ch("Minerval — Septembre", 63000, 1), ch("Frais de pratique — Septembre", 20000, 1),
            ch("Minerval — Octobre", 63000, 2), ch("Frais de pratique — Octobre", 20000, 2)]


def test_the_two_fees_of_the_month_are_eligible_together_and_the_next_month_waits():
    m_sep, p_sep, m_oct, p_oct = technique()
    elig = sequential_eligibility([m_sep, p_sep, m_oct, p_oct])
    assert elig[m_sep.id][0] and elig[p_sep.id][0]                       # avant : la pratique attendait le minerval
    assert not elig[m_oct.id][0] and not elig[p_oct.id][0]
    preds = predecessors([m_sep, p_sep, m_oct, p_oct])
    assert preds[p_sep.id] == [] and set(preds[m_oct.id]) == {m_sep.id, p_sep.id}


def test_one_fee_of_the_month_alone_is_refused():
    m_sep, p_sep, m_oct, p_oct = technique()
    rows = [m_sep, p_sep, m_oct, p_oct]
    with pytest.raises(ValueError, match="se paient ensemble"):
        validate_selection(rows, [m_sep.id])                               # 63 000 seuls : refusé
    with pytest.raises(ValueError, match="se paient ensemble"):
        validate_selection(rows, [p_sep.id])
    assert validate_selection(rows, [m_sep.id, p_sep.id]) == Decimal("83000")
    assert set(month_siblings(rows)[m_sep.id]) == {p_sep.id}


def test_full_month_pays_both_and_part_of_a_month_is_shared_in_proportion():
    m_sep, p_sep, *_ = technique()
    full = dict((c.label, a) for c, a in allocate([m_sep, p_sep], Decimal("83000")))
    assert full == {"Minerval — Septembre": Decimal("63000"), "Frais de pratique — Septembre": Decimal("20000")}
    half = dict((c.label, a) for c, a in allocate([m_sep, p_sep], Decimal("41500")))
    assert half == {"Minerval — Septembre": Decimal("31500"), "Frais de pratique — Septembre": Decimal("10000")}
    odd = allocate([m_sep, p_sep], Decimal("50000"))
    assert sum(a for _, a in odd) == Decimal("50000") and all(a > 0 for _, a in odd)   # jamais un frais seul


def test_two_months_the_first_is_completed_then_the_second_is_shared():
    m_sep, p_sep, m_oct, p_oct = technique()
    got = dict((c.label, a) for c, a in allocate([m_sep, p_sep, m_oct, p_oct], Decimal("124500")))
    assert got["Minerval — Septembre"] == 63000 and got["Frais de pratique — Septembre"] == 20000
    assert got["Minerval — Octobre"] == 31500 and got["Frais de pratique — Octobre"] == 10000


def test_a_month_already_partly_paid_shares_what_each_fee_still_owes():
    m = ch("Minerval — Novembre", 70000, 3, paid=35000); c = ch("Frais connexes — Novembre", 50000, 3, paid=25000)
    got = dict((x.label, a) for x, a in allocate([m, c], Decimal("60000")))
    assert got == {"Minerval — Novembre": Decimal("35000"), "Frais connexes — Novembre": Decimal("25000")}


def test_a_school_with_only_the_minerval_is_unchanged():
    a, b = ch("Minerval — Septembre", 55000, 1), ch("Minerval — Octobre", 55000, 2)
    assert month_siblings([a, b]) == {a.id: [], b.id: []}
    assert [(x.label, v) for x, v in allocate([a, b], Decimal("80000"))] == [("Minerval — Septembre", 55000), ("Minerval — Octobre", 25000)]
    other = ch("Bus — Septembre", 10000, 1, chain=None)
    assert month_siblings([a, other])[a.id] == []                                # un autre frais n'est jamais lié
