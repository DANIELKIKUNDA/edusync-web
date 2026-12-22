"""Write side of platform_team (lifted from the routes, architecture of 20/12/2026)."""
from __future__ import annotations

import base64
import json
import secrets
from uuid import UUID
from edusync.adapters.postgres_platform_team import PostgresPlatformTeamDesk
from edusync.adapters.postgres_repositories import PostgresAuditRepository
from edusync.bootstrap.dependencies import platform_permissions
from edusync.modules.audit.domain.audit import AuditRecord
from edusync.shared.application.context import ActorContext
from edusync.shared.infrastructure.security import hash_password, new_temporary_password
from edusync.shared.application.errors import NotFound, Refused


TEAM_CAP = "platform.collaborators.manage"

MANAGER_ROLE = "MANAGER_SYSTEME"

def _audit(c, actor: ActorContext, action: str, entity_type: str, entity_id, *, reason: str | None = None,
           old: dict | None = None, new: dict | None = None, key: str | None = None) -> None:
    PostgresAuditRepository(c).append(AuditRecord(
        action=action, entity_type=entity_type, entity_id=entity_id, actor_user_id=actor.user_id, school_id=None,
        source=actor.source, reason=reason, old_data=old, new_data=new, correlation_id=actor.correlation_id,
        idempotency_key=key))

def _replayed(c, actor: ActorContext, key: str, action: str):
    """Same Idempotency-Key from the same actor for the same action: return the first result (lost response, double click)."""
    row = PostgresPlatformTeamDesk(c).select_audit_events({"k": key, "a": action, "u": str(actor.user_id)})
    return row[0] if row else None

def _platform_catalog(c) -> dict[str, dict]:
    rows = PostgresPlatformTeamDesk(c).select_capability_catalog()
    return {r["code"]: dict(r) for r in rows}

def _check_capabilities(c, actor: ActorContext, caps: list[str]) -> list[str]:
    catalog = _platform_catalog(c)
    wanted = sorted(set(caps))
    unknown = [x for x in wanted if x not in catalog]
    if unknown:
        raise Refused("Capacités inconnues ou non plateforme : " + ", ".join(unknown), 422)
    reserved = [x for x in wanted if catalog[x]["reserved"]]
    if reserved:
        raise Refused("Capacités réservées, non délégables dans un rôle personnalisé : " + ", ".join(reserved), 403)
    lacking = [x for x in wanted if x not in actor.permissions]
    if lacking:
        raise Refused("Vous ne pouvez pas déléguer une capacité que vous ne détenez pas : " + ", ".join(lacking), 403)
    return wanted

def _role(c, role_id: UUID | None = None, code: str | None = None, lock: bool = False):
    row = PostgresPlatformTeamDesk(c).platform_role({"v": str(role_id) if role_id else code}, by_id=bool(role_id))
    if row and lock:
        PostgresPlatformTeamDesk(c).select_rbac_roles({"id": row["id"]})
    return dict(row) if row else None

def _guard_target(c, actor: ActorContext, user_id: UUID, *, allow_self: bool = False) -> None:
    if not allow_self and user_id == actor.user_id:
        raise Refused("Action impossible sur votre propre compte : utilisez « Sécurité et appareils », ou demandez à un autre Manager.", 403)
    target = platform_permissions(c, user_id)
    lacking = sorted(target - actor.permissions)
    if lacking:
        raise Refused("Ce compte détient des capacités que vous n’avez pas : action refusée.", 403)

def _active_managers(c, exclude_user: UUID | None = None) -> int:
    return int(PostgresPlatformTeamDesk(c).count_rbac_assignments({"m": MANAGER_ROLE, "x": str(exclude_user) if exclude_user else None}))

def _revoke_platform_sessions(c, user_id: UUID, reason: str) -> int:
    return PostgresPlatformTeamDesk(c).update_user_device_sessions({"u": str(user_id), "r": reason})

