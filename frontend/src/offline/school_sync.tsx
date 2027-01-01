// School offline wiring (owner decision 2026-10-25): turns the outbox on for the signed-in school member, keeps the
// offline pack fresh (pupils + payable charges) while the network is there, and SPEAKS: recorded on this device, sent,
// refused by the server (with its reason). The status chip shows what is waiting.
import React, {useEffect, useRef, useState} from 'react';
import {toast} from 'sonner';
import {configureOutbox, listOutbox, savePack, subscribeOutbox, type OutboxState} from './outbox';
import {authorizedDevice, deviceLabel, sendSnapshot, snapshot} from './device_report';
import {listClassSelector, receiptOfflinePath} from '../api';
import {receiptWorkstationFormat} from '../platform/receipt_print';
import {DeviceOutbox} from './device_outbox';
import {dailyScreens, headcountScreens, enrollmentRegisterCopyPath, studentImportTemplateCopyPath, receiptQueuePage, RECEIPT_QUEUE_PAGE, registerScreen, sectionScreens, unpaidScreens, recoveryDetailScreens, feeSectionScreens} from './screen_copies';
import {DIRECTORY_PAGE, directoryPageUrl, type DirectoryYear, STUDENT_DETAIL_PAGE, studentDetailPageUrl, STUDENT_DOCUMENT_PAGE, studentDocumentPageUrl, FAMILY_PAGE, familyPageUrl, FAMILY_DETAIL_PAGE, familyDetailPageUrl} from './directory';

/** Daily screens kept on the device at the exact address each screen asks (owner mission 2026-12-02). Sequential, with
 *  a pause between requests (a phone stays responsive); stops as soon as the server stops answering — the previous copy
 *  stays usable. « Qui n'a pas payé ? » is refreshed every 30 minutes (mobile data), the rest every 10 minutes. */
