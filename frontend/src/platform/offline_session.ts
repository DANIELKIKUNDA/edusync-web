import {enrollmentRegisterCopyPath} from '../offline/screen_copies';
import {receiptQueuePage, RECEIPT_QUEUE_PAGE, registerScreen, studentAccountScopePath} from '../offline/screen_copies';
import {readClassFollowup, readStudentAccount} from '../offline/class_followup';
import {DIRECTORY_PAGE, directoryPageUrl, studentDocumentPageUrl, STUDENT_DOCUMENT_PAGE, studentDetailPageUrl, STUDENT_DETAIL_PAGE, familyDetailPageUrl, FAMILY_DETAIL_PAGE, familyPageUrl, FAMILY_PAGE, filterDirectory, filterFamilies, filterReceiptQueue, filterSchoolRegister, filterStaffDirectory, keptDirectory, type DirectoryPage} from '../offline/directory';
import {searchCopies} from '../offline/organisation_copies';
import type {PlatformMe, SchoolLoginResult} from '../api';
import {clearPlatformSnapshots, platformSnapshot} from '../offline/store';

export type PlatformAuthState='ONLINE_AUTHENTICATED'|'OFFLINE_AUTHENTICATED_CACHED'|'AUTH_REQUIRED';
export type OfflineContextKind='PLATFORM'|'SCHOOL'|'ORGANISATION';

/* Offline policy (owner, 2026-12-28: « EduSync doit toujours s'ouvrir »): a device without network keeps opening on its copy
   for OFFLINE_DAYS after the last online validation (formerly 24 h for the platform, 7 days for a school). The copy only
   displays and keeps operations waiting: the server checks everything again at synchronisation.
   The stored context is display-only (identity, school, menu permissions): never a bearer or refresh token. It lives in
   localStorage so an installed app closed and reopened without network finds it again. Sign-out, a server revocation
   or a change of space erases it with every cached read. Offline, every write is refused before the network. */
export const OFFLINE_DAYS=30;
export const OFFLINE_POLICY:Record<OfflineContextKind,{ttlMs:number;storageKey:string;maxReads:number}>={
  // 31/12/2026 (robot hors connexion, plateforme): 40 copies were filled by one tour of the modules, so the first screens
  // opened were already pushed out when the network fell. The school keeps 1500.
  PLATFORM:{ttlMs:OFFLINE_DAYS*24*3600_000,storageKey:'edusync.platform.readonly-context',maxReads:400},
  // 2026-12-02: 400 screens (was 120) — the daily screens of every role plus « Qui n'a pas payé ? » per month and fee no longer
  // push each other out of the device copy (least recently written first).
  SCHOOL:{ttlMs:OFFLINE_DAYS*24*3600_000,storageKey:'edusync.school.readonly-context',maxReads:1500},
  // 2026-12-28: an organisation only reads; its dashboards, its schools and the class lists its policy opens.
  ORGANISATION:{ttlMs:OFFLINE_DAYS*24*3600_000,storageKey:'edusync.organisation.readonly-context',maxReads:1200},
};

type KnownPlatform={kind:'PLATFORM';scope:string;me:PlatformMe;at:number};
export type SchoolDisplayContext={school:SchoolLoginResult['school'];user:SchoolLoginResult['user'];permissions:string[]};
type KnownSchool={kind:'SCHOOL';scope:string;session:SchoolDisplayContext;at:number};
export type OrganisationDisplayContext={organisation:{id:string;code:string;name:string;role_label:string};user:{id:string;email:string;full_name:string}};
type KnownOrganisation={kind:'ORGANISATION';scope:string;session:OrganisationDisplayContext;sees?:string;at:number};
type Known=KnownPlatform|KnownSchool|KnownOrganisation;
export const OFFLINE_PLATFORM_TOKEN='offline-display-only';
export const OFFLINE_SCHOOL_TOKEN='offline-display-only';
export const OFFLINE_ORGANISATION_TOKEN='offline-display-only';
let known:Known|null=null;
let state:PlatformAuthState='AUTH_REQUIRED';
let lastRead:number|undefined;