def _audit_system(c, action: str, user_id, *, old: dict | None = None, new: dict | None = None) -> None:
    PostgresAuditRepository(c).append(AuditRecord(action=action, entity_type="User", entity_id=user_id, actor_user_id=None, school_id=None,
                                                  source="SYSTEM", old_data=old, new_data=new))

def _sweep_expired_grants(c) -> int:
    """Temporary individual capabilities stop counting by themselves at valid_until (the permission query filters on
    the date: no human intervention). This idempotent sweep records the end in the audit once: the UPDATE locks each
    row, so two concurrent sweeps never write the event twice."""
    rows = PostgresPlatformTeamDesk(c).update_platform_capability_grants()
    for r in rows:
        _audit_system(c, "PLATFORM_CAPABILITY_GRANT_EXPIRED", r["user_id"],
                      old={"capability_code": r["capability_code"], "valid_until": r["valid_until"].isoformat()})
    return len(rows)

def _end_grants(c, user_id: UUID, actor: ActorContext, kind: str, reason: str) -> list[str]:
    return list(PostgresPlatformTeamDesk(c).update_platform_capability_grants_2({"u": str(user_id), "by": str(actor.user_id), "k": kind, "r": reason}))

def _active_role_codes(c, user_id: UUID) -> list[str]:
    """Codes of the active platform role assignments whose role is ACTIVE (the roles that grant something)."""
    return list(PostgresPlatformTeamDesk(c).select_rbac_assignments({"u": str(user_id)}))

def _is_member(c, user_id: UUID) -> bool:
    """Member of the platform team = at least one active platform role assignment (whatever the role status)."""
    return bool(PostgresPlatformTeamDesk(c).select_rbac_assignments_2({"u": str(user_id)}))

def _role_caps(c, codes: list[str]) -> dict[str, dict]:
    if not codes:
        return {}
    rows = PostgresPlatformTeamDesk(c).select_rbac_roles_2({"codes": codes})
    return {r["code"]: {"label": r["label"], "caps": set(r["caps"])} for r in rows}

def _rights_summary(c, user_id: UUID) -> dict:
    """Why does this account hold each capability? Every origin is listed once per capability (role or grant)."""
    catalog = _platform_catalog(c)
    roles = _role_caps(c, _active_role_codes(c, user_id))
    grants = [dict(r) for r in PostgresPlatformTeamDesk(c).select_platform_capability_grants({"u": str(user_id)})]
    origins: dict[str, list[dict]] = {}
    for code, role in sorted(roles.items(), key=lambda kv: kv[1]["label"].lower()):
        for cap in role["caps"]:
            origins.setdefault(cap, []).append({"kind": "ROLE", "code": code, "label": role["label"]})
    inherited = set(origins)
    if roles:   # without an active role, an individual grant counts for nothing (platform_permissions)
        for g in grants:
            origins.setdefault(g["capability_code"], []).append({"kind": "GRANT", "granted_by": g["granted_by"], "granted_at": g["created_at"],
                                                                 "valid_until": g["valid_until"], "reason": g["reason"]})
    items = [{"code": code, "label": catalog.get(code, {}).get("label", code), "group_name": catalog.get(code, {}).get("group_name", "Autres"),
              "risk": catalog.get(code, {}).get("risk"), "origins": src} for code, src in sorted(origins.items())]
    supplementary = sorted({g["capability_code"] for g in grants} - inherited) if roles else []
    return {"capabilities": items, "inherited_count": len(inherited), "supplementary_count": len(supplementary),
            "effective_count": len(origins), "grants": grants,
            "non_delegable": [{"code": k, "label": v["label"], "group_name": v["group_name"], "reason": v["reserved_reason"]}
                              for k, v in catalog.items() if v["reserved"]]}

def _user_roles(c, user_id: UUID) -> list[dict]:
    return [dict(r) for r in PostgresPlatformTeamDesk(c).select_rbac_assignments_5({"u": str(user_id)})]