export function useScreenCopies(token: string, yearId: string, permissions: string[]) {
  const perms = permissions.join(',');
  useEffect(() => {
    if (!yearId) return;
    let active = true, busy = false, lastUnpaid = 0, lastStudentDocuments = 0;
    const UNREACHABLE = new Error('unreachable');
    // An answer from the device copy (server silent) ends this round; the next round tries again.
    const get = async (url: string) => {
      if (!active || navigator.onLine === false) throw UNREACHABLE;
      const r = await fetch(url, {headers: {Authorization: 'Bearer ' + token}}).catch(() => null);
      if (!r || r.headers.has('X-EduSync-Cached-At') || r.headers.get('X-EduSync-Offline')) throw UNREACHABLE;
      await new Promise(res => setTimeout(res, 80));
      return r;
    };
    const copyScreen = async (path: string, first?: Response) => {
      const response = first ?? await get(path);
      const match = /^\/api\/v1\/effectifs\/(movements|deposits)\?/.exec(path);
      if (!response.ok || !match) { void response.body?.cancel().catch(() => undefined); return; }
      const page = await response.json().catch(() => null);
      if (!page || !Number.isInteger(page.limit) || page.limit <= 0) return;
      const query = new URLSearchParams(path.split('?')[1]);
      const capability = match[1] === 'movements' ? 'headcounts.movements.read' : 'contributions.register.read';
      for (let offset = page.limit; active && offset < page.total && offset < 40 * page.limit; offset += page.limit) {
        const copy = await get(registerScreen(capability, query.get('scope') ?? 'ALL', query.get('year_id') ?? undefined, offset));
        void copy.body?.cancel().catch(() => undefined);
        if (!copy.ok) break;
      }
    };
    const copySectionScreens = async (path: string, response: Response, id: string, permissions: string[]) => {
      const capability = new URL(path, location.origin).searchParams.get('capability') ?? '';
      const selector = await response.json().catch(() => null);
      for (const copy of sectionScreens(selector, id, capability, permissions)) await copyScreen(copy);
    };
    async function refresh() {
      if (busy || !active || navigator.onLine === false) return;
      busy = true;
      try {
        const p = perms.split(',');
        // FIRST, the directories (owner 2026-12-06, measured with a cut after 25 s): search, « Historique », the pupil and
        // agent records all answer from them, and they used to come after dozens of heavier copies — a real phone on a weak
        // network lost the connection before. Three or four small requests, done before anything else.
        let directoryDone = false;
        if (p.includes('students.read')) {
          for (let offset = 0; offset < 40 * DIRECTORY_PAGE; offset += DIRECTORY_PAGE) {
            const response = await get(directoryPageUrl(offset));
            const page = response.ok ? await response.json().catch(() => null) : null;
            if (!active) return;
            if (!page?.has_more) { directoryDone = !!page; break; }
          }
        }
        // 2026-12-08 (owner): the pupil and family records come RIGHT AFTER the directory — at the end of the round, a weak
        // network often cut before them and « open a pupil » asked for the network.
        if (p.includes('students.read')) {
          for (let offset = 0; offset < 320 * STUDENT_DETAIL_PAGE; offset += STUDENT_DETAIL_PAGE) {
            const page = await (await get(studentDetailPageUrl(offset))).json().catch(() => null);
            if (!active || !page?.has_more) break;
          }
        }
        if (p.includes('families.read')) {
          for (let offset = 0; offset < 80 * FAMILY_DETAIL_PAGE; offset += FAMILY_DETAIL_PAGE) {
            const page = await (await get(familyDetailPageUrl(offset))).json().catch(() => null);
            if (!active || !page?.has_more) break;
          }
        }
        if (p.includes('personnel.read')) void (await get('/api/v1/personnel?limit=200&offset=0')).body?.cancel().catch(() => undefined);
        for (const forExport of [false,true]) {
          if (!p.includes(forExport ? 'families.directory.export' : 'families.read')) continue;
          for (let offset = 0; offset < 40 * FAMILY_PAGE; offset += FAMILY_PAGE) {
            const response = await get(familyPageUrl(offset,forExport));
            const page = response.ok ? await response.json().catch(() => null) : null;
            if (!active || !page?.has_more) break;
          }
        }
        const needsYears = p.some(cap => ['headcounts.read','headcounts.movements.read','students.read','students.directory.export','enrollments.export','documents.student_import_template.export'].includes(cap));
        const years = needsYears ? await (async () => {
          const response = await get('/api/v1/settings/academic-years/selector');
          return response.ok ? await response.json().catch(() => null) : null;
        })() : null;
        if (p.includes('documents.student_import_template.export')) {
          const ids=[undefined,...(Array.isArray(years) ? years.map(year=>year.id) : [])];
          for (const id of ids) await copyScreen('/api/v1'+studentImportTemplateCopyPath(id));
        }
        const copiedCashSessions = new Set<string>();
        const copiedReceipts = new Set<string>();
        for (const url of dailyScreens(p, yearId)) {
          const r = await get(url); if (!active) return;
          if (r?.ok && url.startsWith('/api/v1/settings/structure/selector?')) {
            await copySectionScreens(url, r, yearId, p);
          } else if (r.ok && url.startsWith('/api/v1/finance/checkout/receipt-queue?')) {
            const queue = await r.json().catch(() => null);
            if (url === receiptQueuePage('ALL')) {
              let hasMore = queue?.has_more === true;
              for (let offset = RECEIPT_QUEUE_PAGE; active && hasMore && offset < 40 * RECEIPT_QUEUE_PAGE; offset += RECEIPT_QUEUE_PAGE) {
                const page = await get(receiptQueuePage('ALL', offset));
                hasMore = page.ok && (await page.json().catch(() => null))?.has_more === true;
              }
            }
            if (!p.includes('finance.receipts.print')) continue;
            for (const item of queue?.items ?? []) {
              if (!active) return;
              const id = item.payment_id;
              if (typeof id !== 'string' || !/^[0-9a-f-]{36}$/i.test(id) || copiedReceipts.has(id)) continue;
              const workstationFormat = receiptWorkstationFormat();
              const formats = workstationFormat ? [undefined, workstationFormat] : [undefined];
              for (const format of formats) {
                const copy = await get('/api/v1' + receiptOfflinePath(id, format));
                void copy.body?.cancel().catch(() => undefined);
              }
              copiedReceipts.add(id);
            }
          } else if (r.ok && (url === '/api/v1/finance/cash/current' || url.startsWith('/api/v1/finance/cash/sessions?'))) {
            const cash = await r.json().catch(() => null);
            const sessions: {id?: string}[] = cash?.items ?? (cash?.session ? [cash.session] : []);
            for (const {id} of sessions) {
              if (!active) return;
              if (!id || !/^[0-9a-f-]{36}$/i.test(id) || copiedCashSessions.has(id)) continue;
              const copy = await get(`/api/v1/finance/cash/${id}/journal`);
              void copy.body?.cancel().catch(() => undefined);
              copiedCashSessions.add(id);
            }
          } else await copyScreen(url, r);
        }
        if (p.includes('headcounts.read') || p.includes('headcounts.movements.read')) {
          for (const year of Array.isArray(years) ? years : []) {
            if (typeof year?.id !== 'string' || year.id === yearId) continue;
            for (const path of headcountScreens(p, year.id)) {
              const copy = await get(path);
              if (copy.ok && path.startsWith('/api/v1/settings/structure/selector?')) {
                await copySectionScreens(path, copy, year.id, p);
              } else await copyScreen(path, copy);
            }
          }
        }
        if (p.includes('enrollments.export')) {
          const registerYears=[undefined,...(Array.isArray(years) ? years.map(year=>year.id) : [])];
          for (const id of registerYears) await copyScreen('/api/v1'+enrollmentRegisterCopyPath(id));
        }
        if (p.includes('students.read') || p.includes('students.directory.export')) {
          const versions: DirectoryYear[] = [{}, {allYears:true}];
          for (const year of Array.isArray(years) ? years : []) {
            if (typeof year?.id === 'string') versions.push({academicYearId:year.id});
          }
          for (const forExport of [false,true]) {
            if (!p.includes(forExport ? 'students.directory.export' : 'students.read')) continue;
            for (const version of versions) {
              if (!forExport && directoryDone && !version.allYears && !version.academicYearId) continue;   // copied first, above
              for (let offset = 0; offset < 40 * DIRECTORY_PAGE; offset += DIRECTORY_PAGE) {
                const response = await get(directoryPageUrl(offset,version,forExport));
                const page = response.ok ? await response.json().catch(() => null) : null;
                if (!active || !page?.has_more) break;
              }
            }
          }
        }
        if (p.includes('finance.recovery.monthly.read') && Date.now() - lastUnpaid > 30 * 60_000) {
          const years = await (await get('/api/v1/settings/academic-years/selector'))?.json().catch(() => null);
          const start = (Array.isArray(years) ? years : []).find((y: any) => y.id === yearId)?.start_date;
          const fees = await (await get(`/api/v1/finance/recovery/fees?year_id=${yearId}`))?.json().catch(() => null);
          if (start && Array.isArray(fees?.items)) {
            for (const url of unpaidScreens(fees.items, yearId, start)) { const r = await get(url); void r?.body?.cancel().catch(() => undefined); if (!active) return; }
          }
          const classes = await (await get(`/api/v1/finance/recovery/classes?year_id=${yearId}`))?.json().catch(() => null);
          const sections = await (await get(`/api/v1/finance/recovery/sections?year_id=${yearId}`))?.json().catch(() => null);
          for (const url of recoveryDetailScreens(classes?.items ?? [], sections?.items ?? [], yearId, (Array.isArray(fees?.items) ? fees.items : []).map((f: {id: string}) => f.id))) {
            const r = await get(url); void r?.body?.cancel().catch(() => undefined); if (!active) return;
          }
          if (start && Array.isArray(fees?.items)) lastUnpaid = Date.now();
        }
        if (p.includes('finance.analysis.by_fee.read')) {
          const feeClasses = await (await get('/api/v1/settings/classes/selector?capability=finance.analysis.by_fee.read'))?.json().catch(() => null);
          for (const url of feeSectionScreens(Array.isArray(feeClasses) ? feeClasses : [])) {
            const r = await get(url); void r?.body?.cancel().catch(() => undefined); if (!active) return;
          }
        }
        // robot de tous les rôles (01/01/2027): « Portail parents » — the page of each class (codes, parents who entered)
        if (p.some(x => x.startsWith('parents.'))) {
          const list = await (await get('/api/v1/parents/classes'))?.json().catch(() => null);
          for (const c of (Array.isArray(list?.items) ? list.items : []) as {id?: string}[]) {
            if (typeof c.id !== 'string') continue;
            const r = await get(`/api/v1/parents/classes/${c.id}`); void r?.body?.cancel().catch(() => undefined); if (!active) return;
          }
        }
        if (p.includes('students.profile.print_pdf') && Date.now() - lastStudentDocuments > 60 * 60_000) {
          for (let offset = 0; offset < 320 * STUDENT_DOCUMENT_PAGE; offset += STUDENT_DOCUMENT_PAGE) {
            const response = await get(studentDocumentPageUrl(offset));
            const page = response.ok ? await response.json().catch(() => null) : null;
            if (!active || !page) break;
            if (!page.has_more) { lastStudentDocuments = Date.now(); break; }
          }
        }
        if (p.includes('personnel.read')) {
          const path = '/api/v1/personnel';
          const directory = await (await get(`${path}?limit=200&offset=0`)).json().catch(() => null);
          for (const {id} of directory?.items ?? []) {
            if (!active) return;
            if (typeof id !== 'string' || !/^[0-9a-f-]{36}$/i.test(id)) continue;
            const copy = await get(`${path}/${id}`);
            void copy.body?.cancel().catch(() => undefined);
          }
        }
      } catch { /* server unreachable: keep the previous copies */ } finally { busy = false; }
    }
    const first = setTimeout(refresh, 4000);
    const timer = setInterval(refresh, PACK_EVERY_MS);
    const online = () => { void refresh(); };
    window.addEventListener('online', online);
    return () => { active = false; clearTimeout(first); clearInterval(timer); window.removeEventListener('online', online); };
  }, [token, yearId, perms]);
}

