import {cachedPlatformRead, cacheablePath, getPlatformAuthState, isSchoolFile, keptSchoolFile, knownContext, OFFLINE_PLATFORM_TOKEN, rememberNoSchoolFile, rememberPlatformRead, rememberSchoolFile, setPlatformAuthState} from './offline_session';
import {UserFacingError} from './errors';
import {applyLocalPayment, enqueueWrite, loadPack, offlineWriteKind, searchPack} from '../offline/outbox';
import {searchKept} from '../offline/platform_copies';
export type ConnectivityState='ONLINE'|'DEGRADED'|'SUSPECTED_OFFLINE'|'OFFLINE'|'RECOVERING';
type Snapshot={state:ConnectivityState;failures:number;successes:number;since:number;lastSuccess?:number;lastFailure?:number;failingSince?:number};
export const nativeFetch=globalThis.fetch.bind(globalThis);let snap:Snapshot={state:'ONLINE',failures:0,successes:0,since:Date.now(),lastSuccess:Date.now()};
const listeners=new Set<(s:Snapshot)=>void>();
/* Network detection (owner, 2026-11-01: « pas un système qui détecte en une seconde l’absence de connexion »). Networks in the
   DRC drop for a second or two all the time, and the browser's online/offline signal follows every drop. The pattern used by
   offline-first apps (heartbeat verification + hysteresis): the browser signal and a failed request are only HINTS; the app
   checks the server itself with short probes and declares « Hors ligne » only after OFFLINE_AFTER_FAILURES failures spread
   over at least OFFLINE_GRACE_MS. Coming back needs RECOVER_SUCCESSES answers in a row, so a single lucky probe on a dying
   network does not switch the app back and forth. During the check nothing is lost: payments keep their Idempotency-Key and
   go to the device outbox if the server cannot be reached. */
const HEALTH_TIMEOUT_MS=15_000;
const browserOffline=()=>typeof navigator!=='undefined'&&navigator.onLine===false;
export const OFFLINE_GRACE_MS=10_000, OFFLINE_AFTER_FAILURES=3, RECOVER_SUCCESSES=2;
function publish(next:Snapshot){const was=snap.state;snap=next;
  // Only a CONFIRMED loss puts the session in offline mode (cached reads, outbox); a suspicion does not.
  if(next.state==='OFFLINE'&&was!=='OFFLINE'&&knownContext()&&getPlatformAuthState()==='ONLINE_AUTHENTICATED')setPlatformAuthState('OFFLINE_AUTHENTICATED_CACHED');
  listeners.forEach(fn=>fn(getConnectivity()));window.dispatchEvent(new CustomEvent('edusync:connectivity',{detail:snap}))}
function success(){const now=Date.now();
  // Never confirmed offline (DEGRADED / SUSPECTED): one answer is enough. Confirmed offline: wait for RECOVER_SUCCESSES in a row.
  const confirmed=snap.state==='OFFLINE'||snap.state==='RECOVERING';const successes=confirmed?snap.successes+1:Math.min(snap.successes+1,3);
  const state:ConnectivityState=confirmed?(successes>=RECOVER_SUCCESSES?'ONLINE':'RECOVERING'):'ONLINE';
  publish({state,failures:0,successes,since:state===snap.state?snap.since:now,lastSuccess:now,lastFailure:snap.lastFailure});
  if(state==='RECOVERING')probeSoon(1_500)}
function serverUnavailable(){
  const now=Date.now();
  publish({state:'DEGRADED',failures:0,successes:0,since:snap.state==='DEGRADED'?snap.since:now,lastSuccess:snap.lastSuccess,lastFailure:now});
  probeSoon(2_500);
}
function failure(){const now=Date.now();const failures=snap.failures+1;const failingSince=snap.failingSince??now;
  let state:ConnectivityState;
  if(snap.state==='OFFLINE'||snap.state==='RECOVERING')state='OFFLINE';            // already confirmed: a failed recovery goes straight back
  else if(failures>=OFFLINE_AFTER_FAILURES&&now-failingSince>=OFFLINE_GRACE_MS)state='OFFLINE';
  else state=failures===1?'DEGRADED':'SUSPECTED_OFFLINE';
  publish({state,failures,successes:0,since:state===snap.state?snap.since:now,lastSuccess:snap.lastSuccess,lastFailure:now,failingSince});
  if(state==='DEGRADED'||state==='SUSPECTED_OFFLINE')probeSoon(2_500)}