_PENDING = """(coalesce(u.must_change_password,false) OR EXISTS (SELECT 1 FROM account_tokens pt WHERE pt.user_id=u.id
               AND pt.purpose='INVITATION' AND pt.school_id IS NULL AND pt.used_at IS NULL AND pt.revoked_at IS NULL AND pt.expires_at>now()))"""

def _cursor_in(cursor: str | None) -> dict | None:
    if not cursor:
        return None
    try:
        k1, kid = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(k1, str):
            raise ValueError
        return {"k1": k1, "kid": str(UUID(str(kid)))}
    except Exception as exc:  # noqa: BLE001 — forged or stale cursor
        raise Refused("Curseur de pagination invalide", 422) from exc

def _assignable_roles(c, actor: ActorContext, codes: list[str]) -> list[dict]:
    roles = []
    for code in sorted(set(x.strip().upper() for x in codes)):
        role = _role(c, code=code)
        if not role or role["status"] != "ACTIVE":
            raise Refused(f"Rôle plateforme actif introuvable : {code}", 422)
        if set(role["capabilities"]) - actor.permissions:
            raise Refused(f"Vous ne pouvez pas attribuer le rôle {role['label']} : il contient des capacités que vous n’avez pas.", 403)
        roles.append(role)
    return roles

def _attach_roles(c, actor: ActorContext, user_id, roles: list[dict], reason: str) -> None:
    for role in roles:
        existing = PostgresPlatformTeamDesk(c).select_rbac_assignments_6({"u": str(user_id), "r": role["id"]})
        if existing and existing["active"]:
            continue
        if existing:
            PostgresPlatformTeamDesk(c).update_rbac_assignments({"id": existing["id"], "by": str(actor.user_id), "reason": reason})
        else:
            aid = PostgresPlatformTeamDesk(c).insert_rbac_assignments({"u": str(user_id), "r": role["id"], "by": str(actor.user_id), "reason": reason})
            PostgresPlatformTeamDesk(c).insert_rbac_assignment_scopes({"id": aid})
    PostgresPlatformTeamDesk(c).update_users({"u": str(user_id)})
    PostgresPlatformTeamDesk(c).insert_platform_account_status({"u": str(user_id), "r": reason, "by": str(actor.user_id)})


def team_create_role(c, *, actor, body, code, key):
    prior = _replayed(c, actor, key, "PLATFORM_ROLE_CREATED")
    if prior:
        return prior
    caps = _check_capabilities(c, actor, body.capabilities)
    if _role(c, code=code):
        raise Refused("Un rôle plateforme porte déjà ce code.", 409)
    rid = PostgresPlatformTeamDesk(c).insert_rbac_roles({"c": code, "l": body.label.strip(), "d": body.description.strip(), "u": str(actor.user_id)})
    for cap in caps:
        PostgresPlatformTeamDesk(c).insert_rbac_role_capabilities({"r": rid, "c": cap})
    result = {"id": str(rid), "code": code, "status": "DRAFT", "capabilities": caps, "version": 1}
    _audit(c, actor, "PLATFORM_ROLE_CREATED", "PlatformRole", rid, new=result, key=key)
    return result