const PACK_EVERY_MS = 10 * 60_000;
const SPEAKING_KINDS = new Set(['ENROLLMENT', 'PAYMENT', 'SALE', 'EXPENSE', 'CASH_OPEN', 'CASH_CLOSE', 'DEPOSIT', 'GRADE', 'CONDUCT', 'DECISION', 'REVERSAL', 'CASH_DAY_CLOSE']);
// marks: the grade sheet shows each row's state itself — one toast per mark would bury the teacher
const QUIET_WHEN_SENT = new Set(['GRADE']);
export function useSchoolOffline(session: {token: string; school: {id: string}; user: {id: string}; permissions: string[]}) {
  const tokenRef = useRef(session.token); tokenRef.current = session.token;
  useEffect(() => {
    configureOutbox(`${session.school.id}:${session.user.id}`, () => tokenRef.current);
    const sent = (e: Event) => { const d = (e as CustomEvent).detail; if (QUIET_WHEN_SENT.has(d?.kind)) return; toast.success(`Synchronisé : ${d.label}${d.receipt ? ` · reçu ${d.receipt}` : ''}`); };
    const synced = (e: Event) => { const d = (e as CustomEvent).detail; if (d.refused) toast.error(`${d.refused} opération(s) refusée(s) par le serveur à la synchronisation : touchez « à vérifier » en haut de l’écran pour voir la raison.`, {duration: 15000}); };
    // Screens that already speak offline (cash desk, enrollment, checkout, deposits) keep their own message; the others —
    // every school role since 2026-10-31 — get this one, so nobody believes an offline change is already on the server.
    const queued = (e: Event) => { const d = (e as CustomEvent).detail; if (!SPEAKING_KINDS.has(d?.kind)) toast.info(`Hors connexion : « ${d?.label ?? 'opération'} » enregistrée sur cet appareil`, {description: 'Elle sera envoyée automatiquement au retour du réseau.'}); };
    window.addEventListener('edusync:outbox-sent', sent); window.addEventListener('edusync:outbox-synced', synced); window.addEventListener('edusync:outbox-queued', queued);
    return () => { window.removeEventListener('edusync:outbox-sent', sent); window.removeEventListener('edusync:outbox-synced', synced); window.removeEventListener('edusync:outbox-queued', queued); };
  }, [session.school.id, session.user.id]);
  // 31/12/2026 (robot hors connexion): the school sees what THIS copy keeps — after each change of the queue (grouped),
  // when the network returns, and every 10 minutes. Only the caller's own queue; nothing is kept when offline.
  useEffect(() => {
    const scope = `${session.school.id}:${session.user.id}`;
    let timer: ReturnType<typeof setTimeout> | undefined, last: OutboxState | undefined, sentFor = '';
    const send = async () => {
      const rows = await listOutbox().catch(() => []);
      const body = snapshot(rows, last?.lastSync, authorizedDevice(scope), deviceLabel());
      const fingerprint = JSON.stringify(body);
      if (fingerprint === sentFor && navigator.onLine !== false) return;          // nothing new to tell
      await sendSnapshot(tokenRef.current, body, scope); sentFor = navigator.onLine === false ? '' : fingerprint;
    };
    const soon = () => { clearTimeout(timer); timer = setTimeout(() => void send(), 3000); };
    const off = subscribeOutbox(x => { last = x; soon(); });
    const every = setInterval(() => { sentFor = ''; void send(); }, PACK_EVERY_MS);
    window.addEventListener('online', soon);
    return () => { off(); clearTimeout(timer); clearInterval(every); window.removeEventListener('online', soon); };
  }, [session.school.id, session.user.id]);
  // Offline pack: downloaded in the background when online, refreshed every 10 minutes and after each synchronisation.
  useEffect(() => {
    if (!session.permissions.includes('finance.checkout.offline_cash')) return;
    const controller = new AbortController();
    let pulling = false;
    const pull = async () => { if (controller.signal.aborted || pulling || navigator.onLine === false) return;
      pulling = true;
      try { const r = await fetch('/api/v1/finance/checkout/offline-pack', {signal: controller.signal, headers: {Authorization: `Bearer ${tokenRef.current}`}});
        if (r.ok && r.headers.get('X-EduSync-Offline') !== 'pack') { const j = await r.json(); if (controller.signal.aborted) return; await savePack({generatedAt: j.generated_at, people: j.people, balances: j.balances, rhythms: j.rhythms ?? {}}); } }
      catch { /* offline: keep the previous pack */ } finally { pulling = false; } };
    const after = () => { void pull(); };
    window.addEventListener('online', after);
    void pull(); const t = setInterval(pull, PACK_EVERY_MS); window.addEventListener('edusync:outbox-synced', after);
    return () => { controller.abort(); window.removeEventListener('online', after); clearInterval(t); window.removeEventListener('edusync:outbox-synced', after); };
  }, [session.school.id, session.user.id, session.permissions.join(',')]);
}

