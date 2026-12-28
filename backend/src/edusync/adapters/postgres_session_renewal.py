"""The sessions of the devices in PostgreSQL, and what each one relies on."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.organisation_read_model import organisation_access
from edusync.adapters.postgres_iam_sessions import PostgresIamSessionDesk
from edusync.adapters.postgres_platform_mfa import platform_mfa
from edusync.modules.iam.application.session_renewal import SessionRenewal
from edusync.modules.iam.domain.session_refusal import SessionFacts


class PostgresSessionShelf:
    def __init__(self, connection, settings):
        self.connection, self._settings = connection, settings
        self._desk = PostgresIamSessionDesk(connection)

    def open_session(self, digest):
        return self._desk.live_session({"th": digest})

    def replayed(self, digest):
        return bool(self._desk.replayed_token({"th": digest}))

    def ended_reason(self, digest):
        row = self.connection.execute(text("""SELECT revoked_reason FROM user_device_sessions
            WHERE revoked_at IS NOT NULL AND (token_hash=:th OR previous_token_hash=:th) ORDER BY revoked_at DESC LIMIT 1"""), {"th": digest}).first()
        return (row is not None), (row[0] if row else None)

    def facts(self, session):
        access_open = school_open = True
        second_factor = not session["mfa_required"] or session["mfa_verified_at"] is not None
        if session["school_id"]:
            m = self._desk.membership_state({"id": session["membership_id"], "uid": session["user_id"], "sid": session["school_id"]})
            access_open = bool(m and m["active"] and int(session["membership_version"] or 0) == int(m["version"]))
            # A suspended school gets no new token (the API would refuse it anyway).
            school_open = self._desk.school_status({"sid": session["school_id"]}) == "ACTIVE"
        elif session["organisation_id"]:
            access_open = organisation_access(self.connection).actor(session["organisation_id"], session["user_id"]) is not None
        else:
            access_open = bool(self._desk.is_platform_admin_role({"uid": session["user_id"]})) and not self._suspended(session["user_id"])
            # Option B: a platform session opened without the second factor (before the policy, or by any bypass) is never renewed.
            second_factor = session["mfa_verified_at"] is not None or not platform_mfa(self.connection, self._settings).mfa_needed(session["user_id"])
        return SessionFacts(account_active=bool(session["active"]), account_unchanged=int(session["user_version"]) == int(session["current_user_version"]),
                            access_open=access_open, school_open=school_open, second_factor_passed=second_factor)

    def _suspended(self, user_id) -> bool:
        return bool(self.connection.execute(text("SELECT 1 FROM platform_account_status WHERE user_id=:u AND status='SUSPENDED'"), {"u": str(user_id)}).first())


def session_renewal(connection, settings) -> SessionRenewal:
    return SessionRenewal(PostgresSessionShelf(connection, settings))