/** True while the network is suspected but not yet confirmed lost: requests fail fast (no retry wait) and fall back to the device. */
function suspected(){return (typeof navigator!=='undefined'&&navigator.onLine===false)||snap.state==='SUSPECTED_OFFLINE'||snap.state==='OFFLINE'}
/** Local-only routing starts on an explicit browser disconnect or a confirmed service outage. */
function confirmedOffline(){
  if(!knownContext())return false;
  return snap.state==='OFFLINE'||browserOffline();
}
const sleep=(ms:number)=>new Promise(r=>setTimeout(r,ms));
export const REMEMBER_BUDGET_MS=1500;
function retryable(input:RequestInfo|URL,init?:RequestInit){const method=(init?.method||((input as Request)?.method)||'GET').toUpperCase();if(method==='GET'||method==='HEAD')return true;const h=new Headers(init?.headers);return h.has('Idempotency-Key')}
/* Owner, 2026-11-15: « Hors connexion » shown while online, cleared only by signing out. Root cause: the background renewal
   called refreshAccessSession() WITHOUT any time limit. On a network that silently stops answering (or a tab frozen by
   Chrome) that request never settled while HOLDING the origin-wide lock, so every later session check waited for the lock
   forever. Every renewal now has its own time limit, and waiting for the lock can be abandoned by the caller. */
export const REFRESH_TIMEOUT_MS=30_000;   // slow networks: a TLS handshake alone took 8 s (2026-11-15)
function limited(signal?:AbortSignal){
  const ctl=new AbortController();const timer=setTimeout(()=>ctl.abort(),REFRESH_TIMEOUT_MS);
  const stop=()=>ctl.abort();
  if(signal){if(signal.aborted)ctl.abort();else signal.addEventListener('abort',stop,{once:true})}
  return {signal:ctl.signal,done:()=>{clearTimeout(timer);signal?.removeEventListener('abort',stop)}};
}
async function doRefresh(signal?:AbortSignal){
  const t=limited(signal);
  const request=()=>nativeFetch('/api/v1/auth/refresh',{method:'POST',credentials:'include',cache:'no-store',signal:t.signal});
  try{
    let r:Response;
    try{r=await request()}
    catch(error){
      if(t.signal.aborted||browserOffline())throw error;
      await sleep(350);
      r=await request();
    }
    if([502,503,504].includes(r.status)){
      void r.body?.cancel().catch(()=>{});
      await sleep(350);
      r=await request();
    }
    // A request frozen by Chrome may resume with the preceding cookie after another tab/PWA has rotated it. The server
    // deliberately keeps the device session alive; retry once so the browser sends its current cookie.
    if(r.status===409&&r.headers.get('X-EduSync-Session')==='STALE_REFRESH'){
      void r.body?.cancel().catch(()=>{});await sleep(120);r=await request();
      if(r.status===409&&r.headers.get('X-EduSync-Session')==='STALE_REFRESH'){
        // A cookie left behind by the former rotation may never catch up. The identity service then says so, with its cause
        // (session_refusal.ts decides what it means); network errors remain retryable.
        const identity=await nativeFetch('/api/v1/auth/contexts',{credentials:'include',cache:'no-store',signal:t.signal});
        if(identity.status===401){void r.body?.cancel().catch(()=>{});return new Response(await identity.text(),{status:401,headers:{'Content-Type':'application/json'}})}
        void identity.body?.cancel().catch(()=>{});
      }

    }
    // The body is read INSIDE the time limit: a response whose headers arrived but whose body stalls must not hang the caller.
    const body=await r.text();
    return new Response(body,{status:r.status,statusText:r.statusText,headers:r.headers});
  }finally{t.done()}
}
/** One refresh at a time across Chrome tabs and the installed PWA (Web Locks is origin-wide). The caller's signal also
 *  abandons the WAIT for the lock: a check that gives up never stays queued behind a stuck renewal. */