// Reference data offline work needs (offline proof on a phone, 2026-10-31): the enrollment wizard reads the
// classes, the school years and the options. They were kept on the device only if « Élèves » had been opened online, so
// a phone that went offline first showed an empty class choice. They are now read in the background while the network
// is there, through the resilient fetch that keeps the school's read-only copy (same URLs as the screens).
// 2026-10-31 (every school role works offline): the same for the lists each role needs to work — the stock for the
// Intendant, the staff directory and assignment choices for whoever manages staff. Same URLs as the screens (defaults).
const OFFLINE_REFERENCE:[(p:string[])=>boolean,string[]][]=[
  [p=>p.includes('enrollments.create')||p.includes('enrollments.reenroll'),['/api/v1/settings/classes/selector','/api/v1/settings/academic-years/selector','/api/v1/settings/options/selector','/api/v1/schooling/enrollment-benefits']],
  // offline enrollment (owner, 2026-11-08): what a new pupil pays in each class, for the review step without network
  [p=>p.includes('enrollments.create'),['/api/v1/schooling/enrollments/offline-admission']],
  [p=>p.includes('inventory.stock.read'),['/api/v1/stewardship/dashboard','/api/v1/stewardship/stock','/api/v1/stewardship/sale-stock']],
  [p=>p.includes('inventory.stock.movements.read'),['/api/v1/stewardship/stock/movements']],
  [p=>p.includes('inventory.assets.read'),['/api/v1/stewardship/assets','/api/v1/stewardship/locations']],
  [p=>p.includes('inventory.counts.read'),['/api/v1/stewardship/counts']],
  [p=>p.includes('personnel.read'),['/api/v1/personnel?limit=200&offset=0']],
  [p=>p.includes('personnel.create')||p.includes('personnel.update'),['/api/v1/personnel/scope-options']],
  // Essential consultation is prepared before the network disappears. The server still applies the role and section
  // scope to every response; IndexedDB isolates the copy by school + identity and never stores the bearer token.
  [p=>p.includes('students.read'),['/api/v1/schooling/students?limit=200&offset=0']],
  [p=>p.includes('families.read'),['/api/v1/schooling/families?limit=50&offset=0']],
  [p=>p.includes('headcounts.read'),['/api/v1/effectifs/overview?scope=ALL','/api/v1/effectifs/counts?group_by=section&scope=ALL','/api/v1/effectifs/counts?group_by=class&scope=ALL']],
  [p=>p.includes('headcounts.movements.read'),['/api/v1/effectifs/movements?scope=ALL&limit=50&offset=0']],
  [p=>p.includes('finance.recovery.monthly.read'),['/api/v1/finance/recovery/monthly?currency=CDF','/api/v1/finance/recovery/monthly?currency=USD','/api/v1/finance/recovery/classes','/api/v1/finance/recovery/sections','/api/v1/finance/recovery/fees','/api/v1/finance/recovery/pilotage']],
  [p=>p.includes('finance.cash.other.read'),['/api/v1/finance/cash/day-summary']],
  [p=>p.includes('communications.read'),['/api/v1/communications/readiness','/api/v1/communications/history']],
  [p=>p.includes('audit.school.read'),['/api/v1/audit/events?limit=50']],
  [p=>p.includes('documents.history.read'),['/api/v1/documents/history?offset=0&limit=50&scope=school','/api/v1/documents/catalog']],
  [p=>p.includes('notifications.internal.read'),['/api/v1/notifications']],
];
export function useEnrollmentReference(session: {token: string; school: {id: string}; user: {id: string}; permissions: string[]}) {
  const tokenRef = useRef(session.token); tokenRef.current = session.token;
  const urls = OFFLINE_REFERENCE.filter(([allowed]) => allowed(session.permissions)).flatMap(([, list]) => list);
  const enrols = urls.join('|');
  useEffect(() => {
    if (!enrols) return; let stop = false;
    const warm = () => { if (stop || navigator.onLine === false) return;
      enrols.split('|').forEach(url => { void fetch(url, {headers: {Authorization: `Bearer ${tokenRef.current}`}}).catch(() => undefined); }); };
    const first = setTimeout(warm, 1500); const t = setInterval(warm, PACK_EVERY_MS); window.addEventListener('online', warm);
    return () => { stop = true; clearTimeout(first); clearInterval(t); window.removeEventListener('online', warm); };
  }, [session.school.id, session.user.id, enrols]);
}