def team_update_role(c, *, actor, body, key, role_id):
    role = _role(c, role_id=role_id, lock=True)
    if not role:
        raise NotFound("Rôle introuvable")
    if role["kind"] != "PLATFORM_CUSTOM":
        raise Refused("Les rôles standard ne se modifient pas ici : ils relèvent d’une décision du propriétaire.", 403)
    if role["status"] == "ARCHIVED":
        raise Refused("Rôle archivé : clonez-le pour en créer une nouvelle version.", 409)
    if int(role["version"]) != body.version:
        raise Refused("Ce rôle a été modifié entre-temps ; rechargez-le.", 409)
    caps = _check_capabilities(c, actor, body.capabilities)
    members = int(PostgresPlatformTeamDesk(c).count_rbac_assignments_2({"r": str(role_id)}))
    if role["status"] == "ACTIVE" and len((body.reason or "").strip()) < 5:
        raise Refused("Motif obligatoire (5 caractères minimum) : ce rôle actif est attribué.", 422)
    PostgresPlatformTeamDesk(c).update_rbac_roles({"l": body.label.strip(), "d": body.description.strip(), "id": str(role_id)})
    PostgresPlatformTeamDesk(c).delete_rbac_role_capabilities({"id": str(role_id)})
    for cap in caps:
        PostgresPlatformTeamDesk(c).insert_rbac_role_capabilities({"r": str(role_id), "c": cap})
    new = {"label": body.label.strip(), "description": body.description.strip(), "capabilities": caps, "version": int(role["version"]) + 1,
           "added": sorted(set(caps) - set(role["capabilities"])), "removed": sorted(set(role["capabilities"]) - set(caps)),
           "members_affected": members}
    _audit(c, actor, "PLATFORM_ROLE_UPDATED", "PlatformRole", role_id, reason=(body.reason or "").strip() or None,
           old={"label": role["label"], "description": role["description"], "capabilities": list(role["capabilities"]),
                "version": int(role["version"])}, new=new, key=key)
    return new


def set_role_status(c, *, action, actor, body, key, role_id, target):
    role = _role(c, role_id=role_id, lock=True)
    if not role:
        raise NotFound("Rôle introuvable")
    if role["kind"] != "PLATFORM_CUSTOM":
        raise Refused("Le statut des rôles standard relève d’une décision du propriétaire.", 403)
    if role["status"] == target:
        return {"id": str(role_id), "status": target, "unchanged": True}
    if target == "ACTIVE":
        if role["status"] != "DRAFT":
            raise Refused("Seul un brouillon peut être activé.", 409)
        if not role["capabilities"]:
            raise Refused("Un rôle sans capacité ne peut pas être activé.", 409)
        _check_capabilities(c, actor, list(role["capabilities"]))
    affected = 0
    if target == "ARCHIVED":
        affected = int(PostgresPlatformTeamDesk(c).count_rbac_assignments_3({"r": str(role_id)}))
    PostgresPlatformTeamDesk(c).update_rbac_roles_2({"s": target, "id": str(role_id)})
    if target == "ARCHIVED":
        for uid in PostgresPlatformTeamDesk(c).select_rbac_assignments_4({"r": str(role_id)}):
            if not _active_role_codes(c, uid):
                _end_grants(c, uid, actor, "ACCESS_REMOVED", body.reason)
    _audit(c, actor, action, "PlatformRole", role_id, reason=body.reason, old={"status": role["status"]},
           new={"status": target, "users_losing_role": affected}, key=key)
    return {"id": str(role_id), "status": target, "users_losing_role": affected}


def team_clone_role(c, *, actor, body, code, key, role_id):
    prior = _replayed(c, actor, key, "PLATFORM_ROLE_CLONED")
    if prior:
        return prior
    src = _role(c, role_id=role_id)
    if not src:
        raise NotFound("Rôle introuvable")
    # Cloning a standard role is allowed (starting point) but reserved capabilities never travel.
    reserved = set(PostgresPlatformTeamDesk(c).select_platform_reserved_capabilities())
    caps = _check_capabilities(c, actor, [x for x in src["capabilities"] if x not in reserved])
    rid = PostgresPlatformTeamDesk(c).insert_rbac_roles_2({"c": code, "l": body.label.strip(), "d": src["description"], "u": str(actor.user_id), "src": str(role_id)})
    for cap in caps:
        PostgresPlatformTeamDesk(c).insert_rbac_role_capabilities({"r": rid, "c": cap})
    result = {"id": str(rid), "code": code, "status": "DRAFT", "capabilities": caps, "cloned_from": src["code"], "version": 1}
    _audit(c, actor, "PLATFORM_ROLE_CLONED", "PlatformRole", rid, new=result, key=key)
    return result


