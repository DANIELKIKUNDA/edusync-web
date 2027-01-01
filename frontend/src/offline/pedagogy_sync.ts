/* Étape 3 du plan validé le 11/12/2026 — « tout le module doit être 100 % hors ligne » (99 % des enseignants sur téléphone).
   Part 1: every Pédagogie SCREEN opens without network. While the network is there, the device reads in the background,
   at the exact addresses the screens ask, what the user will open: the referential and calendars, his classes, and for each
   class its results (every column already over), what keeps pupils « non classés », the proclamation state, the bulletin
   availability and the conduct of the period. The normal reading path keeps each answer on the device
   (platform/offline_session cacheableSchoolPath); offline, the screens answer from these copies.
   Patterns: sequential with a pause (a phone stays responsive), stops at the first silence (the previous copy stays usable),
   refreshed every 15 minutes, never while offline. */
import {useEffect} from 'react';
import {pedagogyCopyPath} from '../api';

const PAUSE_MS = 80, EVERY_MS = 15 * 60_000, DOCS_EVERY_MS = 2 * 60 * 60_000, RECENT_DAYS = 7;
const RECENT_KEY = 'edusync.pedagogy.recent', DOCS_KEY = 'edusync.pedagogy.docs';
const readMap = (key: string): Record<string, number> => { try { return JSON.parse(localStorage.getItem(key) || '{}') || {}; } catch { return {}; } };
const writeMap = (key: string, value: Record<string, number>) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode */ } };
/** The class page records that it was opened: its documents are then prepared for offline printing (7 days). */
export function rememberOpenedClass(classId: string) { const m = readMap(RECENT_KEY); m[classId] = Date.now(); writeMap(RECENT_KEY, m); }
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
    const attendance = p.includes('pedagogy.attendance.take') || p.includes('pedagogy.attendance.read');
    // robot hors connexion (01/01/2027): the discipline office (conduct, without grades nor teaching) found « Conduite »
    // empty without network — its classes, its week and the conduct of each class are prepared too
    const conduct = p.includes('pedagogy.conduct.manage') || p.includes('pedagogy.conduct.report');
    if (!teacher && !direction && !attendance && !conduct) return;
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
        // the roll call first: it is the first thing of the morning, often without network
        if (attendance) {
          const day = await json('/api/v1/pedagogy/attendance/day');
          for (const c of (day?.classes ?? []).filter((x: {may_call: boolean}) => x.may_call)) void (await get(`/api/v1/pedagogy/attendance/class/${c.class_id}`)).body?.cancel().catch(() => undefined);
          // robot hors connexion (01/01/2027): the other views of « Présences » — pupils to follow, school days, and the
          // register of each class for this month and the previous one (the « Mois précédent » arrow)
          for (const url of ['/api/v1/pedagogy/attendance/watch', '/api/v1/pedagogy/attendance/settings', '/api/v1/pedagogy/attendance/callers']) {
            if (!active) return;
            void (await get(url)).body?.cancel().catch(() => undefined);
          }
          const now = new Date(), months = [0, -1].map(k => { const d = new Date(now.getFullYear(), now.getMonth() + k, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`; });
          for (const c of (day?.classes ?? []) as {class_id: string}[]) for (const month of months) {
            if (!active) return;
            void (await get(`/api/v1/pedagogy/attendance/register/${c.class_id}?month=${month}`)).body?.cancel().catch(() => undefined);
          }
        }
        for (const url of ['/api/v1/pedagogy/referential', '/api/v1/pedagogy/calendars', '/api/v1/pedagogy/conduct/classes',
          '/api/v1/pedagogy/conduct/scale']) void (await get(url)).body?.cancel().catch(() => undefined);
        const classes = new Map<string, ClassRef>();
        const titular = new Set<string>();
        if (conduct) {                          // also a titular teacher (robot: « Conduite » of his classes, 01/01/2027)
          void (await get('/api/v1/pedagogy/conduct/week')).body?.cancel().catch(() => undefined);
          const list = await json('/api/v1/pedagogy/conduct/classes');
          for (const c of (list?.items ?? []) as {class_id: string}[]) void (await get(`/api/v1/pedagogy/conduct/class/${c.class_id}`)).body?.cancel().catch(() => undefined);
        }
        const sheets: {class_id: string; course_code: string}[] = [];
        if (teacher) {
          const mine = await json('/api/v1/pedagogy/my-teaching');
          for (const t of mine?.titular_of ?? []) { classes.set(t.class_id, t); titular.add(t.class_id); }
          for (const c of (mine?.classes ?? []) as {class_id: string; courses?: {course_code: string}[]}[]) for (const k of c.courses ?? []) sheets.push({class_id: c.class_id, course_code: k.course_code});
          void (await get('/api/v1/pedagogy/homework/mine')).body?.cancel().catch(() => undefined);
          void (await get('/api/v1/pedagogy/deliberations/repechage/mine')).body?.cancel().catch(() => undefined);
          // robot hors connexion (nuit du 31/12): a titular's « Bulletins » tab shows the bulletin changes of his classes too
          if (!direction) void (await get('/api/v1/pedagogy/model-changes')).body?.cancel().catch(() => undefined);
        }
        if (direction) {
          const progress = await json('/api/v1/pedagogy/grades/progress');
          for (const c of progress?.items ?? []) classes.set(c.class_id, c);
          for (const url of ['/api/v1/pedagogy/class-links', '/api/v1/pedagogy/teaching', '/api/v1/pedagogy/grades/missing', '/api/v1/pedagogy/model-changes'])
            void (await get(url)).body?.cancel().catch(() => undefined);
          // robot hors connexion (31/12/2026): « Voir » of a programme, and the « Palmarès » of each section, asked for the network
          const list = (v: any): any[] => Array.isArray(v) ? v : Array.isArray(v?.items) ? v.items : [];
          for (const p of list(await json('/api/v1/pedagogy/programmes'))) {
            if (!active) return;
            for (const id of [p?.id, p?.in_use?.id, p?.draft?.id]) if (typeof id === 'string') void (await get(`/api/v1/pedagogy/programmes/${id}`)).body?.cancel().catch(() => undefined);
          }
          for (const s of list(await json('/api/v1/pedagogy/honours/sections'))) {
            if (!active) return;
            const code = s?.section_code ?? s?.code;
            // every column the « Résultats de » filter offers (1re période… année), not only the year
            const cols = [...new Set(['TG', ...(Array.isArray(s?.columns) ? s.columns.map((c: {code?: unknown}) => c?.code).filter((c: unknown): c is string => typeof c === 'string') : [])])];
            for (const col of cols) {
              if (!active) return;
              if (typeof code === 'string') void (await get(`/api/v1/pedagogy/honours/section?section_code=${encodeURIComponent(code)}&column=${encodeURIComponent(col)}`)).body?.cancel().catch(() => undefined);
            }
            // robot de tous les rôles (01/01/2027): « Imprimer le palmarès / le tableau d’honneur » of the year — the copies the
            // server makes (same PDF), at most every 2 hours like the other documents
            if (typeof code === 'string' && (readMap(DOCS_KEY)[`honours:${code}`] ?? 0) < Date.now() - DOCS_EVERY_MS) {
              for (const kind of ['palmares', 'best']) void (await get('/api/v1' + pedagogyCopyPath({kind, section_code: code, column: 'TG'}))).body?.cancel().catch(() => undefined);
              const m = readMap(DOCS_KEY); m[`honours:${code}`] = Date.now(); writeMap(DOCS_KEY, m);
            }
          }
        }
        // the classes opened lately first (what the person is working on), then the others
        const recent = readMap(RECENT_KEY), docsAt = readMap(DOCS_KEY), now = Date.now();
        const ordered = [...classes.values()].sort((a, b) => (recent[b.class_id] ?? 0) - (recent[a.class_id] ?? 0));
        for (const c of ordered) {
          if (!active) return;
          const state = await json(`/api/v1/pedagogy/proclamations/state?class_id=${encodeURIComponent(c.class_id)}`);
          const over = (state?.columns ?? []).filter((x: {over: boolean}) => x.over).map((x: {code: string}) => x.code);
          // the screen opens on the 1st period: it is always kept, even before it is over
          const columns = [...new Set(['P1', ...over])];
          for (const url of pedagogyScreens(c.class_id, columns).slice(1)) void (await get(url)).body?.cancel().catch(() => undefined);
          // part 3: the ready copies of the documents (bulletins when the official model is ready, each proclamation list
          // of a period over, the fiche E13 of a 4e) — identical to the server's, printed offline from the device
          // Measured by the robot (11/12/2026): drawing every document of every class every 15 minutes saturated the server.
          // Only the classes the person is titular of or opened these 7 days, at most every 2 hours, and only the lists of
          // the periods proclaimed plus the last period over.
          const wanted = titular.has(c.class_id) || (recent[c.class_id] ?? 0) > now - RECENT_DAYS * 86_400_000;
          if (wanted && (docsAt[c.class_id] ?? 0) < now - DOCS_EVERY_MS) {
            const docs = (q: Record<string, string>) => '/api/v1' + pedagogyCopyPath({class_id: c.class_id, ...q});
            const avail = await json(`/api/v1/pedagogy/bulletins/availability?class_id=${encodeURIComponent(c.class_id)}`);
            if (avail?.ready) void (await get(docs({kind: 'bulletins'}))).body?.cancel().catch(() => undefined);
            const lists: string[] = (state?.columns ?? []).filter((x: {over: boolean; proclaimed: unknown}) => x.over && x.proclaimed).map((x: {code: string}) => x.code);
            if (over.length) lists.push(over[over.length - 1]);
            for (const col of [...new Set(lists)]) void (await get(docs({kind: 'proclamation', column: col}))).body?.cancel().catch(() => undefined);
            const e13 = await get(`/api/v1/pedagogy/e13?class_id=${encodeURIComponent(c.class_id)}`);
            if (e13.ok) { void e13.body?.cancel().catch(() => undefined); void (await get(docs({kind: 'e13'}))).body?.cancel().catch(() => undefined); }
            else void e13.body?.cancel().catch(() => undefined);
            docsAt[c.class_id] = Date.now(); writeMap(DOCS_KEY, docsAt);
          }
          if (over.includes('TG')) for (const url of [`/api/v1/pedagogy/deliberations/criteria?class_id=${encodeURIComponent(c.class_id)}`,
            `/api/v1/pedagogy/deliberations/preview?class_id=${encodeURIComponent(c.class_id)}`]) void (await get(url)).body?.cancel().catch(() => undefined);
        }
        // robot de tous les rôles (01/01/2027): the grade sheet of every course he teaches — he gives the marks in the
        // classroom, often without network; a sheet never opened online said « Fiche indisponible ». AFTER the pages and
        // documents of the classes (robot bulletins, 01/01/2027: done first, they delayed the printed copies).
        for (const {class_id, course_code} of sheets) {
          if (!active) return;
          const sheet = await json(`/api/v1/pedagogy/grades/sheet?${new URLSearchParams({class_id, course_code})}`);
          // every period tab of the sheet (« P1 »…): the current one at each pass, the others every 2 hours
          const tabs = [...new Set([sheet?.period?.code, ...((sheet?.periods ?? []) as {code?: string}[]).map(x => x?.code)].filter((x): x is string => typeof x === 'string'))];
          const others = (readMap(DOCS_KEY)[`sheets:${class_id}:${course_code}`] ?? 0) < Date.now() - DOCS_EVERY_MS;
          for (const period of others ? tabs : tabs.slice(0, 1)) {
            if (!active) return;
            void (await get(`/api/v1/pedagogy/grades/sheet?${new URLSearchParams({class_id, course_code, period})}`)).body?.cancel().catch(() => undefined);
          }
          if (others) { const m = readMap(DOCS_KEY); m[`sheets:${class_id}:${course_code}`] = Date.now(); writeMap(DOCS_KEY, m); }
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