export async function refreshAccessSession(signal?:AbortSignal):Promise<Response>{
  const locks=typeof navigator!=='undefined'?navigator.locks:undefined;
  if(!locks)return doRefresh(signal);
  const deadline=limited(signal);
  try{return await locks.request('edusync-session-refresh',{signal:deadline.signal},()=>doRefresh(deadline.signal))}
  finally{deadline.done()}
}
let refreshing:Promise<string|null>|null=null;async function renewAccess(){if(refreshing)return refreshing;refreshing=(async()=>{try{let r=await refreshAccessSession();
  // A renewal sent before a sleep may carry an old session key (2026-11-15): one more try with the current key before
  // concluding anything; a real end of session fails again.
  if(r.status===401)r=await refreshAccessSession();if(!r.ok){/* the space of the session may have been withdrawn: the app checks the other spaces of the identity */if(r.status===401)window.dispatchEvent(new CustomEvent('edusync:space-check'));return null}const data=await r.json();const token=String(data.access_token||'');if(token){setPlatformAuthState('ONLINE_AUTHENTICATED');window.dispatchEvent(new CustomEvent('edusync:token-refreshed',{detail:{token,scope:data.scope}}));return token}return null}catch{return null}finally{refreshing=null}})();return refreshing}
/* Write activity (POST/PUT/PATCH/DELETE to the API): what the status chip reports to the user.
   Nothing is queued offline here; a failed write is reported as not sent. */
export type WriteActivity={pending:number;retrying:boolean;last:'none'|'ok'|'failed';at:number};
let activity:WriteActivity={pending:0,retrying:false,last:'none',at:0};
const activityListeners=new Set<(a:WriteActivity)=>void>();
function setActivity(patch:Partial<WriteActivity>){activity={...activity,...patch};activityListeners.forEach(fn=>fn({...activity}))}
export function subscribeActivity(fn:(a:WriteActivity)=>void){activityListeners.add(fn);fn({...activity});return()=>{activityListeners.delete(fn)}}
function isWrite(input:RequestInfo|URL,init?:RequestInit){const method=(init?.method||((input as Request)?.method)||'GET').toUpperCase();const url=typeof input==='string'?input:input instanceof URL?input.toString():input.url;return !['GET','HEAD','OPTIONS'].includes(method)&&url.includes('/api/')&&!url.includes('/auth/')&&!/\/api\/v1\/questions$/.test(url)/* a question writes nothing */}
/* Unknown outcome protection: when a write ended without any response (connection cut), the server may
   have committed it. Re-sending the exact same request within 10 minutes reuses the same Idempotency-Key,
   so the server answers with the recorded result instead of creating a duplicate (payment, enrolment...). */