def team_create_user(c, *, account_links, actor, body, email, invite, issued, key, services):
    prior = _replayed(c, actor, key, "PLATFORM_USER_CREATED")
    if prior:
        return prior
    roles = _assignable_roles(c, actor, body.role_codes)
    if PostgresPlatformTeamDesk(c).select_users_2({"e": email}):
        raise Refused("Un compte EduSync existe déjà avec cette adresse : ajoutez-le comme « Utilisateur existant ».", 409)
    # invitation: an unusable random password until the person chooses one through the single-use link
    secret = secrets.token_urlsafe(32) if invite else new_temporary_password()
    uid = PostgresPlatformTeamDesk(c).insert_users({"e": email, "n": body.full_name.strip(), "p": hash_password(secret), "mcp": not invite})
    _attach_roles(c, actor, uid, roles, body.reason)
    if invite:
        raw = account_links.issue(c, services.settings, user_id=uid, purpose=account_links.INVITATION, created_by=actor.user_id)
        account_links.send_link_email(c, services.settings, user_id=uid, email=email, full_name=body.full_name.strip(),
                                      purpose=account_links.INVITATION, raw=raw, created_by=actor.user_id)
    else:
        issued["temporary_password"] = secret
    result = {"id": str(uid), "email": email, "full_name": body.full_name.strip(), "roles": [r["code"] for r in roles],
              "delivery": body.delivery, "origin": "NEW_IDENTITY"}
    _audit(c, actor, "PLATFORM_USER_CREATED", "User", uid, reason=body.reason, new=result, key=key)
    return {**result, "temporary_password": issued.get("temporary_password")}


def team_add_existing(c, *, actor, body, key, user_id):
    prior = _replayed(c, actor, key, "PLATFORM_MEMBER_ADDED")
    if prior:
        return prior
    user = PostgresPlatformTeamDesk(c).select_users_3({"u": str(user_id)})
    if not user:
        raise NotFound("Compte introuvable")
    if user_id == actor.user_id:
        raise Refused("Action impossible sur votre propre compte.", 403)
    if not user["active"]:
        raise Refused("Ce compte est désactivé : il ne peut pas recevoir d’accès plateforme.", 409)
    if _is_member(c, user_id):
        raise Refused("Ce compte est déjà membre de l’équipe plateforme : modifiez ses rôles depuis sa fiche.", 409)
    roles = _assignable_roles(c, actor, body.role_codes)
    _attach_roles(c, actor, user_id, roles, body.reason)
    schools = int(PostgresPlatformTeamDesk(c).count_school_memberships_2({"u": str(user_id)}))
    result = {"id": str(user_id), "email": user["email"], "full_name": user["full_name"], "roles": [r["code"] for r in roles],
              "origin": "EXISTING_ACCOUNT", "school_memberships_kept": schools}
    _audit(c, actor, "PLATFORM_MEMBER_ADDED", "User", user_id, reason=body.reason, new=result, key=key)
    return result


