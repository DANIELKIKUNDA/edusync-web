"""Attribuer (ou retirer) un avantage à un élève DÉJÀ inscrit (propriétaire, 29/11/2026, reprise Riziki).

Jusqu'ici un avantage (Famille nombreuse, Enfant d'agent) ne se choisissait qu'à l'inscription : les élèves importés (APN,
Riziki) ne pouvaient jamais devenir « bénéficiaires », et la carte « Bénéficiaires d'avantages » restait à 0 alors que l'école
en a. Mêmes contrôles qu'à l'inscription :
* la politique de l'année est active (Paramètres › Avantages) ;
* pas deux avantages pour un même élève ;
* Famille nombreuse : le foyer atteint le seuil d'enfants inscrits ; nombre de bénéficiaires permis (par tranche si choisi) ;
* Enfant d'agent : l'élève est rattaché à un agent ; nombre d'enfants bénéficiaires par agent.
Les échéances PAS ENCORE PAYÉES reçoivent la remise de la politique (taux figé) ; une échéance déjà payée, même en partie,
n'est jamais réécrite (elle est comptée et signalée). Les décisions financières de l'élève sont recalculées ensuite.
Retirer : l'avantage est désactivé (jamais supprimé), les échéances pas encore payées reviennent au plein tarif.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text

from edusync.adapters.postgres_fee_schedules import apply_discount
from edusync.adapters.postgres_schooling import PostgresSchoolingRepository
from edusync.modules.schooling.domain.models import BenefitKind, StudentBenefit
from edusync.shared.domain.fee_codes import same_fee

KINDS = {"LARGE_FAMILY": "Famille nombreuse", "STAFF_CHILD": "Enfant d'agent"}


def _policy_percent(policy: dict) -> Decimal:
    return Decimal("100") if int(policy.get("free_beneficiaries") or 0) > 0 else Decimal(str(policy.get("discount_percent") or 0))


def _policy_codes(policy: dict) -> tuple[str, ...]:
    return tuple(c for c in (policy.get("applies_to_fee_codes") or []) if c)


def _enrollment(conn, school_id: UUID, student_id: UUID) -> dict[str, Any]:
    row = conn.execute(text("""SELECT e.id,e.academic_year_id,s.family_id,s.status FROM enrollments e
          JOIN academic_years y ON y.id=e.academic_year_id AND y.status='ACTIVE' JOIN students s ON s.id=e.student_id AND s.school_id=e.school_id
         WHERE e.school_id=:sid AND e.student_id=:st AND e.status='VALIDATED'"""), {"sid": school_id, "st": student_id}).mappings().first()
    if row is None:
        raise LookupError("Cet élève n'a pas d'inscription validée dans l'année en cours")
    return dict(row)


def _reprice(conn, school_id: UUID, enrollment_id: UUID, percent: Decimal, codes: tuple[str, ...], fallback: str | None) -> dict[str, int]:
    """Remise (ou plein tarif si percent = 0) sur les échéances actives PAS ENCORE PAYÉES couvertes par l'avantage."""
    rows = conn.execute(text("""SELECT fc.id,fc.net_amount,fc.gross_amount,fc.discount_amount,fc.paid_amount,upper(coalesce(ft.code,'')) fee_code,
             coalesce((SELECT sum(r.amount) FROM finance_charge_regularizations r WHERE r.school_id=fc.school_id AND r.charge_id=fc.id),0) outside
          FROM finance_charges fc LEFT JOIN fee_types ft ON ft.id=fc.fee_type_id
         WHERE fc.school_id=:sid AND fc.enrollment_id=:e AND fc.status='ACTIVE' FOR UPDATE OF fc"""), {"sid": school_id, "e": enrollment_id}).mappings().all()
    wanted = list(codes) or ([fallback] if fallback else [])
    out = {"updated": 0, "paid_kept": 0}
    for r in rows:
        if wanted and not any(same_fee(c, r["fee_code"]) for c in wanted):
            continue
        if Decimal(str(r["paid_amount"] or 0)) > 0 or Decimal(str(r["outside"] or 0)) > 0:
            out["paid_kept"] += 1                                  # déjà payée : jamais réécrite
            continue
        gross = Decimal(str(r["gross_amount"] if r["gross_amount"] is not None else Decimal(str(r["net_amount"])) + Decimal(str(r["discount_amount"] or 0))))
        g, pct, discount, net = apply_discount(gross, percent)
        conn.execute(text("""UPDATE finance_charges SET gross_amount=:g,discount_percent=:p,discount_amount=:d,net_amount=:n,updated_at=now()
            WHERE id=:id AND school_id=:sid"""), {"g": g, "p": pct, "d": discount, "n": net, "id": r["id"], "sid": school_id})
        out["updated"] += 1
    from edusync.adapters.postgres_financial_decisions import PostgresFinancialDecisionsRepository
    PostgresFinancialDecisionsRepository(conn).recalculate(school_id, enrollment_id)
    return out