function valid(v:any, kind:OfflineContextKind):boolean{
  if(typeof v?.scope!=='string' || typeof v?.at!=='number' || Date.now()-v.at>=OFFLINE_POLICY[kind].ttlMs)return false;
  if(kind==='PLATFORM')return !!v.me?.user?.id && Array.isArray(v.me.menu) && Array.isArray(v.me.permissions);
  if(kind==='ORGANISATION')return !!v.session?.user?.id && !!v.session?.organisation?.id;
  return !!v.session?.user?.id && !!v.session?.school?.id && Array.isArray(v.session.permissions);
}
function read(kind:OfflineContextKind):Known|null{
  const key=OFFLINE_POLICY[kind].storageKey;
  try{const v=JSON.parse(localStorage.getItem(key)||sessionStorage.getItem(key)||'null');
    if(v && valid(v,kind))return {...v,kind};
    if(v)localStorage.removeItem(key);                                         // expired: the context is not shown any more
  }catch{/* no usable local context */}
  return null;
}
/** Asks the browser never to empty this device's copy by itself when the phone lacks room. Silent in Chrome, Edge and Safari;
 *  Firefox would open a question, so it is not asked there. */
let protectedCopy=false;
function protectCopy(){
  if(protectedCopy||typeof navigator==='undefined'||/firefox/i.test(navigator.userAgent))return;
  protectedCopy=true;void navigator.storage?.persist?.().catch(()=>{});
}
function store(next:Known){
  known=next;protectCopy();
  for(const kind of Object.keys(OFFLINE_POLICY) as OfflineContextKind[]){
    const key=OFFLINE_POLICY[kind].storageKey;
    try{if(kind===next.kind)localStorage.setItem(key,JSON.stringify(next));else localStorage.removeItem(key);sessionStorage.removeItem(key)}catch{/* private mode: memory only */}
  }
  setPlatformAuthState('ONLINE_AUTHENTICATED');
}

/** Restores the most recently validated context still inside its own policy window. */
export function restoreOfflineContext():Known|null{
  const candidates=[read('PLATFORM'),read('SCHOOL'),read('ORGANISATION')].filter(Boolean) as Known[];
  known=candidates.sort((a,b)=>b.at-a.at)[0]||null;
  return known;
}
export const restorePlatformContext=()=>{restoreOfflineContext();return knownPlatform();};
export function rememberPlatformContext(me:PlatformMe){
  const same=known?.kind==='PLATFORM' && known.me.user.id===me.user.id;
  if(known && !same) void clearPlatformSnapshots().catch(()=>{});
  store({kind:'PLATFORM',scope:same?known!.scope:`platform:${crypto.randomUUID()}`,me,at:Date.now()});
}
export function rememberSchoolContext(session:SchoolDisplayContext){
  const same=known?.kind==='SCHOOL' && known.session.user.id===session.user.id && known.session.school.id===session.school.id && JSON.stringify([...known.session.permissions].sort())===JSON.stringify([...session.permissions].sort());
  if(known && !same) void clearPlatformSnapshots().catch(()=>{});
  const display={school:session.school,user:{id:session.user.id,email:session.user.email,full_name:session.user.full_name},permissions:[...session.permissions]};
  store({kind:'SCHOOL',scope:same?known!.scope:`school:${crypto.randomUUID()}`,session:display,at:Date.now()});
}
export function rememberOrganisationContext(session:OrganisationDisplayContext){
  const old=known?.kind==='ORGANISATION' && known.session.user.id===session.user.id && known.session.organisation.id===session.organisation.id && known.session.organisation.role_label===session.organisation.role_label?known:null;
  if(known && !old) void clearPlatformSnapshots().catch(()=>{});
  const {organisation:o,user:u}=session;
  store({kind:'ORGANISATION',scope:old?.scope??`organisation:${crypto.randomUUID()}`,sees:old?.sees,at:Date.now(),
    session:{organisation:{id:o.id,code:o.code,name:o.name,role_label:o.role_label},user:{id:u.id,email:u.email,full_name:u.full_name}}});
}
/** What the policy lets this person see today, read from the server. When it changes, every copy made under the former one is
 *  erased: a subject that was closed does not stay readable on the device. */