def team_remove_access(c, *, actor, body, key, user_id):
    prior = _replayed(c, actor, key, "PLATFORM_ACCESS_REVOKED")
    if prior:
        return prior
    # Serialise Manager changes (first, before any row lock): two concurrent removals never leave zero active Manager.
    PostgresPlatformTeamDesk(c).select_team_remove_access()
    PostgresPlatformTeamDesk(c).select_users_4({"u": str(user_id)})
    _guard_target(c, actor, user_id)
    if not _is_member(c, user_id):
        raise NotFound("Ce compte n’a pas d’accès plateforme.")
    if MANAGER_ROLE in _active_role_codes(c, user_id) and _active_managers(c, exclude_user=user_id) == 0:
        raise Refused("Impossible : ce compte est le dernier Manager système actif.", 409)
    roles = list(PostgresPlatformTeamDesk(c).update_rbac_assignments_2({"u": str(user_id), "r": body.reason}))
    grants = _end_grants(c, user_id, actor, "ACCESS_REMOVED", body.reason)
    PostgresPlatformTeamDesk(c).update_users_2({"u": str(user_id)})
    sessions = _revoke_platform_sessions(c, user_id, "PLATFORM_ACCESS_REVOKED")
    invitations = PostgresPlatformTeamDesk(c).update_account_tokens({"u": str(user_id)})
    schools = int(PostgresPlatformTeamDesk(c).count_school_memberships_2({"u": str(user_id)}))
    result = {"user_id": str(user_id), "roles_ended": sorted(roles), "capabilities_ended": sorted(grants), "sessions_revoked": sessions,
              "invitations_revoked": invitations, "school_memberships_kept": schools}
    _audit(c, actor, "PLATFORM_ACCESS_REVOKED", "User", user_id, reason=body.reason,
           old={"roles": sorted(roles), "capabilities": sorted(grants)}, new=result, key=key)
    return result


def team_resend_invitation(c, *, account_links, actor, body, key, services, user_id):
    prior = _replayed(c, actor, key, "PLATFORM_INVITATION_RESENT")
    if prior:
        return prior
    user = PostgresPlatformTeamDesk(c).select_users_3({"u": str(user_id)})
    if not user or not _is_member(c, user_id):
        raise NotFound("Ce compte n’appartient pas à l’équipe plateforme")
    _guard_target(c, actor, user_id)
    state = PostgresPlatformTeamDesk(c).select_team_resend_invitation({"u": str(user_id)})
    if state not in ("PENDING", "EXPIRED") or not user["active"]:
        raise Refused("Aucune invitation en attente pour ce compte.", 409)
    raw = account_links.issue(c, services.settings, user_id=user_id, purpose=account_links.INVITATION, created_by=actor.user_id)
    account_links.send_link_email(c, services.settings, user_id=user_id, email=user["email"], full_name=user["full_name"],
                                  purpose=account_links.INVITATION, raw=raw, created_by=actor.user_id)
    result = {"user_id": str(user_id), "previous_state": state, "resent": True}
    _audit(c, actor, "PLATFORM_INVITATION_RESENT", "User", user_id, reason=body.reason, new=result, key=key)
    return result


def team_grant_capability(c, *, actor, body, code, key, until, user_id):
    prior = _replayed(c, actor, key, "PLATFORM_CAPABILITY_GRANTED")
    if prior:
        return prior
    _sweep_expired_grants(c)
    PostgresPlatformTeamDesk(c).select_users_4({"u": str(user_id)})
    _guard_target(c, actor, user_id)
    if not _active_role_codes(c, user_id):
        raise Refused("Une capacité supplémentaire complète un rôle plateforme : attribuez d’abord un rôle actif.", 409)
    if PostgresPlatformTeamDesk(c).select_users_5({"u": str(user_id)}):
        raise Refused("Compte suspendu ou désactivé : réactivez-le d’abord.", 409)
    _check_capabilities(c, actor, [code])   # unknown / reserved (non-delegable) / not held by the actor → refused
    before = platform_permissions(c, user_id)
    if code in before:
        raise Refused("Ce compte détient déjà cette capacité (par un rôle ou une attribution individuelle).", 409)
    PostgresPlatformTeamDesk(c).insert_platform_capability_grants({"u": str(user_id), "c": code, "until": until, "by": str(actor.user_id), "r": body.reason.strip()})
    after = platform_permissions(c, user_id)
    result = {"user_id": str(user_id), "capability_code": code, "valid_until": until.isoformat() if until else None,
              "effective_before": len(before), "effective_after": len(after), "added": sorted(after - before)}
    _audit(c, actor, "PLATFORM_CAPABILITY_GRANTED", "User", user_id, reason=body.reason, new=result, key=key)
    return result


