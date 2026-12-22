"""Read side of migration_import (lifted from the routes, architecture of 20/12/2026)."""
from __future__ import annotations

from edusync.adapters.postgres_migration_import import PostgresMigrationImportDesk
from datetime import datetime
from uuid import UUID
from edusync.shared.application.errors import NotFound, Refused
from edusync.modules.migration_import.application.commands import _batch_control_rows, _batch_rows


def batches(conn, *, actor, limit):
    rs=PostgresMigrationImportDesk(conn).select_student_import_batches({'sid':actor.school_id,'lim':limit})
    return {'items':[{k:(str(v) if isinstance(v,(UUID,datetime)) else v) for k,v in dict(r).items()} for r in rs]}


def finance_history_suggestions(conn, *, PostgresSchoolingParityRepository, actor, row_id):
    r=PostgresMigrationImportDesk(conn).select_financial_history_import_rows({'id':row_id,'sid':actor.school_id})
    if r is None:raise NotFound("Ligne d'import historique introuvable")
    n=dict(r);return {'row_id':str(row_id),'matricule':n.get('matricule'),'suggestions':PostgresSchoolingParityRepository(conn).history_suggestions(actor.school_id,matricule=n.get('matricule') or '',year_label=n.get('year'))}


def import_batch_history(conn, *, actor, kind, limit, offset):
    total,rows=_batch_rows(conn,kind,actor.school_id,limit,offset)
    return rows, total


def import_control_report(conn, *, actor, batch_id, kind):
    batch,rows=_batch_control_rows(conn,kind,actor.school_id,batch_id)
    return batch, rows
