-- Rollback of 0166 (manual, owner decision only): the manager no longer sees nor authorizes the devices.
DELETE FROM rbac_role_capabilities rc USING rbac_roles r
 WHERE rc.role_id = r.id AND r.kind = 'SCHOOL_STANDARD' AND r.school_id IS NULL AND r.code = 'GESTIONNAIRE'
   AND rc.capability_code IN ('sync.status.read', 'sync.conflicts.read', 'sync.device.register', 'sync.device.revoke');
DELETE FROM schema_migrations WHERE version = '0166_gestionnaire_authorizes_devices';
