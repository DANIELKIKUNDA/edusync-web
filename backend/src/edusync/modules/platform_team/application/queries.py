"""Read side of platform_team (lifted from the routes, architecture of 20/12/2026)."""
from __future__ import annotations

from edusync.adapters.postgres_platform_team import PostgresPlatformTeamDesk
from edusync.bootstrap.dependencies import platform_permissions
from edusync.modules.iam.application import platform_mfa
from edusync.shared.application.errors import NotFound, Refused
from edusync.modules.platform_team.application.commands import TEAM_CAP, _PENDING, _active_managers, _cursor_in, _platform_catalog, _rights_summary, _sweep_expired_grants, _user_roles


def team_me(c, *, actor):
    user = PostgresPlatformTeamDesk(c).select_users({"u": str(actor.user_id)})
    roles = PostgresPlatformTeamDesk(c).select_rbac_assignments_3({"u": str(actor.user_id)})
    # Owner decision 2026-10-13: keep at least two active Managers so a lost access can always be recovered
    # from the console (the operator script stays exceptional). The team governors see the count.
    managers = _active_managers(c) if TEAM_CAP in actor.permissions else None
    avatar = PostgresPlatformTeamDesk(c).select_user_avatars({"u": str(actor.user_id)})
    return avatar, managers, roles, user


def team_capabilities(c):
    catalog = _platform_catalog(c)
    return catalog


def team_roles(c):
    rows = PostgresPlatformTeamDesk(c).select_rbac_roles_3()
    return rows


def team_users(c, *, cursor, limit, params, where):
    _sweep_expired_grants(c)
    total = int(PostgresPlatformTeamDesk(c).count_users(params, where=where))
    key = _cursor_in(cursor)
    page_where = list(where)
    if key:
        page_where.append("(lower(u.full_name), u.id) > (CAST(:k1 AS text), CAST(:kid AS uuid))")
        params |= key
    rows = [dict(r) for r in PostgresPlatformTeamDesk(c).page_team_users(params | {"lim": limit + 1}, where=" AND ".join(page_where),
                                                                          pending=_PENDING)]
    managers = _active_managers(c)
    return managers, rows, total


def team_candidates(c, *, params, where):
    rows = PostgresPlatformTeamDesk(c).count_school_memberships(params, where=where)
    return rows


def team_user_detail(c, *, user_id):
    user = PostgresPlatformTeamDesk(c).select_users_6({"u": str(user_id)})
    if not user:
        raise NotFound("Compte introuvable")
    roles = _user_roles(c, user_id)
    if not roles:
        raise NotFound("Ce compte n’appartient pas à l’équipe plateforme")
    _sweep_expired_grants(c)
    perms = sorted(platform_permissions(c, user_id))
    rights = _rights_summary(c, user_id)
    extra = PostgresPlatformTeamDesk(c).count_user_device_sessions({"u": str(user_id)})
    changed = PostgresPlatformTeamDesk(c).select_audit_events_2({"u": str(user_id)})
    sessions = [dict(r) for r in PostgresPlatformTeamDesk(c).select_user_device_sessions({"u": str(user_id)})]
    audit = [dict(r) for r in PostgresPlatformTeamDesk(c).select_audit_events_3({"u": str(user_id)})]
    mfa = platform_mfa.status(c, user_id)
    return audit, changed, extra, mfa, perms, rights, roles, sessions, user
