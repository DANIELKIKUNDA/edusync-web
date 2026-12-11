/* Étape 3 du plan validé le 11/12/2026 — « tout le module doit être 100 % hors ligne » (99 % des enseignants sur téléphone).
   Part 1: every Pédagogie SCREEN opens without network. While the network is there, the device reads in the background,
   at the exact addresses the screens ask, what the user will open: the referential and calendars, his classes, and for each
   class its results (every column already over), what keeps pupils « non classés », the proclamation state, the bulletin
   availability and the conduct of the period. The normal reading path keeps each answer on the device
   (platform/offline_session cacheableSchoolPath); offline, the screens answer from these copies.
   Patterns: sequential with a pause (a phone stays responsive), stops at the first silence (the previous copy stays usable),
   refreshed every 15 minutes, never while offline. */
import {useEffect} from 'react';

const PAUSE_MS = 80, EVERY_MS = 15 * 60_000;
type ClassRef = {class_id: string};

export function pedagogyScreens(classId: string, overColumns: string[]): string[] {
  const c = encodeURIComponent(classId);
  return [`/api/v1/pedagogy/proclamations/state?class_id=${c}`, `/api/v1/pedagogy/results/missing?class_id=${c}`,
    `/api/v1/pedagogy/bulletins/availability?class_id=${c}`, `/api/v1/pedagogy/conduct/class/${c}`,
    ...overColumns.map(col => `/api/v1/pedagogy/results/class?${new URLSearchParams({class_id: classId, column: col})}`)];
}

export function usePedagogyCopies(token: string, permissions: string[]) {
  const perms = permissions.join(',');
  useEffect(() => {
    const p = perms.split(',');
    const teacher = p.includes('pedagogy.teaching.own.read'), direction = p.includes('pedagogy.grades.read');
    if (!teacher && !direction) return;
    let active = true, busy = false;
    const STOP = new Error('stop');
    const get = async (url: string) => {
      if (!active || navigator.onLine === false) throw STOP;
      const r = await fetch(url, {headers: {Authorization: 'Bearer ' + token}}).catch(() => null);
      if (!r || r.headers.has('X-EduSync-Cached-At') || r.headers.get('X-EduSync-Offline')) throw STOP;   // the server is silent
      await new Promise(res => setTimeout(res, PAUSE_MS));
      return r;
    };
    const json = async (url: string) => { const r = await get(url); return r.ok ? r.json().catch(() => null) : null; };
    async function refresh() {
      if (busy || !active || navigator.onLine === false) return;
      busy = true;
      try {
        for (const url of ['/api/v1/pedagogy/referential', '/api/v1/pedagogy/calendars', '/api/v1/pedagogy/conduct/classes',
          '/api/v1/pedagogy/conduct/scale']) void (await get(url)).body?.cancel().catch(() => undefined);
        const classes = new Map<string, ClassRef>();
        if (teacher) {
          const mine = await json('/api/v1/pedagogy/my-teaching');
          for (const t of mine?.titular_of ?? []) classes.set(t.class_id, t);
          void (await get('/api/v1/pedagogy/deliberations/repechage/mine')).body?.cancel().catch(() => undefined);
        }
        if (direction) {
          const progress = await json('/api/v1/pedagogy/grades/progress');
          for (const c of progress?.items ?? []) classes.set(c.class_id, c);
          for (const url of ['/api/v1/pedagogy/class-links', '/api/v1/pedagogy/programmes', '/api/v1/pedagogy/teaching', '/api/v1/pedagogy/grades/missing'])
            void (await get(url)).body?.cancel().catch(() => undefined);
        }
        for (const c of classes.values()) {
          if (!active) return;
          const state = await json(`/api/v1/pedagogy/proclamations/state?class_id=${encodeURIComponent(c.class_id)}`);
          const over = (state?.columns ?? []).filter((x: {over: boolean}) => x.over).map((x: {code: string}) => x.code);
          // the screen opens on the 1st period: it is always kept, even before it is over
          const columns = [...new Set(['P1', ...over])];
          for (const url of pedagogyScreens(c.class_id, columns).slice(1)) void (await get(url)).body?.cancel().catch(() => undefined);
          // part 3: the ready copies of the documents (bulletins when the official model is ready, each proclamation list
          // of a period over, the fiche E13 of a 4e) — identical to the server's, printed offline from the device
          const docs = (q: Record<string, string>) => `/api/v1/pedagogy/documents/offline-copy?${new URLSearchParams({class_id: c.class_id, ...q})}`;
          const avail = await json(`/api/v1/pedagogy/bulletins/availability?class_id=${encodeURIComponent(c.class_id)}`);
          if (avail?.ready) void (await get(docs({kind: 'bulletins'}))).body?.cancel().catch(() => undefined);
          for (const col of over) void (await get(docs({kind: 'proclamation', column: col}))).body?.cancel().catch(() => undefined);
          const e13 = await get(`/api/v1/pedagogy/e13?class_id=${encodeURIComponent(c.class_id)}`);
          if (e13.ok) { void e13.body?.cancel().catch(() => undefined); void (await get(docs({kind: 'e13'}))).body?.cancel().catch(() => undefined); }
          else void e13.body?.cancel().catch(() => undefined);
          if (over.includes('TG')) for (const url of [`/api/v1/pedagogy/deliberations/criteria?class_id=${encodeURIComponent(c.class_id)}`,
            `/api/v1/pedagogy/deliberations/preview?class_id=${encodeURIComponent(c.class_id)}`]) void (await get(url)).body?.cancel().catch(() => undefined);
        }
      } catch { /* the server stopped answering: the copies already kept stay usable, next round later */ }
      finally { busy = false; }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), EVERY_MS);
    const back = () => void refresh();
    window.addEventListener('online', back);
    return () => { active = false; window.clearInterval(timer); window.removeEventListener('online', back); };
  }, [token, perms]);
}
