from pathlib import Path
from _adapter_calls import with_called_methods
ROOT=Path(__file__).resolve().parents[2]
def read(p): return (ROOT/p).read_text(encoding='utf-8')
def test_sync_frontend_consumes_keyset_and_outbox():
 a=read('frontend/src/api.ts'); u=read('frontend/src/sync_admin.tsx')
 assert 'syncPendingOutbox' in a and 'cursor_at' in a and 'cursor_id' in a
 # Plain-language rewrite (2026-10-24): same keyset paging, labels without jargon.
 assert 'Afficher plus' in u and 'En attente d’envoi' in u and 'moreOut' in u and 'moreConf' in u
 assert 'window.prompt' not in u and 'window.confirm' not in u and 'window.alert' not in u
def test_sync_conflict_resolution_is_permissioned_tenant_scoped_and_audited():
 s=read('backend/src/edusync/modules/sync/api/router.py')
 assert "need(actor,'sync.conflicts.resolve')" in s
 assert "school_id=:sid FOR UPDATE" in with_called_methods(s)
 assert "status!='OPEN'" in with_called_methods(s)
 assert "sync.conflict.resolved" in with_called_methods(s)
 assert 'PostgresAuditRepository(c)' in s and 'audit.append(' in with_called_methods(s)
def test_sync_review_uses_real_conflict_registry():
 s=read('backend/src/edusync/modules/sync/api/router.py')
 assert "@router.get('/review-conflicts')" in s
 assert "FROM sync_conflicts WHERE school_id=:sid AND status='OPEN'" in with_called_methods(s)
