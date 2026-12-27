"""The organisations on PostgreSQL, writing side (platform role only)."""
from __future__ import annotations

from sqlalchemy import text

from edusync.adapters.organisation_read_model import PostgresModulesInService, policy_of
from edusync.adapters.postgres_repositories import PostgresAuditRepository, PostgresUserRepository
from edusync.modules.iam.domain.models import User
from edusync.modules.organisations.application.commands import AttachmentHandler, MemberHandler, OrganisationHandler, SchoolNews
from edusync.modules.organisations.domain.organisation import Contact, Organisation
from edusync.modules.organisations.ports.registry import Person
from edusync.shared.infrastructure.realtime import note_inbox_changed
from edusync.shared.infrastructure.security import hash_password, new_temporary_password


class _Desk:
    def __init__(self, connection):
        self.connection = connection

    def _run(self, sql: str, **params):
        return self.connection.execute(text(sql), params)


class PostgresOrganisationRegistry(_Desk):
    def next_number(self):
        return int(self._run("SELECT nextval('organisation_code_seq')").scalar_one())

    def add(self, organisation, policy, by):
        o, c = organisation, organisation.contact
        self._run("""INSERT INTO organisations(id,code,name,kind,contact_name,contact_phone,contact_email,status,version,created_by)
                     VALUES(:id,:code,:name,:kind,:cn,:cp,:ce,:status,:v,:by)""", id=o.id, code=o.code, name=o.name, kind=o.kind, cn=c.name, cp=c.phone,
                  ce=c.email, status=o.status, v=o.version, by=by)
        self._run("INSERT INTO organisation_policies(organisation_id,subjects,dropout_alert,payment_alert,version,updated_by) VALUES(:id,:s,:d,:p,:v,:by)",
                  id=o.id, s=sorted(policy.chosen), d=policy.dropout_alert, p=policy.payment_alert, v=policy.version, by=by)

    def load(self, organisation_id):
        row = self._run("""SELECT o.id,o.code,o.name,o.kind,o.contact_name,o.contact_phone,o.contact_email,o.status,o.version,
                             p.subjects,p.dropout_alert,p.payment_alert,p.version AS policy_version
                           FROM organisations o JOIN organisation_policies p ON p.organisation_id=o.id WHERE o.id=:id FOR UPDATE""", id=organisation_id).mappings().first()
        if row is None:
            return None
        contact = Contact(row["contact_name"], row["contact_phone"], row["contact_email"])
        return Organisation(row["id"], row["code"], row["name"], row["kind"], contact, row["status"], row["version"]), policy_of(row)

    def save(self, organisation):
        o, c = organisation, organisation.contact
        self._run("""UPDATE organisations SET name=:name,kind=:kind,contact_name=:cn,contact_phone=:cp,contact_email=:ce,status=:status,version=:v,updated_at=now()
                     WHERE id=:id""", id=o.id, name=o.name, kind=o.kind, cn=c.name, cp=c.phone, ce=c.email, status=o.status, v=o.version)

    def save_policy(self, organisation_id, policy, by):
        self._run("""UPDATE organisation_policies SET subjects=:s,dropout_alert=:d,payment_alert=:p,version=:v,updated_by=:by,updated_at=now()
                     WHERE organisation_id=:id""", id=organisation_id, s=sorted(policy.chosen), d=policy.dropout_alert, p=policy.payment_alert, v=policy.version, by=by)


class PostgresAttachments(_Desk):
    def school(self, school_id):
        return self._run("SELECT id,name,status FROM schools WHERE id=:s FOR UPDATE", s=school_id).mappings().first()

    def organisation_of(self, school_id):
        return self._run("SELECT organisation_id FROM organisation_schools WHERE school_id=:s AND detached_at IS NULL", s=school_id).scalar()

    def schools_of(self, organisation_id):
        return list(self._run("SELECT school_id FROM organisation_schools WHERE organisation_id=:o AND detached_at IS NULL", o=organisation_id).scalars())

    def attach(self, organisation_id, school_id, by):
        self._run("INSERT INTO organisation_schools(organisation_id,school_id,attached_by) VALUES(:o,:s,:by)", o=organisation_id, s=school_id, by=by)

    def detach(self, organisation_id, school_id, by, reason):
        return self._run("""UPDATE organisation_schools SET detached_at=now(),detached_by=:by,detached_reason=:r
                            WHERE organisation_id=:o AND school_id=:s AND detached_at IS NULL""", o=organisation_id, s=school_id, by=by, r=reason).rowcount == 1


