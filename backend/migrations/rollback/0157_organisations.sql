-- Rollback of 0157 (manual, owner decision only: the organisations, their settings and their members are LOST; no school
-- loses anything; the code must be rolled back too).
DELETE FROM mfa_challenges WHERE organisation_id IS NOT NULL;
UPDATE user_device_sessions SET revoked_at=coalesce(revoked_at,now()), revoked_reason=coalesce(revoked_reason,'ORGANISATIONS_ROLLED_BACK') WHERE organisation_id IS NOT NULL;
ALTER TABLE mfa_challenges DROP CONSTRAINT IF EXISTS mfa_challenge_scope_ck;
ALTER TABLE mfa_challenges DROP COLUMN IF EXISTS organisation_id;
ALTER TABLE mfa_challenges ADD CONSTRAINT mfa_challenge_scope_ck CHECK (
  (scope = 'PLATFORM' AND school_id IS NULL AND membership_id IS NULL)
  OR (scope = 'SCHOOL' AND school_id IS NOT NULL AND membership_id IS NOT NULL));
ALTER TABLE user_device_sessions DROP CONSTRAINT IF EXISTS user_device_sessions_one_space_ck;
ALTER TABLE user_device_sessions DROP COLUMN IF EXISTS organisation_id;
DROP TABLE IF EXISTS organisation_policies, organisation_schools, organisation_members, organisations CASCADE;
DROP SEQUENCE IF EXISTS organisation_code_seq;
DELETE FROM rbac_role_capabilities WHERE capability_code IN ('platform.organisations.read','platform.organisations.manage');
DELETE FROM platform_capability_grants WHERE capability_code IN ('platform.organisations.read','platform.organisations.manage');
DELETE FROM capability_catalog WHERE code IN ('platform.organisations.read','platform.organisations.manage');
DELETE FROM schema_migrations WHERE version='0157_organisations';
