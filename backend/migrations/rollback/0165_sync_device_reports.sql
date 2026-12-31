-- Rollback of 0165 (manual, owner decision only): the devices' snapshots are a reading aid; nothing else depends on them.
DROP TABLE IF EXISTS sync_device_refusals;
DROP TABLE IF EXISTS sync_device_reports;
DELETE FROM schema_migrations WHERE version = '0165_sync_device_reports';