export function rememberOrganisationSight(subjects:readonly string[]){
  if(known?.kind!=='ORGANISATION'||state!=='ONLINE_AUTHENTICATED')return;
  const sees=[...subjects].sort().join(',');if(known.sees===sees)return;
  const changed=known.sees!==undefined;
  if(changed)void clearPlatformSnapshots().catch(()=>{});
  store({...known,sees,scope:changed?`organisation:${crypto.randomUUID()}`:known.scope});
}
/** Forgets every offline context (platform, school, organisation) and every cached read. */
export function clearPlatformContext(){known=null;lastRead=undefined;
  for(const {storageKey} of Object.values(OFFLINE_POLICY)){try{localStorage.removeItem(storageKey);sessionStorage.removeItem(storageKey)}catch{/* facultatif */}}
  void clearPlatformSnapshots().catch(()=>{});setPlatformAuthState('AUTH_REQUIRED');}
export const clearOfflineContext=clearPlatformContext;
export function getPlatformAuthState(){return state;}
export function setPlatformAuthState(next:PlatformAuthState){state=next;window.dispatchEvent(new CustomEvent('edusync:platform-auth',{detail:next}));}
/** `reconnect`: this device holds a copy but no usable sign-in any more; nobody withdrew the access. */
type SessionCheckState='idle'|'checking'|'interrupted'|'reconnect';
let sessionCheckState:SessionCheckState='idle';
const sessionCheckListeners=new Set<()=>void>();
export function getSessionCheckState(){return sessionCheckState;}
export function subscribeSessionCheck(listener:()=>void){
  sessionCheckListeners.add(listener);
  return ()=>{sessionCheckListeners.delete(listener)};
}
export function setSessionCheckState(next:SessionCheckState){
  if(sessionCheckState===next)return;
  sessionCheckState=next;
  sessionCheckListeners.forEach(listener=>listener());
}
export function platformLastRead(){return lastRead;}
/** Session reopened from the device while the browser is online: it must be checked again with the server (2026-11-15). */
export const CACHED_SESSION_RETRY_MS=20_000;
/** How long the session check waits for the server before using the device (slow networks, 2026-11-15). */
export const SESSION_CHECK_MS=30_000;
/** A device that knows nobody shows the sign-in after this delay; the check goes on and opens the space if the server confirms it. */
export const SIGN_IN_AFTER_MS=4_000;
export function shouldRetryCachedSession(){return state==='OFFLINE_AUTHENTICATED_CACHED'&&!!known&&(typeof navigator==='undefined'||navigator.onLine!==false);}
export function knownPlatform(){return known?.kind==='PLATFORM'?known:null;}
export function knownSchool(){return known?.kind==='SCHOOL'?known:null;}
export function knownContext(){return known;}