// Prepare the default view even if the cashier never opens Finance before a cut.
export function useClassFinancePack(token: string, yearId: string, allowed: boolean) {
  useEffect(() => {
    if (!allowed || !yearId) return;
    let active = true;
    let busy = false;
    async function refresh() {
      if (busy || !active || navigator.onLine === false) return;
      busy = true;
      try {
        const classes = await listClassSelector(token, yearId, 'finance.recovery.monthly.read');
        // Measured 2026-12-02 (local copy of a real school, 35 classes): the loop stopped at the FIRST class answering an
        // error (an empty class), so only 31 of the 70 copies were made and the dollar view of most classes was missing
        // offline. A class that fails is skipped (tried again at the next refresh); only an unreachable server stops the
        // loop. A short pause between classes keeps the phone responsive while the copies are written.
        for (const currency of ['CDF', 'USD'] as const) {
          for (const item of classes) {
            if (!active || !navigator.onLine) return;
            const query = new URLSearchParams({class_id:item.id, currency, year_id:yearId});
            const result = await fetch('/api/v1/finance/recovery/class-offline-pack?'+query, {
              headers:{Authorization:'Bearer '+token}
            }).catch(() => null);
            if (!result || result.headers.has('X-EduSync-Cached-At') || result.headers.get('X-EduSync-Offline')) return;
            void result.body?.cancel().catch(() => undefined);
            await new Promise(r => setTimeout(r, 60));
          }
        }
      } catch { /* Keep the last successful copy until the next refresh. */ }
      finally { busy = false; }
    }
    const first = setTimeout(refresh, 2000);
    const timer = setInterval(refresh, PACK_EVERY_MS);
    window.addEventListener('online', refresh);
    return () => {
      active = false;
      clearTimeout(first);
      clearInterval(timer);
      window.removeEventListener('online', refresh);
    };
  }, [token, yearId, allowed]);
}

