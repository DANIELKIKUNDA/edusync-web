-- Rollback of 0151 (the code must be rolled back too; fees already moved to a new class keep their price).
REVOKE UPDATE (schedule_id) ON finance_charges FROM edusync_tenant;
DELETE FROM schema_migrations WHERE version='0151_class_change_fees';
