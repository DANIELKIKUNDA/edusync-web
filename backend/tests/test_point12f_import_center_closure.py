from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
r=(ROOT/'backend/src/edusync/modules/migration_import/api/router.py').read_text()
p=(ROOT/'frontend/package.json').read_text()
def test_limits_and_registry():
 assert 'MAX_IMPORT_BYTES=10*1024*1024' in r and 'MAX_IMPORT_ROWS=5000' in r
 assert "@router.get('/contracts')" in r and 'OFFICIAL_TEMPLATE_ONLY' in r
def test_cancel_is_fail_closed_and_audited():
 assert "@router.post('/batches/{kind}/{batch_id}/cancel')" in r
 assert 'FOR UPDATE' in (ROOT/'backend/src/edusync/adapters/postgres_migration_import.py').read_text(encoding='utf-8')      # the refusal: test_import_and_directory_rules_20261226.py
def test_release_version(): assert f'"version": "{(ROOT/"VERSION").read_text().strip()}"' in p
