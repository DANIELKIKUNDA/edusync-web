"""Essai de charge : le plan des lectures lourdes, avec et sans boucles, là où PostgreSQL a son JIT (un PC Windows ne l'a pas)."""
import os, sys, re, uuid, hashlib, psycopg
from datetime import date
sys.path.insert(0, sys.argv[1] + '/backend/src')
from edusync.adapters.postgres_finance_recovery import PostgresFinanceRecoveryRepository as Repo
from edusync.modules.finance_recovery.application.by_fee import PILOTAGE_BY_FEE_SQL as BF
mk = lambda s: uuid.UUID(hashlib.md5(s.encode()).hexdigest()); sid, yid = mk('school77'), mk('year77')
with psycopg.connect(os.environ['EDUSYNC_TENANT_DATABASE_URL'].replace('+psycopg', '')) as c:
    c.execute("SELECT set_config('app.current_school_id',%s,true),set_config('app.school_id',%s,true)", (str(sid), str(sid)))
    print('JIT disponible ici :', c.execute('SELECT pg_jit_available()').fetchone()[0], '| jit', c.execute('SHOW jit').fetchone()[0], '| seuils', [c.execute('SHOW ' + x).fetchone()[0] for x in ('jit_above_cost', 'jit_inline_above_cost', 'jit_optimize_above_cost')])
    got = []
    class Cur:
        def __init__(s, x): s.x = x
        def __enter__(s): return s
        def __exit__(s, *a): s.x.close()
        def execute(s, q, p=None): got.append((q, p)); s.x.execute(q, p); return s
        def __getattr__(s, k): return getattr(s.x, k)
    class Con:
        def cursor(s, **k): return Cur(c.cursor(**k))
        def execute(s, *a): return c.execute(*a)
    r = Repo.__new__(Repo); r.conn = Con(); S = (('SCHOOL', None),); r.monthly(sid, yid, 'CDF', scopes=S); r.remaining_by_fee(sid, yid, 'CDF', scopes=S)
    jobs = [('mois', *got[0]), ('reste par frais', *got[1]), ('pilotage par frais', BF, {'sid': sid, 'yid': yid, 'today': date(2026, 12, 20), 'start': date(2026, 9, 1)})]
    for n, q, p in jobs:
        for v in ('on', 'off'):
            c.execute(f'SET LOCAL enable_nestloop={v}'); t = [c.execute('EXPLAIN (ANALYZE) ' + q, p).fetchall() for _ in range(3)][-1]
            jit = ' '.join(x[0].strip() for x in t if 'Timing:' in x[0] or 'Functions:' in x[0]) or 'pas de JIT'
            print(f"{n:20} boucles {v:3} coût estimé {re.search(r'cost=[0-9.]+[.][.]([0-9.]+)', t[0][0]).group(1):>18}  {t[-1][0]} | {jit}")
