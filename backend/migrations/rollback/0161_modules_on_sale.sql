-- Rollback of 0161 (manual, owner decision only).
UPDATE saas_modules SET status='DRAFT' WHERE code IN ('ACADEMIC','GRADES','REPORT_CARDS','MULTI_SCHOOL') AND status='ACTIVE';
DELETE FROM schema_migrations WHERE version='0161_modules_on_sale';