// Top bar (2026-10-31): the chip was written but rendered nowhere, and « Sur cet appareil » lived only in the Synchronisation
// module (administration). Every school member now sees what waits on the device and what the server refused, with the reason.
export function OutboxCenter() {
  const [open, setOpen] = useState(false);
  useEffect(() => { if (!open) return; const k = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); }; window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k); }, [open]);
  return <><OutboxChip onOpen={() => setOpen(true)}/>
    {open && <div className="ob-sheet" onClick={() => setOpen(false)}><div role="dialog" aria-modal="true" aria-label="Opérations sur cet appareil" onClick={e => e.stopPropagation()}>
      <button type="button" className="ob-close" aria-label="Fermer" onClick={() => setOpen(false)}>×</button><DeviceOutbox/></div></div>}</>;
}

export function OutboxChip({onOpen}: {onOpen?: () => void}) {
  const [s, setS] = useState<OutboxState>({pending: 0, conflicts: 0, syncing: false});
  useEffect(() => subscribeOutbox(setS), []);
  if (!s.pending && !s.conflicts) return null;
  const label = s.syncing ? `Synchronisation… ${s.pending}` : s.pending ? `${s.pending} en attente` : `${s.conflicts} à vérifier`;
  return <button type="button" className={`ob-chip${s.conflicts ? ' warn' : ''}${s.syncing ? ' busy' : ''}`} onClick={onOpen}
    title="Opérations enregistrées sur cet appareil, envoyées automatiquement dès que la connexion revient" aria-label={`Synchronisation : ${label}`}>
    <span aria-hidden="true">⟳</span>{label}{s.conflicts && s.pending ? <em>{s.conflicts} à vérifier</em> : null}</button>;
}