class PostgresOrganisationMembers(_Desk):
    def role_of(self, organisation_id, user_id):
        return self._run("SELECT role FROM organisation_members WHERE organisation_id=:o AND user_id=:u AND withdrawn_at IS NULL", o=organisation_id, u=user_id).scalar()

    def add(self, organisation_id, user_id, role, by):
        self._run("INSERT INTO organisation_members(organisation_id,user_id,role,added_by) VALUES(:o,:u,:r,:by)", o=organisation_id, u=user_id, r=role, by=by)

    def change_role(self, organisation_id, user_id, role):
        self._run("UPDATE organisation_members SET role=:r WHERE organisation_id=:o AND user_id=:u AND withdrawn_at IS NULL", o=organisation_id, u=user_id, r=role)

    def withdraw(self, organisation_id, user_id, by):
        gone = self._run("""UPDATE organisation_members SET withdrawn_at=now(),withdrawn_by=:by
                            WHERE organisation_id=:o AND user_id=:u AND withdrawn_at IS NULL""", o=organisation_id, u=user_id, by=by).rowcount == 1
        if gone:
            self._run("""UPDATE user_device_sessions SET revoked_at=now(),revoked_reason='ORGANISATION_MEMBER_WITHDRAWN'
                         WHERE user_id=:u AND organisation_id=:o AND revoked_at IS NULL""", o=organisation_id, u=user_id)
        return gone


class PostgresAccounts(_Desk):
    def find(self, email):
        user = PostgresUserRepository(self.connection).get_by_email(email)
        return Person(user.id, user.email, user.full_name, user.active) if user else None

    def open(self, email, full_name):
        temporary, users = new_temporary_password(), PostgresUserRepository(self.connection)
        user = User(email=email, full_name=full_name, password_hash=hash_password(temporary))
        users.add(user)
        users.require_password_change(user.id, set_by="PLATFORM")
        return Person(user.id, user.email, user.full_name, True, temporary)


class PostgresSchoolDirection(_Desk):
    def tell(self, school_id, roles, title, body):
        people = self._run("""SELECT DISTINCT a.user_id FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE' AND r.code=ANY(:roles)
                                JOIN school_memberships m ON m.user_id=a.user_id AND m.school_id=a.school_id AND m.active
                               WHERE a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())""",
                           s=school_id, roles=list(roles)).scalars().all()
        for user_id in people:
            self._run("""INSERT INTO notifications(school_id,user_id,category,severity,title,body,link_path)
                         VALUES(:s,:u,'ORGANISATION','INFO',:t,:b,NULL)""", s=school_id, u=user_id, t=title[:180], b=body[:2000])
            note_inbox_changed(user_id, school_id)
        return len(people)


def _news(connection) -> SchoolNews:
    return SchoolNews(PostgresSchoolDirection(connection), PostgresModulesInService(connection))


def organisation_handler(connection, actor) -> OrganisationHandler:
    return OrganisationHandler(PostgresAuditRepository(connection), actor, PostgresOrganisationRegistry(connection), PostgresAttachments(connection), _news(connection))


def attachment_handler(connection, actor) -> AttachmentHandler:
    return AttachmentHandler(PostgresAuditRepository(connection), actor, PostgresOrganisationRegistry(connection), PostgresAttachments(connection), _news(connection))


def member_handler(connection, actor) -> MemberHandler:
    return MemberHandler(PostgresAuditRepository(connection), actor, PostgresOrganisationRegistry(connection), PostgresOrganisationMembers(connection), PostgresAccounts(connection))