def team_revoke_capability(c, *, actor, body, capability_code, key, user_id):
    prior = _replayed(c, actor, key, "PLATFORM_CAPABILITY_REVOKED")
    if prior:
        return prior
    PostgresPlatformTeamDesk(c).select_users_4({"u": str(user_id)})
    _guard_target(c, actor, user_id)
    before = platform_permissions(c, user_id)
    n = PostgresPlatformTeamDesk(c).update_platform_capability_grants_3({"u": str(user_id), "c": capability_code, "by": str(actor.user_id), "r": body.reason.strip()})
    if not n:
        raise NotFound("Aucune capacité supplémentaire active de ce type pour ce compte.")
    after = platform_permissions(c, user_id)
    result = {"user_id": str(user_id), "capability_code": capability_code, "effective_before": len(before),
              "effective_after": len(after), "removed": sorted(before - after)}
    _audit(c, actor, "PLATFORM_CAPABILITY_REVOKED", "User", user_id, reason=body.reason, new=result, key=key)
    return result


def team_assign_role(c, *, actor, body, key, user_id):
    prior = _replayed(c, actor, key, "PLATFORM_ROLE_ASSIGNED")
    if prior:
        return prior
    PostgresPlatformTeamDesk(c).select_users_4({"u": str(user_id)})
    _guard_target(c, actor, user_id)
    role = _role(c, code=body.role_code.strip().upper())
    if not role or role["status"] != "ACTIVE":
        raise NotFound("Rôle plateforme actif introuvable")
    if set(role["capabilities"]) - actor.permissions:
        raise Refused("Vous ne pouvez pas attribuer un rôle contenant des capacités que vous n’avez pas.", 403)
    if not PostgresPlatformTeamDesk(c).select_users_7({"u": str(user_id)}):
        raise NotFound("Compte actif introuvable")
    existing = PostgresPlatformTeamDesk(c).select_rbac_assignments_7({"u": str(user_id), "r": role["id"]})
    if existing and existing["active"]:
        return {"user_id": str(user_id), "role_code": role["code"], "status": "already_assigned"}
    before = platform_permissions(c, user_id)
    if existing:
        PostgresPlatformTeamDesk(c).update_rbac_assignments({"id": existing["id"], "by": str(actor.user_id), "reason": body.reason})
    else:
        aid = PostgresPlatformTeamDesk(c).insert_rbac_assignments({"u": str(user_id), "r": role["id"], "by": str(actor.user_id), "reason": body.reason})
        PostgresPlatformTeamDesk(c).insert_rbac_assignment_scopes({"id": aid})
    PostgresPlatformTeamDesk(c).update_users({"u": str(user_id)})
    after = platform_permissions(c, user_id)
    result = {"user_id": str(user_id), "role_code": role["code"], "status": "assigned", "effective_before": len(before),
              "effective_after": len(after), "added": sorted(after - before)}
    _audit(c, actor, "PLATFORM_ROLE_ASSIGNED", "User", user_id, reason=body.reason, new=result, key=key)
    return result