const UNKNOWN_OUTCOME_MS=10*60_000;const unknownOutcome=new Map<string,{key:string;at:number}>();
function writeSignature(input:RequestInfo|URL,init?:RequestInit){const body=init?.body;if(typeof body!=='string')return null;const method=(init?.method||'POST').toUpperCase();const url=typeof input==='string'?input:input instanceof URL?input.toString():input.url;return `${method} ${url} ${body}`}
function withRememberedKey(input:RequestInfo|URL,init:RequestInit|undefined,sig:string|null):RequestInit|undefined{if(!sig||!init)return init;const h=new Headers(init.headers);if(!h.has('Idempotency-Key'))return init;const now=Date.now();for(const [k,v] of unknownOutcome)if(now-v.at>UNKNOWN_OUTCOME_MS)unknownOutcome.delete(k);const prev=unknownOutcome.get(sig);if(prev){h.set('Idempotency-Key',prev.key);return {...init,headers:h}}return init}
export function isEduSyncApi(input:RequestInfo|URL):boolean {
  const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
  const url = new URL(raw, window.location.origin);
  return url.origin === window.location.origin && url.pathname.startsWith('/api/');
}
async function resilientApiFetch(input:RequestInfo|URL,init?:RequestInit):Promise<Response>{
// Third-party SDK requests retain their own credentials, errors and retry rules.
// In particular Firebase must never receive EduSync's credentials/include or MFA replay.
if (!isEduSyncApi(input)) return nativeFetch(input, init);
const write=isWrite(input,init);const sig=write?writeSignature(input,init):null;init=withRememberedKey(input,init,sig);if(write)setActivity({pending:activity.pending+1});let ok=false;try{const r=await attempt(input,init,write);ok=r.status<500;if(sig)unknownOutcome.delete(sig);return r}catch(e){const key=init?new Headers(init.headers).get('Idempotency-Key'):null;if(sig&&key)unknownOutcome.set(sig,{key,at:Date.now()});throw e}finally{if(write)setActivity({pending:Math.max(0,activity.pending-1),retrying:false,last:ok?'ok':'failed',at:Date.now()})}}
export async function resilientFetch(input:RequestInfo|URL,init?:RequestInit):Promise<Response>{
  if(!isEduSyncApi(input))return nativeFetch(input,init);
  const url=new URL(typeof input==='string'?input:input instanceof URL?input.href:input.url,window.location.origin);
  const method=(init?.method||(input instanceof Request?input.method:'GET')).toUpperCase();
  const scope=knownContext()?.scope||null;
  const read=method==='GET';
  const offline=confirmedOffline();
  const school=knownContext()?.kind==='SCHOOL';
  const replay=new Headers(init?.headers??(input instanceof Request?input.headers:undefined)).get('X-EduSync-Replay')==='outbox';
  // School space (owner decision 2026-10-25): enrollment, re-enrollment and payments do not depend on the network —
  // the write is kept in the device outbox with its Idempotency-Key and replayed later. The platform stays read-only.
  const headers=new Headers(init?.headers??(input instanceof Request?input.headers:undefined));
  const provisional=headers.get('Authorization')===`Bearer ${OFFLINE_PLATFORM_TOKEN}`;
  const hasKey=!!headers.get('Idempotency-Key');
  // Only a JSON operation carrying its Idempotency-Key is kept: the replay must be recognised by the server (a file upload
  // or an operation without key cannot be replayed safely).
  const queueable=school && !read && !replay && !!offlineWriteKind(url.pathname) && hasKey && (typeof init?.body==='string' || (!(input instanceof Request)&&init?.body==null));
  if((offline||provisional) && queueable)return queueWrite(url,method,init);
  if(offline && !['GET','HEAD','OPTIONS'].includes(method) && !/\/auth\/(refresh|logout)$/.test(url.pathname))
    throw new UserFacingError(school?'Hors connexion : cette action demande le réseau (comptes et accès, rôles, mots de passe, imports). Le reste de votre travail continue sans connexion.':'Hors connexion — lecture seule. Cette action nécessite une connexion au serveur.','OFFLINE_READ_ONLY');
  if((offline||provisional) && read && !/\/auth\//.test(url.pathname)){
    const local=school?await packRead(url):null;if(local)return local;
    const file=school&&isSchoolFile(url.pathname)?await keptSchoolFile(url.pathname):null;if(file)return file;
    const cached=await cachedPlatformRead(url,scope);if(cached)return cached;
    // a platform search without network: looked for in the complete list kept for the same filters (platform_copies.ts)
    if(!school&&url.pathname.startsWith('/api/v1/platform/')&&url.searchParams.get('q')){
      const plain=new URL(url.href);const term=plain.searchParams.get('q')||'';plain.searchParams.delete('q');
      const kept=await cachedPlatformRead(plain,scope);const body=kept?await kept.json().catch(()=>null):null;
      const found=body?searchKept(body,term,plain.searchParams.has('limit')):null;
      if(found)return new Response(JSON.stringify(found),{status:200,headers:{'Content-Type':'application/json','X-EduSync-Cached-At':kept!.headers.get('X-EduSync-Cached-At')||''}});
    }
    // 2026-12-02: never « session » here — the screen boundary turned that word into « Votre session a expiré » while
    // the session was fine and only the server was silent.
    if(provisional&&!offline)throw new UserFacingError('Le serveur ne répond pas et cette donnée n’est pas encore copiée sur cet appareil. Elle s’affichera dès le retour du réseau.','OFFLINE_NOT_CACHED');
    // 2026-12-08: accounts and rights are never kept on a device (security) — say so instead of a vague « not available ».
    if(school&&/^\/api\/v1\/access\/(?!me$|dashboard$)/.test(url.pathname))throw new UserFacingError('Accès & rôles demande la connexion : pour la sécurité, les comptes et les droits ne sont jamais gardés sur l’appareil. Le reste de votre travail continue sans connexion.','OFFLINE_NOT_CACHED');
    // robot des deux caissiers (01/01/2027): the plans of a pupil are followed with the network — say it where the cashier reads
    if(school&&/^\/api\/v1\/finance\/checkout\/anticipation-plans\//.test(url.pathname))throw new UserFacingError('Plans anticipés : ils se suivent avec le réseau. L’encaissement des frais marche hors connexion, et le serveur revérifie tout au retour.','OFFLINE_NOT_CACHED');
    throw new UserFacingError('Cette donnée n’est pas disponible hors connexion. Réessayez au retour du réseau.','OFFLINE_NOT_CACHED');
  }
  if(provisional)throw new UserFacingError('Cette action demande la connexion au serveur. Réessayez dans un instant.','SESSION_RESTORING');
  try{const response=await resilientApiFetch(input,init);
    // Session still being taken back (device context, renewal not yet through): a refused read is answered from the device
    // rather than shown as an error; the session check finishes in the background.
    if(read&&response.status===401&&getPlatformAuthState()==='OFFLINE_AUTHENTICATED_CACHED'&&scope&&cacheablePath(url.pathname)){
      const local=school?await packRead(url):null;if(local)return local;
      const cached=await cachedPlatformRead(url,scope);if(cached)return cached;
    }
    // 401 here: the renewal just failed too. The operation is kept with its key and sent after the reconnection.
    if([401,502,503,504].includes(response.status)&&queueable)return queueWrite(url,method,init);
    if(read&&response.status>=500&&scope&&knownContext()?.scope===scope&&cacheablePath(url.pathname)){
      const local=school?await packRead(url):null;if(local)return local;
      const cached=await cachedPlatformRead(url,scope);if(cached)return cached;
    }
    // 10/12/2026 (robot bulletins: pages « loading » forever while the server had answered in milliseconds): the copy kept
    // on the device for offline work never holds the answer back — it has 1.5 s, then the screen shows the answer and the
    // copy finishes in the background.
    if(read&&school&&isSchoolFile(url.pathname)){if(response.ok)void response.clone().blob().then(b=>rememberSchoolFile(url.pathname,b)).catch(()=>undefined);else if(response.status===404)void rememberNoSchoolFile(url.pathname);}
    if(read)await Promise.race([rememberPlatformRead(url,response,scope).catch(()=>undefined),sleep(REMEMBER_BUDGET_MS)]);return response;}
  catch(error){
    // Connection lost during the write: the server may or may not have it — replaying the SAME key later is safe.
    // One failed request is not a lost network: the operation is kept / the read is answered from the device, but the whole
    // session switches to offline mode only when the probes confirm it (failure() → OFFLINE → publish).
    if(queueable && !(error instanceof UserFacingError))return queueWrite(url,method,init);
    if(read&&school&&isSchoolFile(url.pathname)){const file=await keptSchoolFile(url.pathname);if(file)return file;}
    if(read && scope && knownContext()?.scope===scope && cacheablePath(url.pathname)){
    const local=school?await packRead(url):null;if(local)return local;
    const cached=await cachedPlatformRead(url,scope);if(cached)return cached;
  }throw error;}
}
/** Synthetic 202 « recorded on this device » answer; callers test `offline_queued`. */
async function queueWrite(url:URL,method:string,init?:RequestInit):Promise<Response>{
  const body=typeof init?.body==='string'?init.body:'{}';
  const key=new Headers(init?.headers).get('Idempotency-Key')||crypto.randomUUID();
  const op=await enqueueWrite(url.pathname,method,body,key,new Headers(init?.headers).get('If-Match'));
  window.dispatchEvent(new CustomEvent('edusync:outbox-queued',{detail:{label:op.label,kind:op.kind}}));
  try{const b=JSON.parse(body);
    // collect-with-fund (robot des deux caissiers, 01/01/2027): the same body — the fees are paid on the device too (the
    // surplus never counts on a fee: applyLocalPayment stops at each remaining), so the month is not collected a second time
    if(/\/finance\/checkout\/collect(-with-fund)?$/.test(url.pathname))await applyLocalPayment(b.enrollment_id,b.charge_ids??[],b.amount);
    if(/\/finance\/checkout\/family-collect$/.test(url.pathname))for(const l of b.lines??[])await applyLocalPayment(l.enrollment_id,l.charge_ids??[],l.amount);
  }catch{/* local copy only */}
  return new Response(JSON.stringify({offline_queued:true,operation_id:op.id,label:op.label,queued_at:op.createdAt,receipt_number:null,allocations:[]}),{status:202,headers:{'Content-Type':'application/json'}});
}
/** Offline answers for the cash desk from the offline pack (pupils of the year + payable charges, updated locally). */
async function packRead(url:URL):Promise<Response|null>{
  const pack=await loadPack().catch(()=>null);if(!pack)return null;
  const json=(v:unknown)=>new Response(JSON.stringify(v),{status:200,headers:{'Content-Type':'application/json','X-EduSync-Offline':'pack'}});
  if(url.pathname==='/api/v1/finance/checkout/search')return json({items:searchPack(pack,url.searchParams.get('q')||'')});
  const m=url.pathname.match(/^\/api\/v1\/finance\/checkout\/balance\/([0-9a-f-]{36})$/);if(m)return json({items:pack.balances[m[1]]??[],rhythm:pack.rhythms?.[m[1]]??null});
  // « Action conseillée » offline (proof on a phone, 2026-10-31): same order as the server — the oldest charge that may be
  // paid now (sequential eligibility kept in the pack). The admission bundle needs the server and is not guessed here; the
  // server re-checks everything when the payment is replayed.
  const rec=url.pathname.match(/^\/api\/v1\/finance\/checkout\/recommended\/([0-9a-f-]{36})$/);
  if(rec){const due=(pack.balances[rec[1]]??[]).find((c:any)=>c.eligible&&Number(c.remaining)>0);
    return json(due?{ready:true,kind:'ECHEANCE',label:due.label,currency:due.currency,allocations:[{charge_id:due.id,amount:String(due.remaining)}],total:String(due.remaining)}
      :{ready:false,reason:'Aucun frais payable dans la copie de cet appareil.',allocations:[],total:'0'});}
  return null;
}
async function fetchWithinBudget(input:RequestInfo|URL,init:RequestInit|undefined,ms:number):Promise<Response>{
  const controller=new AbortController();
  const caller=init?.signal??(input instanceof Request?input.signal:undefined);
  const signal=caller?AbortSignal.any([caller,controller.signal]):controller.signal;
  const timer=window.setTimeout(()=>controller.abort(),ms);
  try{return await nativeFetch(input,{...init,credentials:init?.credentials??'include',signal})}
  finally{clearTimeout(timer)}
}

async function attempt(input:RequestInfo|URL,init:RequestInit|undefined,write:boolean):Promise<Response>{
  const max=retryable(input,init)&&!suspected()?3:1;
  const caller=init?.signal??(input instanceof Request?input.signal:undefined);
  const url=typeof input==='string'?input:input instanceof URL?input.href:input.url;
  let last:unknown;
  for(let i=0;i<max;i++){
    if(i>0&&write)setActivity({retrying:true});
    const ms=12_000+8_000*i;
    try{
      let requestInit=init;
      let response=await fetchWithinBudget(input,requestInit,ms);
      if(response.status===401&&!url.includes('/auth/login')&&!url.includes('/auth/refresh')){
        const token=await renewAccess();
        if(token){
          const headers=new Headers(init?.headers??(input instanceof Request?input.headers:undefined));
          headers.set('Authorization',`Bearer ${token}`);
          requestInit={...init,headers,credentials:'include'};
          response=await fetchWithinBudget(input,requestInit,ms);
        }
      }
      response=await withStepUp(response,input,requestInit,ms);
      if(response.status===403&&response.headers.get('X-EduSync-Space')==='WITHDRAWN')window.dispatchEvent(new CustomEvent('edusync:space-check'));
      if(response.status<500){success();return response}
      serverUnavailable();
      if(i===max-1||[502,503,504].includes(response.status))return response;
    }catch(error){
      if(caller?.aborted)throw error;
      last=error;
      failure();
      if(browserOffline())break;
    }
    if(i<max-1)await sleep([1200,2600][i]+Math.random()*500);
  }
  throw last instanceof Error?last:new Error('network');
}
/* Step-up (owner decision 2026-10-13): a sensitive platform action answered 403 MFA_STEP_UP_REQUIRED asks the user for a
   code (dialog registered by Atelier Pro), then the same request is sent again (same Idempotency-Key, nothing doubled). */
type StepUpHandler=()=>Promise<boolean>;let stepUpHandler:StepUpHandler|null=null;let stepUpPending:Promise<boolean>|null=null;
export function setStepUpHandler(h:StepUpHandler|null){stepUpHandler=h}
async function withStepUp(r:Response,input:RequestInfo|URL,init:RequestInit|undefined,ms:number):Promise<Response>{
  if(r.status!==403||!stepUpHandler)return r;
  let code='';try{code=(await r.clone().json())?.detail?.code||''}catch{return r}
  if(code!=='MFA_STEP_UP_REQUIRED')return r;
  stepUpPending??=stepUpHandler().finally(()=>{stepUpPending=null});
  if(!(await stepUpPending))return new Response(JSON.stringify({detail:'Action non effectuée : la confirmation par code a été annulée.'}),{status:403,headers:{'Content-Type':'application/json'}});
  return fetchWithinBudget(input,{...init,credentials:'include'},ms);
}
let installed=false;
export function installResilientFetch(){
  globalThis.fetch=resilientFetch as typeof fetch;
  startHealthProbe();
  if(!installed){installed=true;
    // The browser signal is a hint, never the verdict: it starts a check, the probes decide.
    window.addEventListener('offline',()=>{failure();probeSoon(0)});
    window.addEventListener('online',()=>{
      // A native `online` event is still only a hint, but combined with one successful health request it is sufficient to
      // leave confirmed offline mode. This avoids keeping the interface read-only while a second probe is delayed by a
      // request that the browser froze during sleep.
      if(snap.state==='OFFLINE'||snap.state==='RECOVERING')snap={...snap,successes:RECOVER_SUCCESSES-1};
      probeSoon(0);
      if(knownContext())window.dispatchEvent(new Event('edusync:session-retry'));
    });
    // Back to the app (phone unlocked, tab shown): check at once instead of waiting for the next beat.
    document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'){
      if(snap.state!=='ONLINE')probeSoon(0);
      // A wake-up is a session-resume event even when Chrome still reports the network as online.
      // Do not start a refresh while the app already knows it is offline: a frozen request would occupy the cross-tab lock
      // and delay the real restoration when the network returns.
      if(knownContext()&&snap.state==='ONLINE'&&navigator.onLine!==false)window.dispatchEvent(new Event('edusync:session-retry'));
    }});
    if(navigator.onLine===false){failure();probeSoon(0)}
  }
}
export function getConnectivity():Snapshot{return {...snap,state:browserOffline()?'OFFLINE':snap.state}}
export function subscribeConnectivity(fn:(s:Snapshot)=>void){listeners.add(fn);fn(getConnectivity());return()=>{listeners.delete(fn)}}
/* Heartbeat: every 30 s when online; every 2.5 s while checking a suspicion (so the verdict comes in ~10 s); when offline,
   exponential backoff with jitter (5 s → 30 s) so a phone without network does not drain its battery. */
