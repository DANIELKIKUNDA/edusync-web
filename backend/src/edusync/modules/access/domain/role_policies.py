"""School role policies and separation of duties (owner decisions 2026-10-23, migration 0085).

A school adjusts a STANDARD role without copying it: `standard role + school GRANT − school REVOKE`. The standard
role keeps its identity (dashboard, statistics, support) and keeps receiving the platform's baseline updates.

Separation of duties is a set of constraints, each with an effect ALLOW < WARN < REQUIRE_APPROVAL < BLOCK:
  * SELF_ELEVATION (BLOCK, not overridable): nobody adjusts a role they hold, assigns themselves, or approves a request
    they made or that elevates their own rights;
  * GOVERNANCE_GRANT (REQUIRE_APPROVAL by default): adding an access.* capability to a role needs a second manager;
  * PAIR rules (WARN by default): a change that makes one person hold both capabilities of a sensitive pair.
A school may change the effect of an overridable rule (audited). WARN needs an explicit acknowledgement;
REQUIRE_APPROVAL creates a change request decided by another access manager.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from edusync.shared.domain.errors import RuleViolation

SEVERITY = ["ALLOW", "WARN", "REQUIRE_APPROVAL", "BLOCK"]
MANAGER_CAPABILITY = "access.roles.manage"
_REFUSALS = {"BLOCK": ("SOD_BLOCKED", "Refusé : séparation des tâches"), "WARN": ("SOD_WARNING", "À confirmer : séparation des tâches"),
             "REQUIRE_APPROVAL": ("SOD_APPROVAL_REQUIRED", "Approbation requise")}

Catalog = Mapping[str, Mapping[str, Any]]
Policies = Sequence[Mapping[str, Any]]


def worst(effects: Iterable[str]) -> str:
    return max(effects, key=SEVERITY.index, default="ALLOW")


def _aliases(cat: Catalog, codes: Collection[str]) -> set[str]:
    return {c for c, k in cat.items() if k["alias_of"] in codes}


def _active(cat: Catalog, codes: Iterable[str]) -> list[str]:
    return sorted(c for c in codes if cat.get(c, {}).get("lifecycle") == "ACTIVE")


def effective(baseline: Collection[str], policies: Policies, cat: Catalog) -> set[str]:
    """Capabilities a standard role carries in this school (baseline − REVOKE + GRANT; aliases not expanded)."""
    caps = set(baseline)
    for p in policies:
        if p["effect"] == "REVOKE":
            caps -= {p["capability_code"]} | _aliases(cat, {p["capability_code"]})
        else:
            caps.add(p["capability_code"])
    return caps


def with_effect(rule: Mapping[str, Any]) -> dict[str, Any]:
    """The school's own effect wins, only on a rule it may change."""
    overridden = rule["school_overridable"] and rule["override_effect"]
    return {**rule, "effect": rule["override_effect"] if overridden else rule["default_effect"]}


def judge(rules: Sequence[Mapping[str, Any]], *, added: Collection[str], held_before: Iterable[Collection[str]], concerned: int, self_hit: str | None, kind: str,
          approving: bool = False) -> dict[str, Any]:
    """Constraints raised by a change that ADDS `added` capabilities to people who hold `held_before`.
    kind: 'ROLE_POLICY' (role adjusted for the whole school) or 'ROLE_ASSIGNMENT' (one member)."""
    held = [set(h) for h in held_before]
    hits: list[dict[str, Any]] = []

    def hit(rule, effect, detail):
        hits.append({"rule": rule["code"], "label": rule["label"], "effect": effect, "detail": detail})

    if self_hit:
        hit(next(r for r in rules if r["code"] == "SELF_ELEVATION"), "BLOCK", self_hit)
    for rule in rules:
        if rule["effect"] == "ALLOW":
            continue
        if rule["kind"] == "CAPABILITY_GRANT" and kind == "ROLE_POLICY" and not approving:
            matched = sorted(c for c in added if rule["match_prefix"] and c.startswith(rule["match_prefix"]))
            if matched:
                hit(rule, rule["effect"], "Capacités ajoutées : " + ", ".join(matched))
        elif rule["kind"] == "PAIR":
            pair = set(rule["capabilities"])
            if any(pair <= before | set(added) and not pair <= before for before in held):
                hit(rule, rule["effect"], f"{concerned} personne(s) concernée(s)" if kind == "ROLE_POLICY" else "Cette personne")
    return {"effect": worst(h["effect"] for h in hits), "rules": hits}


def plan(role: Mapping[str, Any], *, desired: Collection[str], baseline: Collection[str], locked: Collection[str], current: Policies, cat: Catalog) -> dict[str, Any]:
    """Policies needed so that `role` carries `desired` (ACTIVE capabilities). Hidden baseline capabilities (PLANNED,
    DEPRECATED, ALIAS) are untouched: they are not in the editor and protect nothing (or follow their canonical)."""
    if role["kind"] != "SCHOOL_STANDARD":
        raise RuleViolation("Seul un rôle standard s’ajuste par politique d’école ; un rôle propre à l’école se modifie directement", 409)
    base, desired = set(baseline), set(desired)
    unknown = sorted(c for c in desired if c not in cat or cat[c]["lifecycle"] != "ACTIVE" or not (cat[c]["school_adjustable"] or c in base))
    if unknown:
        raise RuleViolation("Capacités non ajustables par une école : " + ", ".join(unknown[:5]), 422)
    grants, revokes = desired - base, set(_active(cat, base)) - desired
    blocked = sorted(revokes & set(locked))
    if blocked:
        raise RuleViolation("Refusé : ces capacités forment le socle protégé de ce rôle : " + ", ".join(blocked[:5]), 409)
    have = {(p["capability_code"], p["effect"]): p for p in current}
    target = {(c, "GRANT") for c in grants} | {(c, "REVOKE") for c in revokes}
    now, then = effective(base, current, cat), (base - revokes - _aliases(cat, revokes)) | grants
    return {"create": sorted(target - set(have)), "withdraw": [have[k] for k in sorted(set(have) - target)], "added": _active(cat, then - now),
            "removed": _active(cat, now - then), "grants": sorted(grants), "revokes": sorted(revokes)}


def check_managers(left: int) -> None:
    if left == 0:
        raise RuleViolation("Refusé : l'école doit garder au moins un gestionnaire des accès", 409)


class DutiesConflict(Exception):
    """The change is stopped by the separation of duties: blocked, to acknowledge, or to be approved by someone else."""
    def __init__(self, verdict: Mapping[str, Any]):
        self.code, words = _REFUSALS[verdict["effect"]]
        self.message = words + " — " + "; ".join(h["label"] for h in verdict["rules"])
        self.rules = verdict["rules"]
        super().__init__(self.message)
