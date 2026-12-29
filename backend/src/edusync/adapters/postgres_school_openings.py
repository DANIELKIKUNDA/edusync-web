"""The requests for a school on PostgreSQL, writing side (platform role only)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.postgres_account_links import account_links, email_available
from edusync.adapters.postgres_messaging import messages
from edusync.adapters.postgres_platform_console import PostgresPlatformConsoleDesk
from edusync.adapters.postgres_platform_health_alerts import PostgresOnCallDirectory
from edusync.adapters.postgres_repositories import (
    PostgresAuditRepository, PostgresMembershipRepository, PostgresOutboxRepository, PostgresSchoolRepository, PostgresUserRepository,
)
from edusync.adapters.postgres_school_modules import PostgresSchoolModules
from edusync.adapters.postgres_schools_directory import PostgresSchoolCodes
from edusync.adapters.postgres_trials import begin_trial
from edusync.modules.communications.domain.outbound import Message, Recipient
from edusync.modules.iam.domain.account_links import INVITATION
from edusync.modules.platform.application.queries import next_school_code
from edusync.modules.platform.application.use_cases import BootstrapSchoolAdmin, BootstrapSchoolAdminCommand, CreateSchool, CreateSchoolCommand
from edusync.modules.school_modules.application.service import GiveModules
from edusync.modules.school_openings.application.commands import AskHandler, DecisionHandler
from edusync.modules.school_openings.domain.opening import DESK, Opening, Wish
from edusync.modules.school_openings.ports.openings import Founded
from edusync.shared.infrastructure.realtime import note_inbox_changed
from edusync.shared.infrastructure.security import hash_password, new_temporary_password

_WISH = ("school_name", "province", "city", "person_name", "person_function", "phone", "email", "finance", "pedagogy", "parents")
_COLUMNS = "id,reference,status,refused_reason,school_id," + ",".join(_WISH)
_LOCK = 7_202_612_280             # one request at a time: two identical ones cannot both be the first


class PostgresOpeningBook:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql, **params):
        return self.connection.execute(text(sql), params)

    @staticmethod
    def _opening(row):
        return Opening(row["reference"], Wish(**{k: row[k] for k in _WISH}), row["id"], row["status"], row["refused_reason"], row["school_id"]) if row else None

    def next_number(self):
        return int(self._run("SELECT nextval('school_opening_seq')").scalar_one())

    def waiting_count(self):
        return int(self._run("SELECT count(*) FROM school_opening_requests WHERE status='WAITING'").scalar_one())

    def same_waiting(self, wish):
        self._run("SELECT pg_advisory_xact_lock(:k)", k=_LOCK)
        return self._opening(self._run(f"""SELECT {_COLUMNS} FROM school_opening_requests
            WHERE status='WAITING' AND lower(email)=lower(:e) AND lower(school_name)=lower(:n)""", e=wish.email, n=wish.school_name).mappings().first())

    def add(self, opening):
        self._run(f"INSERT INTO school_opening_requests(id,reference,{','.join(_WISH)}) VALUES(:id,:reference,{','.join(':' + k for k in _WISH)})",
                  id=opening.id, reference=opening.reference, **{k: getattr(opening.wish, k) for k in _WISH})

    def load(self, opening_id):
        return self._opening(self._run(f"SELECT {_COLUMNS} FROM school_opening_requests WHERE id=:id FOR UPDATE", id=opening_id).mappings().first())

    def decide(self, opening, by):
        self._run("UPDATE school_opening_requests SET status=:st,refused_reason=:r,school_id=:s,decided_by=:by,decided_at=now() WHERE id=:id",
                  id=opening.id, st=opening.status, r=opening.refused_reason, s=opening.school_id, by=by)


class PostgresManagers:
    """The managers of the platform: their EduSync inbox, their phone, and their e-mail."""
    def __init__(self, connection):
        self.connection = connection

    def tell(self, title, body, key):
        people = PostgresOnCallDirectory(self.connection).managers()
        for p in people:
            self.connection.execute(text("INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path) VALUES(NULL,:u,'SYSTEM_INFO','INFO',:t,:b,:l)"),
                                    {"u": p.user_id, "t": title, "b": body, "l": DESK})
            note_inbox_changed(p.user_id, None)
        if people:
            messages(self.connection).request(None, Message("PLATFORM", ["PUSH", "EMAIL"], body, [Recipient("USER", p.ref, p.name, email=p.email, user_id=p.user_id) for p in people],
                                                            key, subject=title, template_code="SCHOOL_OPENING", link_path=DESK))


class PostgresApplicant:
    def __init__(self, connection, settings):
        self.connection, self.settings = connection, settings

    def tell(self, opening, title, body):
        if not email_available(self.settings):
            return False
        w = opening.wish
        messages(self.connection).request(None, Message("PLATFORM", ["EMAIL"], body, [Recipient("USER", opening.id, w.person_name, email=w.email)],
                                                        f"school-opening-answer:{opening.id}", subject=title, template_code="SCHOOL_OPENING_ANSWER"))
        return True


class PostgresSchoolFounder:
    """The same steps, the same rules and the same traces as a school created by hand on the platform."""
    def __init__(self, connection, settings, actor):
        self.connection, self.settings, self.actor = connection, settings, actor

    def found(self, wish):
        c = self.connection
        schools, users, audit, outbox = PostgresSchoolRepository(c), PostgresUserRepository(c), PostgresAuditRepository(c), PostgresOutboxRepository(c)
        school = CreateSchool(schools, audit, outbox).execute(self.actor, CreateSchoolCommand(
            name=wish.school_name, code=next_school_code(PostgresSchoolCodes(c)), province=wish.province, city=wish.city, contact_name=wish.person_name,
            contact_function=wish.person_function, contact_phone=wish.phone, contact_email=wish.email))
        GiveModules(PostgresSchoolModules(c)).at_creation(school.id, finance=wish.finance, pedagogy=wish.pedagogy, parents=wish.parents)
        begin_trial(c, school.id)
        existed, temporary = users.get_by_email(wish.email) is not None, new_temporary_password()
        user, membership = BootstrapSchoolAdmin(schools, users, PostgresMembershipRepository(c), audit, outbox, hash_password).execute(
            self.actor, BootstrapSchoolAdminCommand(school_id=school.id, email=wish.email, full_name=wish.person_name, password=temporary))
        invited = not existed and email_available(self.settings)
        if invited:
            PostgresPlatformConsoleDesk(c).invitation_sets_password({"u": str(user.id)})
            account_links(c, self.settings).send(INVITATION, user_id=user.id, email=wish.email, full_name=wish.person_name, school_id=school.id,
                                                 membership_id=membership.id, created_by=self.actor.user_id)
        return Founded(school.id, school.code, school.name, "EXISTING" if existed else "CREATED", invited, None if existed or invited else temporary)


def ask_handler(connection) -> AskHandler:
    return AskHandler(PostgresOpeningBook(connection), PostgresManagers(connection))


def decision_handler(connection, settings, actor) -> DecisionHandler:
    return DecisionHandler(PostgresOpeningBook(connection), PostgresSchoolFounder(connection, settings, actor), PostgresApplicant(connection, settings), PostgresAuditRepository(connection), actor)