// No provider credentials, account/security responses, MFA secrets, exports,
// streams or files. Cache only a bounded JSON representation of approved reads.
export function cacheablePlatformPath(path:string){
  return /^\/api\/v1\/platform\/(dashboard(?:\/|$)|schools(?:\/|$)|schools-page$|school-openings$|organisations(?:\/|$)|billing\/(subscriptions|invoices|payments|catalog|trials)$|identities(?:\/|$)|team(?:\/|$)|audit(?:-log)?(?:\/|$)|inbox(?:\/|$)|messaging(?:\/|$)|notification-campaigns(?:\/|$)|system\/health(?:\/|$))/.test(path)
    && !/\/(config|stream|avatar|sessions|recovery|mfa)(?:\/|$)|\/export(?:[./]|$)/.test(path);
}
// School screens already consulted (lists, records, settings, finance reports). Never accounts / sessions / MFA,
// imports, exports, files, documents to print or streams.
export function cacheableSchoolPath(path:string){
  return (/^\/api\/v1\/(schooling|finance|personnel|settings|stewardship|effectifs|notifications|communications|audit|documents\/(?:history|catalog|student-import-template\/offline-copy)|sync\/status)(?:\/|$)/.test(path)
    || /^\/api\/v1\/access\/(me|dashboard)$/.test(path))
    // "finance/recovery" is business recouvrement, not account recovery. Authentication routes are outside the
    // allow-list already; excluding the word recovery here accidentally disabled every finance recovery screen offline.
    && (!/\/(stream|avatar|sessions|mfa|import|imports|exports?|download|files?|pdf|branding)(?:[./]|$)|\.(pdf|csv|xlsx?|zip)$/.test(path)
      // 2026-12-02: the CASH DESK sessions (« Caisses du mois ») are business data, not sign-in sessions — the word excluded
      // them too, so « Caisse » showed « pas disponible hors connexion » to the finance officer.
      || /^\/api\/v1\/finance\/cash\/sessions$/.test(path))
    // 2026-12-05: the HISTORY of import batches (a list to read) is kept; sending a file or a batch still needs the network.
    || /^\/api\/v1\/import\/batches\/(students|staff|finance-history)$/.test(path)
    // 11/12/2026: the paper bulletins of a class to recopy (« Reprise en cours d'année ») open without network
    || /^\/api\/v1\/pedagogy\/reprise$/.test(path)
    // 11/12/2026 (étape 3, « tout le module 100 % hors ligne »): every Pédagogie screen to READ opens from the device —
    // never a PDF (documents come with part 3) nor an action. offline/pedagogy_sync.ts prepares them in the background.
    || /^\/api\/v1\/pedagogy\/(referential(\/classes\/[^/]+)?|calendars|class-links|programmes(\/[0-9a-f-]{36})?|courses|teachers|teaching|my-teaching|conduct\/(classes|scale|week|class\/[0-9a-f-]{36})|attendance\/(day|settings|report|watch|callers|class\/[0-9a-f-]{36}|register\/[0-9a-f-]{36})|grades\/(sheet|progress|missing)|results\/(class|missing)|proclamations\/state|bulletins\/availability|deliberations\/(criteria|preview|repechage|repechage\/mine|second)|e13|model-changes(\/[0-9a-f-]{36})?|honours\/(sections|section)|documents\/offline-copy)$/.test(path)
    // 2026-12-08 (audit hors ligne des 13 rôles): screens to READ without network that the allow-list refused —
    // Surveillance (every role), Synchronisation, the school logo. Accès & rôles stays out (identities: tests/offline.test.ts). Changing them still needs the network.
    // 31/12/2026 (robot hors connexion): the school side of « Portail parents » (its list of classes).
    // 01/01/2027 (robot de tous les rôles): its « Rappels », « Ce qu’ils voient » and the page of each class too
    || /^\/api\/v1\/parents\/(classes|classes\/[0-9a-f-]{36}|reminders|settings)$/.test(path)
    // « Mon abonnement » of the school (what it owes, its invoices) — to read; paying still needs the network
    || /^\/api\/v1\/subscription\/account$/.test(path)
    || /^\/api\/v1\/(supervision\/incidents|sync\/(devices|outbox\/pending|conflicts|review-conflicts|installations|refusals)|documents\/branding\/logo)$/.test(path)
    // 01/01/2027: the lessons of « Demandez à EduSync » explain without network. Never a question nor its answer.
    || path==='/api/v1/questions/lessons';
}
// Largest answers kept on the device: the class packs and « Qui n'a pas payé ? » of a whole school (every pupil not in
// order, measured ≈ 300 KB for 480 pupils) — the default 256 KB dropped the latter silently (2026-12-02).
// The pupil directory too: a page of 200 pupils measured 283 KB and was dropped (2026-12-02).
// 11/12/2026 (étape 3, partie 3): the ready copy of a Pédagogie document (the bulletins of a whole class can weigh MB).
const DOCUMENT_COPIES=/\/pedagogy\/documents\/offline-copy$/;
const LARGE_READS=/\/(cash-days|accounts|reprise|referential|programmes|preview|class-offline-pack|direction-report|report-preview|journal|offline-copy|offline-details|contribution-register|schooling\/students|offline-export-rows)$/;
/** Every reading of the space of an organisation; never a PDF, the notifications of the phone, nor the account. */
export function cacheableOrganisationPath(path:string){
  return /^\/api\/v1\/organisation\/(me|schools|figures|money|results|attendance|work|evolution|alerts)(?:\/|$)/.test(path) && !/\.pdf$|\/seen$/.test(path);
}
export function cacheablePath(path:string, kind:OfflineContextKind|undefined=known?.kind){
  return kind==='PLATFORM'?cacheablePlatformPath(path):kind==='SCHOOL'?cacheableSchoolPath(path):kind==='ORGANISATION'?cacheableOrganisationPath(path):false;
}
export async function rememberPlatformRead(url:URL, response:Response, expectedScope:string|null=known?.scope||null){
  const context=known;
  if(!context || context.scope!==expectedScope || !response.ok || !cacheablePath(url.pathname,context.kind) || !response.headers.get('Content-Type')?.includes('application/json'))return;
  try{const body=await response.clone().text();if(body.length>(DOCUMENT_COPIES.test(url.pathname)?12_000_000:LARGE_READS.test(url.pathname)?2_000_000:256_000)||known?.scope!==expectedScope)return;await platformSnapshot(context.scope,url.pathname+url.search,body,OFFLINE_POLICY[context.kind].maxReads)}catch{/* caching must not block a live read */}
}
export async function cachedPlatformRead(url:URL, expectedScope:string|null=known?.scope||null):Promise<Response|null>{
  const context=known;
  if(!context || context.scope!==expectedScope || !cacheablePath(url.pathname,context.kind))return null;
  if(context.kind==='PLATFORM' && url.pathname==='/api/v1/platform/team/me')return new Response(JSON.stringify(context.me),{headers:{'Content-Type':'application/json','X-EduSync-Cached-At':String(context.at)}});
  try{let entry=await platformSnapshot(context.scope,url.pathname+url.search);
    if(!entry && context.kind==='ORGANISATION' && url.searchParams.has('q'))entry=await searchCopies(url.pathname,url.searchParams,path=>platformSnapshot(context.scope,path));
    if (context.kind==='SCHOOL' && url.pathname==='/api/v1/finance/recovery/followup') {
      const q=url.searchParams;
      const packKey=new URLSearchParams({class_id:q.get('class_id') || '',currency:q.get('currency') || 'CDF',year_id:q.get('year_id') || ''});
      const pack=await platformSnapshot(context.scope,'/api/v1/finance/recovery/class-offline-pack?'+packKey);
      if (pack && (!entry || pack.at>entry.at) && Date.now()-pack.at<OFFLINE_POLICY.SCHOOL.ttlMs) {
        const view=readClassFollowup(JSON.parse(pack.body),q.get('column'),q.get('cumulative')!=='false');
        if (view) entry={at:pack.at,body:JSON.stringify(view)};
      }
    }
    // L’annuaire reste interrogeable avec les filtres saisis sur l’appareil.
    if (!entry && context.kind==='SCHOOL' && context.session.permissions.includes('enrollments.export') &&
        url.pathname==='/api/v1/schooling/enrollment-register/offline-copy') {
      const year=url.searchParams.get('academic_year_id')||undefined;
      const section=url.searchParams.get('section_id'), cls=url.searchParams.get('class_id');
      const source=await platformSnapshot(context.scope,'/api/v1'+enrollmentRegisterCopyPath(year));
      if (source && Date.now()-source.at<OFFLINE_POLICY.SCHOOL.ttlMs) {
        const report=JSON.parse(source.body);
        if (Array.isArray(report.items)) {
          const items=report.items.filter((row:{section_id:string;class_id:string})=>(!section||row.section_id===section)&&(!cls||row.class_id===cls));
          entry={at:source.at,body:JSON.stringify({...report,items})};
        }
      }
    }
    const studentExport = url.pathname==='/api/v1/schooling/students/offline-export-rows';
    if (!entry && context.kind==='SCHOOL' && (url.pathname==='/api/v1/schooling/students' ||
        (studentExport && context.session.permissions.includes('students.directory.export')))) {
      let oldest=Infinity;
      const year={academicYearId:url.searchParams.get('academic_year_id')||undefined,allYears:url.searchParams.get('all_years')==='true'};
      let school: unknown;   // letterhead identity kept with the first page (owner, 2026-12-08)
      const all=await keptDirectory(async u=>{const e=await platformSnapshot(context.scope,u);if(!e||Date.now()-e.at>=OFFLINE_POLICY.SCHOOL.ttlMs)return null;oldest=Math.min(oldest,e.at);if(school===undefined)school=JSON.parse(e.body).school??null;return e.body},year,studentExport);
      if (all) {
        const result=filterDirectory(all,url.searchParams);
        entry={at:oldest,body:JSON.stringify(studentExport ? {...result,school_name:context.session.school.name,school} : result)};
      }
    }
    const familyExport = url.pathname==='/api/v1/schooling/families/offline-export-rows';
    if (!entry && context.kind==='SCHOOL' && (url.pathname==='/api/v1/schooling/families' ||
        (familyExport && context.session.permissions.includes('families.directory.export')))) {
      const pages: DirectoryPage[] = [];
      let oldest = Infinity;
      for (let offset = 0; offset < 40 * FAMILY_PAGE; offset += FAMILY_PAGE) {
        const snapshot = await platformSnapshot(context.scope, familyPageUrl(offset,familyExport));
        if (!snapshot || Date.now() - snapshot.at >= OFFLINE_POLICY.SCHOOL.ttlMs) break;
        const page = JSON.parse(snapshot.body) as DirectoryPage;
        if (!Array.isArray(page.items) || page.offset !== offset || typeof page.has_more !== 'boolean') break;
        pages.push(page);
        oldest = Math.min(oldest, snapshot.at);
        if (!page.has_more) break;
      }
      const filtered = filterFamilies(pages, url.searchParams);
      const school = (pages[0] as DirectoryPage & {school?: unknown} | undefined)?.school;   // letterhead identity (owner, 2026-12-08)
      if (filtered) entry = {at: oldest, body: JSON.stringify(familyExport ? {...filtered,school_name:context.session.school.name,school} : filtered)};
    }
    const studentDocument = /^\/api\/v1\/schooling\/students\/([0-9a-f-]{36})\/offline-copy$/i.exec(url.pathname);
    if (!entry && studentDocument && context.kind === 'SCHOOL' && context.session.permissions.includes('students.profile.print_pdf')) {
      for (let offset = 0; offset < 320 * STUDENT_DOCUMENT_PAGE; offset += STUDENT_DOCUMENT_PAGE) {
        const page = await platformSnapshot(context.scope, studentDocumentPageUrl(offset));
        if (!page || Date.now() - page.at >= OFFLINE_POLICY.SCHOOL.ttlMs) break;
        const data = JSON.parse(page.body) as DirectoryPage;
        if (!Array.isArray(data.items) || data.offset !== offset) break;
        const document = data.items.find(item => item.id === studentDocument[1]);
        if (document?.data) { entry = {at: page.at, body: JSON.stringify(document)}; break; }
        if (!data.has_more) break;
      }
    }
    const profilePath = /^\/api\/v1\/schooling\/(students|families)\/([0-9a-f-]{36})$/i.exec(url.pathname);
    if (!entry && profilePath && context.kind === 'SCHOOL') {
      const isStudent = profilePath[1] === 'students';
      const step = isStudent ? STUDENT_DETAIL_PAGE : FAMILY_DETAIL_PAGE;
      const pages = isStudent ? 320 : 80;
      const urlForPage = isStudent ? studentDetailPageUrl : familyDetailPageUrl;
      for (let offset = 0; offset < pages * step; offset += step) {
        const page = await platformSnapshot(context.scope, urlForPage(offset));
        if (!page || Date.now() - page.at >= OFFLINE_POLICY.SCHOOL.ttlMs) break;
        const data = JSON.parse(page.body) as DirectoryPage;
        if (!Array.isArray(data.items) || data.offset !== offset) break;
        const profile = data.items.find(item => item.id === profilePath[2]);
        if (profile) { entry = {at: page.at, body: JSON.stringify(profile)}; break; }
        if (!data.has_more) break;
      }
    }
    // Pupil record (owner, 2026-12-08: « il y a toujours des données qui nécessitent le réseau »): when its full copy was not
    // reached before the cut, the record opens from the pupil's line of the directory, already on the device (same rule as
    // the agent record below). Guardians and history appear at the return of the network.
    if (!entry && profilePath && profilePath[1] === 'students' && context.kind === 'SCHOOL') {
      for (let offset = 0; offset < 40 * DIRECTORY_PAGE; offset += DIRECTORY_PAGE) {
        const page = await platformSnapshot(context.scope, directoryPageUrl(offset));
        if (!page || Date.now() - page.at >= OFFLINE_POLICY.SCHOOL.ttlMs) break;
        const data = JSON.parse(page.body) as DirectoryPage;
        const row = (data.items ?? []).find((s: {id?: string}) => s.id === profilePath[2]);
        if (row) { entry = {at: page.at, body: JSON.stringify({guardians: [], enrollments: [], history: [], ...row})}; break; }
        if (!data.has_more) break;
      }
    }
    if (!entry && context.kind === 'SCHOOL' && url.pathname === '/api/v1/personnel') {
      const directory = await platformSnapshot(context.scope, '/api/v1/personnel?limit=200&offset=0');
      if (directory && Date.now() - directory.at < OFFLINE_POLICY.SCHOOL.ttlMs) {
        const filtered = filterStaffDirectory(JSON.parse(directory.body), url.searchParams);
        if (filtered) entry = {at: directory.at, body: JSON.stringify(filtered)};
      }
    }
    // Agent record (owner, 2026-12-06: « la fiche d'un agent ne s'affiche pas sans connexion »): the full record is copied
    // at the END of a preparation round, which a real phone on a weak network often does not reach before the cut. The
    // record then opens from the agent's line of the staff directory, already on the device.
    const agent = /^\/api\/v1\/personnel\/([0-9a-f-]{36})$/.exec(url.pathname);
    if (!entry && agent && context.kind === 'SCHOOL') {
      const directory = await platformSnapshot(context.scope, '/api/v1/personnel?limit=200&offset=0');
      const row = directory && Date.now() - directory.at < OFFLINE_POLICY.SCHOOL.ttlMs
        ? (JSON.parse(directory.body).items ?? []).find((s: {id?: string}) => s.id === agent[1]) : null;
      if (row) entry = {at: directory!.at, body: JSON.stringify({assignments: [], children: [], history: [], ...row})};
    }
    const register = /^\/api\/v1\/effectifs\/(movements|deposits)$/.exec(url.pathname);
    if ((!entry || Date.now() - entry.at >= OFFLINE_POLICY.SCHOOL.ttlMs) && register && context.kind === 'SCHOOL') {
      const movements = register[1] === 'movements';
      const capability = movements ? 'headcounts.movements.read' : 'contributions.register.read';
      const batch = movements ? 50 : 100;
      const items = [];
      let oldest = Infinity, total: number | undefined;
      for (let offset = 0; offset < 40 * batch; offset += batch) {
        const snapshot = await platformSnapshot(context.scope, registerScreen(capability,
          url.searchParams.get('scope') ?? 'ALL', url.searchParams.get('year_id') ?? undefined, offset));
        if (!snapshot || Date.now() - snapshot.at >= OFFLINE_POLICY.SCHOOL.ttlMs) break;
        const page = JSON.parse(snapshot.body);
        if (!Array.isArray(page.items) || page.offset !== offset || !Number.isInteger(page.total) ||
            (total !== undefined && page.total !== total)) break;
        total = page.total;
        oldest = Math.min(oldest, snapshot.at);
        items.push(...page.items);
        if (items.length >= page.total || !page.items.length) break;
      }
      if (total !== undefined) {
        const filtered = filterSchoolRegister(items, total, url.searchParams, movements);
        if (filtered) entry = {at: oldest, body: JSON.stringify(filtered)};
      }
    }
    if (!entry && context.kind === 'SCHOOL' && url.pathname === '/api/v1/finance/checkout/receipt-queue') {
      const pages = [];
      let oldest = Infinity;
      for (let offset = 0; offset < 40 * RECEIPT_QUEUE_PAGE; offset += RECEIPT_QUEUE_PAGE) {
        const snapshot = await platformSnapshot(context.scope, receiptQueuePage('ALL', offset));
        if (!snapshot || Date.now() - snapshot.at >= OFFLINE_POLICY.SCHOOL.ttlMs) break;
        const page = JSON.parse(snapshot.body);
        if (!Array.isArray(page.items) || typeof page.has_more !== 'boolean') break;
        pages.push(page);
        oldest = Math.min(oldest, snapshot.at);
        if (!page.has_more) break;
      }
      const filtered = filterReceiptQueue(pages, url.searchParams);
      if (filtered) entry = {at: oldest, body: JSON.stringify(filtered)};
    }
    const account=url.pathname.match(/^\/api\/v1\/finance\/reports\/students\/([0-9a-f-]{36})\/account$/);
    if (!entry && account && context.kind==='SCHOOL' && context.session.permissions.includes('students.account.read')) {
      const ttl = OFFLINE_POLICY.SCHOOL.ttlMs;
      const all = await keptDirectory(async path => {
        const snapshot = await platformSnapshot(context.scope, path);
        return snapshot && Date.now() - snapshot.at < ttl ? snapshot.body : null;
      });
      const pupil = all?.find(s => s.id === account[1]);
      if (pupil?.class_id && pupil.academic_year_id) {
        const access = await platformSnapshot(context.scope, studentAccountScopePath(pupil.academic_year_id));
        const allowed = access && Date.now() - access.at < ttl ? JSON.parse(access.body) : null;
        if (allowed?.school_wide || allowed?.classes?.some((item: {id: string}) => item.id === pupil.class_id)) {
          const copies = [];
          const currencies = [];
          let oldest = access!.at;
          for (const currency of ['CDF', 'USD']) {
            const params = new URLSearchParams({class_id: pupil.class_id, currency, year_id: pupil.academic_year_id});
            const pack = await platformSnapshot(context.scope, '/api/v1/finance/recovery/class-offline-pack?' + params);
            if (!pack || Date.now() - pack.at >= ttl) continue;
            const view = readStudentAccount(JSON.parse(pack.body), pupil);
            if (!view) continue;
            copies.push(view);
            currencies.push(currency);
            oldest = Math.min(oldest, pack.at);
          }
          if (copies.length) {
            entry = {at: oldest, body: JSON.stringify({...copies[0], class_copy_currencies: currencies,
              charges: copies.flatMap(copy => copy.charges), summary: copies.flatMap(copy => copy.summary)})};
          }
        }
      }
    }
    if(!entry||known?.scope!==expectedScope||Date.now()-entry.at>=OFFLINE_POLICY[context.kind].ttlMs)return null;lastRead=entry.at;
    window.dispatchEvent(new CustomEvent('edusync:platform-cache',{detail:entry.at}));
    return new Response(entry.body,{headers:{'Content-Type':'application/json','X-EduSync-Cached-At':String(entry.at)}});
  }catch{return null}
}
/* Files of the school the screens show (robot hors connexion, nuit du 31/12/2026: « Logo et impression » said « pas disponible
   hors connexion »). Only the files named here, small, kept in the same store as the other copies — erased with them. */