let probeStarted=false,probeTimer:ReturnType<typeof setTimeout>|undefined,probing=false,offlineBeats=0;
async function probe(){
  // The browser can announce `online` while an old offline probe is still waiting for its timeout. Keep retrying briefly
  // instead of losing that wake-up signal; otherwise the offline banner can remain visible for another full backoff cycle.
  if(probing){probeSoon(250);return}
  probing=true;
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),HEALTH_TIMEOUT_MS);
  try{
    const response=await nativeFetch('/health-api',{cache:'no-store',signal:controller.signal});
    const json=response.headers.get('Content-Type')?.includes('application/json');
    const healthy=response.ok&&(!json||(await response.json())?.status==='ok');
    if(healthy)success();else serverUnavailable();
  }catch{failure()}finally{clearTimeout(timer);probing=false;offlineBeats=snap.state==='OFFLINE'?offlineBeats+1:0;
  // Chrome/PWA does not always emit `online` after a laptop wake-up. Retry quickly at first (1 s, 2 s, 4 s…), then
  // progressively back off to 30 s so recovery is prompt without draining a phone that remains offline.
  if(probeTimer===undefined)probeSoon(snap.state==='ONLINE'?30_000:snap.state==='OFFLINE'?Math.min(30_000,1_000*2**Math.min(offlineBeats-1,5))+Math.random()*500:2_500)}}
function probeSoon(ms:number){if(!probeStarted)return;if(probeTimer!==undefined)clearTimeout(probeTimer);probeTimer=setTimeout(()=>{probeTimer=undefined;void probe()},ms)}
function startHealthProbe(){if(probeStarted)return;probeStarted=true;if(probeTimer===undefined)probeSoon(5_000)}
export function connectivityLabel(s:ConnectivityState){return s==='ONLINE'?'En ligne':s==='DEGRADED'||s==='SUSPECTED_OFFLINE'?'Connexion lente':s==='RECOVERING'?'Reconnexion…':'Hors ligne'}
