-- 0161 — Every module that exists is on sale (owner, 2026-12-28: « tous les modules sont en vente »). No school receives or loses
-- anything: only the platform decides which school has which module. ADVANCED_ANALYTICS is not built: it stays DRAFT.
UPDATE saas_modules SET status='ACTIVE' WHERE code IN ('ACADEMIC','GRADES','REPORT_CARDS','MULTI_SCHOOL') AND status='DRAFT';