def team_revoke_role(c, *, actor, body, code, key, user_id):
    prior = _replayed(c, actor, key, "PLATFORM_ROLE_REVOKED")
    if prior:
        return prior
    if code == MANAGER_ROLE:
        # Serialise Manager changes so two concurrent revocations cannot remove the last Manager. The lock is taken
        # before any row lock: every Manager-affecting mutation takes the locks in the same order (no deadlock).
        PostgresPlatformTeamDesk(c).select_team_remove_access()
    PostgresPlatformTeamDesk(c).select_users_4({"u": str(user_id)})
    _guard_target(c, actor, user_id)
    if code == MANAGER_ROLE:
        if _active_managers(c, exclude_user=user_id) == 0:
            raise Refused("Impossible : ce compte est le dernier Manager système actif.", 409)
    a = PostgresPlatformTeamDesk(c).select_rbac_assignments_8({"u": str(user_id), "c": code})
    if not a:
        raise NotFound("Attribution active introuvable")
    PostgresPlatformTeamDesk(c).update_rbac_assignments_3({"id": a[0], "r": body.reason})
    ended: list[str] = []
    if not _active_role_codes(c, user_id):
        # no active role left: individual capabilities end too (they never survive their role, nor revive later)
        ended = _end_grants(c, user_id, actor, "ACCESS_REMOVED", body.reason)
    remaining = platform_permissions(c, user_id)
    revoked = 0
    if not remaining:
        PostgresPlatformTeamDesk(c).update_users_2({"u": str(user_id)})
        revoked = _revoke_platform_sessions(c, user_id, "PLATFORM_ROLE_REVOKED")
    result = {"user_id": str(user_id), "role_code": code, "status": "revoked", "sessions_revoked": revoked,
              "remaining_capabilities": len(remaining), "capabilities_ended": ended}
    _audit(c, actor, "PLATFORM_ROLE_REVOKED", "User", user_id, reason=body.reason, old={"role_code": code}, new=result, key=key)
    return result


def set_status(c, *, actor, body, key, target, user_id):
    if target == "SUSPENDED":
        PostgresPlatformTeamDesk(c).select_team_remove_access()  # first, before any row lock (same order everywhere)
    PostgresPlatformTeamDesk(c).select_users_4({"u": str(user_id)})
    _guard_target(c, actor, user_id)
    if not _user_roles(c, user_id):
        raise NotFound("Ce compte n’appartient pas à l’équipe plateforme")
    current = PostgresPlatformTeamDesk(c).select_platform_account_status({"u": str(user_id)}) or "ACTIVE"
    if current == target:
        return {"user_id": str(user_id), "platform_status": target, "unchanged": True}
    if target == "SUSPENDED":
        is_manager = PostgresPlatformTeamDesk(c).select_rbac_assignments_9({"u": str(user_id), "m": MANAGER_ROLE})
        if is_manager and _active_managers(c, exclude_user=user_id) == 0:
            raise Refused("Impossible : ce compte est le dernier Manager système actif.", 409)
    PostgresPlatformTeamDesk(c).insert_platform_account_status_2({"u": str(user_id), "s": target, "r": body.reason, "by": str(actor.user_id)})
    revoked = _revoke_platform_sessions(c, user_id, "PLATFORM_ACCOUNT_SUSPENDED") if target == "SUSPENDED" else 0
    _audit(c, actor, "PLATFORM_USER_SUSPENDED" if target == "SUSPENDED" else "PLATFORM_USER_REACTIVATED", "User", user_id,
           reason=body.reason, old={"platform_status": current}, new={"platform_status": target, "sessions_revoked": revoked}, key=key)
    return {"user_id": str(user_id), "platform_status": target, "sessions_revoked": revoked}


def team_revoke_user_session(c, *, actor, body, key, session_id, user_id):
    _guard_target(c, actor, user_id)
    n = PostgresPlatformTeamDesk(c).update_user_device_sessions_2({"s": str(session_id), "u": str(user_id)})
    if not n:
        raise NotFound("Session active introuvable pour ce compte")
    _audit(c, actor, "PLATFORM_USER_SESSION_REVOKED", "User", user_id, reason=body.reason, new={"session_id": str(session_id)}, key=key)


def team_revoke_user_sessions(c, *, actor, body, key, user_id):
    _guard_target(c, actor, user_id)
    n = _revoke_platform_sessions(c, user_id, "PLATFORM_ADMIN_REVOKED")
    _audit(c, actor, "PLATFORM_USER_SESSIONS_REVOKED", "User", user_id, reason=body.reason, new={"sessions_revoked": n}, key=key)
    return n