def grant(conn, school_id: UUID, student_id: UUID, kind: str, reason: str) -> dict[str, Any]:
    kind = (kind or "").upper()
    if kind not in KINDS:
        raise ValueError("Avantage inconnu : Famille nombreuse ou Enfant d'agent")
    repo = PostgresSchoolingRepository(conn)
    e = _enrollment(conn, school_id, student_id)
    if e["status"] != "ACTIVE":
        raise ValueError("Cet élève n'est plus actif : aucun avantage ne peut lui être attribué")
    year = UUID(str(e["academic_year_id"]))
    other = conn.execute(text("""SELECT kind FROM student_benefits WHERE school_id=:sid AND student_id=:st AND academic_year_id=:y AND active"""),
                         {"sid": school_id, "st": student_id, "y": year}).scalars().all()
    if kind in other:
        raise ValueError(f"Cet élève est déjà bénéficiaire « {KINDS[kind]} » cette année")
    if other:
        raise ValueError("Un même élève ne peut pas cumuler deux avantages : retirez d'abord l'autre")
    policy = repo.benefit_policy(school_id, year, kind)
    if policy is None:
        raise ValueError(f"La politique « {KINDS[kind]} » n'est pas activée pour cette année (Paramètres › Avantages)")
    if kind == "LARGE_FAMILY":
        family = UUID(str(e["family_id"]))
        enrolled = repo.count_family_enrolled_children(school_id, family, year)
        minimum = int(policy.get("min_children") or 0)
        if enrolled < minimum:
            raise ValueError(f"Famille nombreuse impossible : le foyer a {enrolled} enfant(s) inscrit(s), le seuil est de {minimum}. "
                             "Regroupez d'abord les frères et sœurs dans une même famille.")
        # Même règle qu'à l'inscription : la limite ne s'applique que « par tranche » (per_group).
        per = int(policy.get("free_beneficiaries") or policy.get("max_beneficiaries") or 1)
        allowed = (enrolled // minimum) * per if policy.get("per_group") and minimum > 0 else 0
        already = repo.count_benefits(school_id, year, "LARGE_FAMILY", family_id=family)
        if allowed > 0 and already + 1 > allowed:
            raise ValueError(f"Avec {enrolled} enfants inscrits, cette famille peut avoir {allowed} bénéficiaire(s) Famille nombreuse ; "
                             f"{already} déjà accordé(s) cette année")
        source = str(family)
    else:
        link = conn.execute(text("""SELECT staff_id FROM staff_student_links WHERE school_id=:sid AND student_id=:st AND active
            ORDER BY created_at LIMIT 1"""), {"sid": school_id, "st": student_id}).scalar()
        if link is None:
            raise ValueError("Enfant d'agent impossible : rattachez d'abord l'élève à son agent (Personnel › Enfants)")
        limit = int(policy.get("max_beneficiaries") or policy.get("free_beneficiaries") or 0)
        if limit > 0 and repo.count_benefits(school_id, year, "STAFF_CHILD", staff_id=UUID(str(link))) + 1 > limit:
            raise ValueError(f"Cet agent ne peut avoir que {limit} enfant(s) bénéficiaire(s) pour cette année")
        source = str(link)
    percent, codes = _policy_percent(policy), _policy_codes(policy)
    fallback = policy.get("applies_to_fee_code") or "SCOLARITE"
    benefit = repo.add_benefit(StudentBenefit(school_id=school_id, student_id=student_id, academic_year_id=year, kind=BenefitKind(kind),
                                              source_reference=source, selected_explicitly=True, configured_percent=percent,
                                              applies_to_fee_code=fallback, applies_to_fee_codes=codes, notes=" ".join(reason.split())))
    charges = _reprice(conn, school_id, UUID(str(e["id"])), percent, codes, fallback)
    return {"benefit": benefit, "kind": kind, "label": KINDS[kind], "percent": str(percent), **charges}


def end(conn, school_id: UUID, student_id: UUID, kind: str, reason: str) -> dict[str, Any]:
    kind = (kind or "").upper()
    e = _enrollment(conn, school_id, student_id)
    row = conn.execute(text("""UPDATE student_benefits SET active=false,notes=concat_ws(' · ',notes,CAST(:r AS text)),updated_at=now(),version=version+1
        WHERE school_id=:sid AND student_id=:st AND academic_year_id=:y AND kind=:k AND active
        RETURNING id,applies_to_fee_code,applies_to_fee_codes"""), {"sid": school_id, "st": student_id, "y": e["academic_year_id"], "k": kind,
                                                                  "r": "Retiré : " + " ".join(reason.split())}).mappings().first()
    if row is None:
        raise LookupError("Cet élève n'a pas cet avantage cette année")
    charges = _reprice(conn, school_id, UUID(str(e["id"])), Decimal("0"), tuple(row["applies_to_fee_codes"] or []), row["applies_to_fee_code"])
    return {"benefit_id": str(row["id"]), "kind": kind, "label": KINDS.get(kind, kind), **charges}
