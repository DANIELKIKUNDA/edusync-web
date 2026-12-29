"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresAccessAdminDesk:
    def __init__(self, connection):
        self.connection = connection

    def member_users(self, params):
        return self.connection.execute(text("""SELECT u.id,u.full_name,u.email,u.must_change_password,
              (CAST(:s AS uuid) IS NOT NULL AND (u.is_platform_admin
                OR EXISTS (SELECT 1 FROM school_memberships o WHERE o.user_id=u.id AND o.school_id<>CAST(:s AS uuid) AND o.active)
                OR EXISTS (SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
                           WHERE a.user_id=u.id AND a.school_id IS NULL AND a.active AND r.level='PLATFORM'))) AS shared
            FROM users u WHERE u.id=ANY(CAST(:ids AS uuid[]))"""), params).mappings().all()

    def school_capabilities(self):
        return self.connection.execute(text("""SELECT code,domain_name,group_name,label,risk,scope_types FROM capability_catalog
                                WHERE code NOT LIKE 'platform.%' AND NOT (scope_types ? 'PLATFORM') AND lifecycle='ACTIVE'
                                ORDER BY domain_name,group_name,code""")).mappings().all()

    def inactive_capabilities(self, params):
        return self.connection.execute(text("SELECT code FROM capability_catalog WHERE code = ANY(:c) AND lifecycle<>'ACTIVE'"), params)

    def school_role(self, params):
        return self.connection.execute(text("""SELECT id,school_id,code,label,description,kind,status,version FROM rbac_roles
                               WHERE id=:id AND level='SCHOOL'"""), params).mappings().first()

    def lock_role(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_roles WHERE id=:id FOR UPDATE"), params)

    def role_capabilities(self, params):
        return self.connection.execute(text("SELECT capability_code FROM rbac_role_capabilities WHERE role_id=:r ORDER BY 1"), params)

    def section_labels(self, params):
        return self.connection.execute(text("SELECT upper(code),label FROM school_sections WHERE school_id=:s"), params)

    def roles_overview(self, params):
        return self.connection.execute(text("""SELECT r.id,r.code,r.label,r.description,r.kind,r.status,r.version,
              (SELECT count(*) FROM rbac_assignments a WHERE a.role_id=r.id AND a.school_id=:sid AND a.active=true
                 AND (a.valid_until IS NULL OR a.valid_until>now())) holders,
              coalesce((SELECT array_agg(rc.capability_code ORDER BY rc.capability_code) FROM rbac_role_capabilities rc WHERE rc.role_id=r.id),'{}') capabilities
              FROM rbac_roles r WHERE r.level='SCHOOL' AND r.status IN ('ACTIVE','ARCHIVED')
              ORDER BY CASE r.kind WHEN 'SCHOOL_CUSTOM' THEN 0 ELSE 1 END, r.label"""), params).mappings().all()

    def members_with_roles(self, params):
        return self.connection.execute(text("""SELECT m.id membership_id,m.user_id,m.active,m.civility,
              coalesce(json_agg(json_build_object('assignment_id',a.id,'role_id',r.id,'role_label',r.label,'role_kind',r.kind,'role_code',r.code,
                 'valid_until',a.valid_until,'scopes',(SELECT coalesce(json_agg(json_build_object('type',s.scope_type,'value',s.scope_value)),'[]')
                                                        FROM rbac_assignment_scopes s WHERE s.assignment_id=a.id)) ORDER BY r.label)
                 FILTER (WHERE a.id IS NOT NULL),'[]') roles
              FROM school_memberships m
              LEFT JOIN rbac_assignments a ON a.membership_id=m.id AND a.school_id=m.school_id AND a.active=true AND (a.valid_until IS NULL OR a.valid_until>now())
              LEFT JOIN rbac_roles r ON r.id=a.role_id
              WHERE m.school_id=:sid GROUP BY m.id,m.user_id,m.active,m.civility"""), params).mappings().all()

    def enabled_sections(self, params):
        return self.connection.execute(text("SELECT upper(code) code,label FROM school_sections WHERE school_id=:s AND enabled ORDER BY label"), params).mappings().all()

    def active_year_classes(self, params):
        return self.connection.execute(text("""SELECT upper(c.code) code,c.label,upper(s.code) section FROM school_classes c
              JOIN school_sections s ON s.id=c.section_id JOIN academic_years y ON y.id=c.academic_year_id AND y.status='ACTIVE'
              WHERE c.school_id=:s AND c.enabled ORDER BY s.label,c.label"""), params).mappings().all()

    def access_history(self, params):
        return self.connection.execute(text("""SELECT e.occurred_at created_at,e.action,e.reason,e.new_json new_data,e.old_json old_data,e.actor_user_id
              FROM audit_events e WHERE e.school_id=:sid AND e.action LIKE 'ACCESS_%' ORDER BY e.occurred_at DESC LIMIT :lim"""), params).mappings().all()

    def create_role(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_roles(school_id,code,label,description,level,kind,status,created_by_user_id)
              VALUES(:s,:c,:l,:d,'SCHOOL','SCHOOL_CUSTOM','ACTIVE',:u) RETURNING id"""), params).scalar_one()

    def add_role_capability(self, params):
        return self.connection.execute(text("INSERT INTO rbac_role_capabilities(role_id,capability_code) VALUES(:r,:c)"), params)

    def holds_role(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_assignments WHERE role_id=:r AND membership_id=:m AND active=true LIMIT 1"), params).first()

    def clear_role_capabilities(self, params):
        return self.connection.execute(text("DELETE FROM rbac_role_capabilities WHERE role_id=:r"), params)

    def update_role(self, params):
        return self.connection.execute(text("UPDATE rbac_roles SET label=:l,description=:d,version=version+1,updated_at=now() WHERE id=:r"), params)

    def active_assignment_count(self, params):
        return self.connection.execute(text("SELECT count(*) FROM rbac_assignments WHERE role_id=:r AND active=true"), params).scalar_one()

    def archive_role(self, params):
        return self.connection.execute(text("UPDATE rbac_roles SET status='ARCHIVED',version=version+1,updated_at=now() WHERE id=:r"), params)

    def membership(self, params):
        return self.connection.execute(text("SELECT user_id,active FROM school_memberships WHERE id=:m AND school_id=:s"), params).mappings().first()

    def has_active_assignment(self, params):
        return self.connection.execute(text("SELECT 1 FROM rbac_assignments WHERE membership_id=:m AND role_id=:r AND active=true AND (valid_until IS NULL OR valid_until>now())"), params).first()

    def create_assignment(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,valid_until,granted_by_user_id,reason)
          VALUES(:u,:r,:s,:m,:vu,:by,:reason) RETURNING id"""), params).scalar_one()

    def add_assignment_scope(self, params):
        return self.connection.execute(text("INSERT INTO rbac_assignment_scopes(assignment_id,scope_type,scope_value) VALUES(:a,:t,:v)"), params)

    def locked_assignment(self, params):
        return self.connection.execute(text("""SELECT a.id,a.membership_id,a.active,r.label FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
              WHERE a.id=:a AND a.school_id=:s FOR UPDATE OF a"""), params).mappings().first()

    def deactivate_assignment(self, params):
        return self.connection.execute(text("UPDATE rbac_assignments SET active=false,version=version+1,updated_at=now() WHERE id=:a"), params)

    def member_elsewhere(self, params):
        return self.connection.execute(text("""SELECT 1 FROM school_memberships WHERE user_id=:u AND school_id<>:s AND active
        UNION ALL SELECT 1 FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id
          WHERE a.user_id=:u AND a.school_id IS NULL AND a.active AND r.level='PLATFORM'
        UNION ALL SELECT 1 FROM users WHERE id=:u AND is_platform_admin LIMIT 1"""), params).first()

    def locked_membership(self, params):
        return self.connection.execute(text("""SELECT m.id, m.user_id, m.active, m.version FROM school_memberships m
        WHERE m.id=:m AND m.school_id=:s FOR UPDATE OF m"""), params).mappings().first()

    def revoke_member_sessions(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason=coalesce(revoked_reason,:r)
        WHERE school_id=:s AND membership_id=:m AND revoked_at IS NULL"""), params).rowcount

    def locked_user_by_email(self, params):
        return self.connection.execute(text("SELECT id, active, full_name FROM users WHERE lower(email::text)=:e FOR UPDATE"), params).mappings().first()

    def membership_of_user(self, params):
        return self.connection.execute(text("SELECT id, active FROM school_memberships WHERE user_id=:u AND school_id=:s"), params).mappings().first()

    def create_user(self, params):
        return self.connection.execute(text("""INSERT INTO users(email,full_name,password_hash,active,is_platform_admin,version,must_change_password,password_set_by)
                VALUES(:e,:n,:p,true,false,1,:must,'SCHOOL') RETURNING id"""), params).scalar_one()

    def create_membership(self, params):
        return self.connection.execute(text("INSERT INTO school_memberships(id,school_id,user_id,active,created_at,version,civility) VALUES(gen_random_uuid(),:s,:u,true,now(),1,:c) RETURNING id"), params).scalar_one()

    def create_assignment_without_end(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,granted_by_user_id,reason)
                VALUES(:u,:r,:s,:m,:by,:reason) RETURNING id"""), params).scalar_one()

    def user_full_name(self, params):
        return self.connection.execute(text("SELECT full_name FROM users WHERE id=:u"), params).scalar_one()

    def rename_user(self, params):
        return self.connection.execute(text("UPDATE users SET full_name=:n WHERE id=:u"), params)

    def calls_a_class(self, params) -> bool:
        """Titular of a class, or replacing a titular today: the call is his work of the day."""
        return bool(self.connection.execute(text("""SELECT EXISTS(SELECT 1 FROM pedagogy_class_titulars WHERE school_id=:s AND membership_id=:m)
            OR EXISTS(SELECT 1 FROM attendance_covers WHERE school_id=:s AND membership_id=:m AND removed_at IS NULL
                        AND CURRENT_DATE BETWEEN starts_on AND ends_on)"""), params).scalar())

    def member_civility(self, params):
        return self.connection.execute(text("SELECT civility FROM school_memberships WHERE id=:m AND school_id=:s"), params).scalar()

    def set_member_civility(self, params):
        return self.connection.execute(text("UPDATE school_memberships SET civility=:c WHERE id=:m AND school_id=:s"), params)

    def set_membership_active(self, params):
        return self.connection.execute(text("UPDATE school_memberships SET active=:a, version=version+1 WHERE id=:m AND school_id=:s"), params)

    def revoke_member_push(self, params):
        return self.connection.execute(text("""UPDATE push_subscriptions SET revoked_at=now(), revoked_reason='MEMBER_DEACTIVATED'
                WHERE membership_id=:m AND revoked_at IS NULL"""), params)

    def revoke_member_tokens(self, params):
        return self.connection.execute(text("""UPDATE account_tokens SET revoked_at=now(), revoked_reason='MEMBER_DEACTIVATED'
                WHERE membership_id=:m AND used_at IS NULL AND revoked_at IS NULL"""), params)

    def reset_password_by_school(self, params):
        return self.connection.execute(text("""UPDATE users SET password_hash=:p, version=version+1, must_change_password=true, password_set_by='SCHOOL' WHERE id=:u"""), params)

    def revoke_sessions_after_reset(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason=coalesce(revoked_reason,'PASSWORD_RESET')
            WHERE user_id=:u AND revoked_at IS NULL"""), params).rowcount

    def locked_user_identity(self, params):
        return self.connection.execute(text("SELECT email, full_name FROM users WHERE id=:u FOR UPDATE"), params).mappings().one()

    def email_taken(self, params):
        return self.connection.execute(text("SELECT 1 FROM users WHERE lower(email::text)=:e AND id<>:u"), params).first()

    def change_email(self, params):
        return self.connection.execute(text("UPDATE users SET email=:e, version=version+1 WHERE id=:u"), params)

    def revoke_sessions_after_email(self, params):
        return self.connection.execute(text("""UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()),revoked_reason=coalesce(revoked_reason,'EMAIL_CHANGED')
            WHERE user_id=:u AND revoked_at IS NULL"""), params).rowcount

    def create_change_request(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_change_requests(school_id,kind,payload,rules,reason,requested_by_user_id,requested_by_membership_id)
        VALUES(:s,:k,CAST(:p AS jsonb),CAST(:r AS jsonb),:reason,:u,:m) RETURNING id"""), params).scalar_one()

    def holds_role_now(self, params):
        return self.connection.execute(text("""SELECT 1 FROM rbac_assignments WHERE role_id=:r AND membership_id=:m AND active
        AND (valid_until IS NULL OR valid_until>now()) LIMIT 1"""), params).first()

    def pending_requests_for_role(self, params):
        return self.connection.execute(text("""SELECT id,created_at,payload->>'summary' summary FROM rbac_change_requests
            WHERE school_id=:s AND status='PENDING' AND payload->>'role_id'=:r ORDER BY created_at"""), params).mappings().all()

    def change_requests(self, params, *, only_pending: bool):
        only_pending = "AND status='PENDING'" if only_pending else ""
        return self.connection.execute(text(f"""SELECT id,kind,payload,rules,status,reason,requested_by_user_id,decided_by_user_id,decided_at,decision_reason,created_at
              FROM rbac_change_requests WHERE school_id=:s {only_pending} ORDER BY created_at DESC LIMIT 100"""), params).mappings().all()

    def locked_change_request(self, params):
        return self.connection.execute(text("SELECT * FROM rbac_change_requests WHERE id=:id AND school_id=:s FOR UPDATE"), params).mappings().first()

    def approve_change_request(self, params):
        return self.connection.execute(text("""UPDATE rbac_change_requests SET status='APPROVED', decided_by_user_id=:u, decided_at=now(), decision_reason=:d WHERE id=:id"""), params)

    def decide_change_request(self, params):
        return self.connection.execute(text("""UPDATE rbac_change_requests SET status=:st, decided_by_user_id=:u, decided_at=now(), decision_reason=:d WHERE id=:id"""), params)

    def save_sod_override(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_school_sod_overrides(school_id,rule_code,effect,reason,updated_by_user_id)
            VALUES(:s,:c,:e,:r,:u) ON CONFLICT (school_id,rule_code) DO UPDATE SET effect=EXCLUDED.effect, reason=EXCLUDED.reason,
            updated_by_user_id=EXCLUDED.updated_by_user_id, updated_at=now(), version=rbac_school_sod_overrides.version+1"""), params)

    def active_role_ids(self, params):
        return self.connection.execute(text("""SELECT role_id FROM rbac_assignments WHERE school_id=:s AND membership_id=:m AND active
        AND valid_from<=now() AND (valid_until IS NULL OR valid_until>now())"""), params)

    def exception_capabilities(self, params):
        return self.connection.execute(text("""SELECT capability_code FROM rbac_exception_grants WHERE school_id=:s AND membership_id=:m
        AND active AND valid_from<=now() AND valid_until>now()"""), params)

    def standard_roles(self):
        return self.connection.execute(text("""SELECT id,code,label,kind,school_id,status,description,version FROM rbac_roles
        WHERE kind='SCHOOL_STANDARD' AND status='ACTIVE'""")).mappings()

    def active_role_assignments(self, params):
        return self.connection.execute(text("""SELECT id,user_id,membership_id,valid_until FROM rbac_assignments WHERE role_id=:r AND school_id=:s AND active
                AND (valid_until IS NULL OR valid_until>now())"""), params).mappings().all()

    def assignment_scopes(self, params):
        return self.connection.execute(text("SELECT scope_type,scope_value FROM rbac_assignment_scopes WHERE assignment_id=:a"), params).all()

    def copy_assignment(self, params):
        return self.connection.execute(text("""INSERT INTO rbac_assignments(user_id,role_id,school_id,membership_id,valid_until,granted_by_user_id,reason)
                VALUES(:u,:r,:s,:m,:vu,:by,:reason) RETURNING id"""), params).scalar_one()

    def has_subscription(self, params):
        return self.connection.execute(text("SELECT 1 FROM saas_subscriptions WHERE school_id=:s AND status<>'CANCELLED' UNION ALL SELECT 1 FROM saas_trials WHERE school_id=:s LIMIT 1"), params).first()

    def member_roles(self, params):
        return self.connection.execute(text("""SELECT r.id, r.label FROM rbac_assignments a
              JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
             WHERE a.membership_id=:m AND a.school_id=:s AND a.active AND a.valid_from<=now()
               AND (a.valid_until IS NULL OR a.valid_until>now())"""), params).mappings().all()

    def my_roles(self, params):
        return self.connection.execute(text("""SELECT r.id,r.code,r.label,r.kind,a.valid_until,
              (SELECT coalesce(json_agg(json_build_object('type',s.scope_type,'value',s.scope_value) ORDER BY s.scope_type,s.scope_value),'[]')
                 FROM rbac_assignment_scopes s WHERE s.assignment_id=a.id) scopes,
              (SELECT count(*) FROM rbac_school_role_policies p WHERE p.active AND p.school_id=a.school_id AND p.role_id=r.id) adjustments
            FROM rbac_assignments a JOIN rbac_roles r ON r.id=a.role_id AND r.status='ACTIVE'
            WHERE a.membership_id=:m AND a.school_id=:s AND a.active AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
            ORDER BY CASE r.kind WHEN 'SCHOOL_STANDARD' THEN 0 ELSE 1 END, r.label"""), params).mappings().all()

    def capability_lifecycles(self):
        return self.connection.execute(text("SELECT code, lifecycle FROM capability_catalog"))

    def member_counts(self, params):
        return self.connection.execute(text("""SELECT count(*) FILTER (WHERE m.active) active, count(*) FILTER (WHERE NOT m.active) inactive,
                  count(*) FILTER (WHERE m.active AND NOT EXISTS (SELECT 1 FROM rbac_assignments a WHERE a.membership_id=m.id AND a.active
                     AND (a.valid_until IS NULL OR a.valid_until>now()))) without_role,
                  (SELECT count(*) FROM rbac_assignments a WHERE a.school_id=:s AND a.active AND a.valid_until BETWEEN now() AND now()+interval '30 days') expiring
                FROM school_memberships m WHERE m.school_id=:s"""), params).mappings().one()

    def pending_request_count(self, params):
        return self.connection.execute(text("SELECT count(*) FROM rbac_change_requests WHERE school_id=:s AND status='PENDING'"), params).scalar_one()

    def adjusted_role_count(self, params):
        return self.connection.execute(text("SELECT count(DISTINCT role_id) FROM rbac_school_role_policies WHERE school_id=:s AND active"), params).scalar_one()

    def recent_years(self, params):
        return self.connection.execute(text("SELECT label,status,start_date,end_date FROM academic_years WHERE school_id=:s ORDER BY start_date DESC LIMIT 3"), params).mappings().all()

    def structure_counts(self, params):
        return self.connection.execute(text("""SELECT (SELECT count(*) FROM school_sections WHERE school_id=:s AND enabled) sections,
                  (SELECT count(*) FROM school_classes c JOIN academic_years y ON y.id=c.academic_year_id AND y.status='ACTIVE'
                    WHERE c.school_id=:s AND c.enabled) classes"""), params).mappings().one()

    def recent_access_events(self, params):
        return self.connection.execute(text("""SELECT occurred_at,action,actor_user_id FROM audit_events WHERE school_id=:s
                  AND (action LIKE 'ACCESS_%' OR action LIKE 'SETTINGS_%' OR action LIKE 'ACADEMIC_YEAR_%') ORDER BY occurred_at DESC LIMIT 8"""), params).mappings().all()

    def scope_value_exists(self, params, *, kind):
        """A SECTION or CLASS code of this school (scopes of an assignment)."""
        table = "school_sections" if kind == "SECTION" else "school_classes"
        return self.connection.execute(text(f"SELECT 1 FROM {table} WHERE school_id=:s AND upper(code)=:v LIMIT 1"), params).first()
