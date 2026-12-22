from pathlib import Path
from _adapter_calls import with_called_methods
ROOT=Path(__file__).resolve().parents[2]
def read(p): return (ROOT/p).read_text(encoding='utf-8')
def test_audit_uses_keyset_not_offset():
 s=read('backend/src/edusync/modules/audit/api/router.py'); block=s[s.index("@router.get('/events')"):s.index("@router.get('/entities")]
 run=with_called_methods(s[:s.index("@router")]+block)   # the route and the journal query it runs
 assert 'cursor_at' in block and '(e.occurred_at,e.id) <' in run and 'OFFSET' not in run and 'count(*)' not in run
 assert "'has_more':has_more" in run and "'next_cursor'" in run
def test_sync_conflicts_and_outbox_are_keyset_paginated():
 s=read('backend/src/edusync/modules/sync/api/router.py')
 assert "@router.get('/outbox/pending')" in s
 assert "(received_at,id) <" in with_called_methods(s) and "(created_at,id) <" in with_called_methods(s)
 q=read('backend/src/edusync/modules/sync/application/queries.py')   # both lists share one keyset page
 assert q.count("return _page(desk.") >= 2 and '"next_cursor"' in q
def test_keyset_indexes_match_ordering():
 s=read('backend/migrations/0029_keyset_journal_indexes.sql')
 for x in ['audit_events(school_id, occurred_at DESC, id DESC)','sync_inbox(school_id, received_at DESC, id DESC)', 'outbox_events(school_id, created_at DESC, id DESC)']: assert x in s