const SCHOOL_FILES=/^\/api\/v1\/documents\/branding\/logo$/;
export const isSchoolFile=(path:string)=>SCHOOL_FILES.test(path);
const FILE_MAX=1_500_000;
/** « Aucun logo » is an answer too: without network the screen says it again instead of « pas disponible ». */
export async function rememberNoSchoolFile(path:string):Promise<void>{
  const context=known;
  if(!context||context.kind!=='SCHOOL'||!SCHOOL_FILES.test(path))return;
  try{await platformSnapshot(context.scope,path+'#file',JSON.stringify({none:true}),OFFLINE_POLICY.SCHOOL.maxReads)}catch{/* never blocks */}
}
export async function rememberSchoolFile(path:string, file:Blob):Promise<void>{
  const context=known;
  if(!context||context.kind!=='SCHOOL'||!SCHOOL_FILES.test(path)||file.size>FILE_MAX)return;
  try{const bytes=new Uint8Array(await file.arrayBuffer());let raw='';for(let i=0;i<bytes.length;i+=0x8000)raw+=String.fromCharCode(...bytes.subarray(i,i+0x8000));
    await platformSnapshot(context.scope,path+'#file',JSON.stringify({type:file.type,data:btoa(raw)}),OFFLINE_POLICY.SCHOOL.maxReads)}catch{/* keeping a copy never blocks the screen */}
}
export async function keptSchoolFile(path:string):Promise<Response|null>{
  const context=known;
  if(!context||context.kind!=='SCHOOL'||!SCHOOL_FILES.test(path))return null;
  try{const entry=await platformSnapshot(context.scope,path+'#file');if(!entry)return null;const {type,data,none}=JSON.parse(entry.body) as {type:string;data:string;none?:boolean};
    if(none)return new Response(JSON.stringify({detail:'Aucun fichier'}),{status:404,headers:{'Content-Type':'application/json','X-EduSync-Cached-At':String(entry.at)}});
    return new Response(new Blob([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],{type}),{headers:{'Content-Type':type,'X-EduSync-Cached-At':String(entry.at)}})}catch{return null}
}
