import React,{useEffect,useState} from 'react';
import {NavGlyph} from './platform/nav_icons';
import {ScreenBoundary,ScreenError} from './platform/screen_boundary';
import {RecoveryChart} from './platform/recovery_chart';
import {openUnpaid} from './unpaid_nav';
import {DailyBriefing} from './home_briefing';
import {ExecutiveHeadcounts,MoneyPilotage} from './exec_home';
import {ALL_DOMAINS,useLive} from './platform/live';
import {setFinanceTarget,type FinanceTarget} from './finance_nav';
import {auditActionLabel} from './platform/labels';
import {displayTitle} from './platform/format';
import {AttendanceTodayCard} from './attendance_screens';
import {TodayCard} from './finance_agent_screens';
import {QuestionBox} from './questions_box';
import {ClassStandingCard, ConductWeekCard, MyClassCard, MyCoursesCard} from './class_standing';
import {Button,Card,EmptyState,PageHeader,ProgressJourney,Section,Skeleton,StatusBadge,type JourneyStep} from './platform/ui';
import {listStudents,type SchoolingStudent,cashCurrent,cashJournal,cashSessionByFee,cashDaySummary,checkoutProducts,financeDecisions,generatedReports,documentHistory,getSchoolingSummary,getPersonnelSummary,feeTrackingOverview,getAccessDashboard,getEffectifsCounts,getEffectifsMovements,getSettingsOverview,recoveryMonthly,stewardshipCounts,stewardshipDashboard,
  type AccessMe,type AccessWidget,type EffectifsCounts,type SettingsOverview} from './api';
import {schoolCurrency} from './school_currency';

/* School home driven by capabilities (owner decisions 9 of 2026-10-23 and the premium pass of 2026-10-24). The server
   (/access/me) lists the widgets this member may see; nothing here infers a profile. Every card is the entry point to
   its module (no « Voir » button), shows a useful figure AND the next recommended action, and loads / fails / retries
   on its own. Built with the shared UI kit (platform/ui.tsx) reused by the other school modules. */

type Props={token:string;me:AccessMe;schoolName:string;userName:string;onNavigate:(module:string)=>void;yearId?:string;yearLabel?:string};
const n=(v:number)=>new Intl.NumberFormat('fr-FR').format(v);
const money=(v:any)=>new Intl.NumberFormat('fr-FR',{maximumFractionDigits:0}).format(Number(v||0));
const ago=(v?:string|null)=>{if(!v)return '';const m=Math.round((Date.now()-new Date(v).getTime())/60000);if(m<1)return 'à l’instant';if(m<60)return `il y a ${m} min`;const h=Math.round(m/60);if(h<24)return `il y a ${h} h`;const d=Math.round(h/24);return d===1?'hier':`il y a ${d} jours`};
const plural=(k:number,one:string,many:string)=>`${n(k)} ${k>1?many:one}`;
const frDate=(v?:string|null)=>{if(!v)return '—';const [y,m,d]=String(v).slice(0,10).split('-').map(Number);return y&&m&&d?new Date(y,m-1,d).toLocaleDateString('fr-FR'):String(v)};

/** Settings section opened by a readiness step (read once by the settings page). */
export const SETTINGS_TARGET_KEY='edusync.settings.open';
const READINESS_SECTION:Record<string,string>={IDENTITY:'identity',ACADEMIC_YEAR:'years',STRUCTURE:'structure',FEE_TYPES:'fees',TARIFFS:'tariffs',PAYMENT_POLICY:'payment',DOCUMENTS:'identity',ENROLLMENT_POLICY:'enrollment'};
export function readinessSteps(o:SettingsOverview,open:(section:string)=>void,members?:()=>void):JourneyStep[]{
  return o.readiness.items.filter(i=>i.state!=='NOT_APPLICABLE').map(i=>({key:i.code,label:i.label,detail:i.detail,
    status:i.state==='READY'?'done':i.state==='TO_COMPLETE'?'todo':'check',priority:i.state==='TO_COMPLETE'&&i.blocking_only_for.length>0,
    onClick:i.code==='PEDAGOGY_LEADER'?members:READINESS_SECTION[i.code]?()=>open(READINESS_SECTION[i.code]):undefined,
    actionLabel:i.state==='READY'?'Voir':i.code==='PEDAGOGY_LEADER'?'Créer les comptes':'Compléter'}));
}

// Live (2026-11-01): a home card re-reads its figures when something changes elsewhere in the school, silently — the
// figures already shown stay on screen while the new ones load (no skeleton flash).
function useData<T>(load:()=>Promise<T>,deps:unknown[]){
  const [state,setState]=useState<{data?:T;error?:unknown;loading:boolean}>({loading:true});const [attempt,setAttempt]=useState(0);
  const [live,setLive]=useState(0);useLive(ALL_DOMAINS,()=>setLive(x=>x+1));
  useEffect(()=>{let alive=true;setState(s=>({...s,loading:s.data===undefined,error:undefined}));load().then(data=>alive&&setState({data,loading:false})).catch(error=>alive&&setState({error,loading:false}));return()=>{alive=false}},[...deps,attempt,live]);
  return {...state,retry:()=>setAttempt(a=>a+1)};
}
type Loaded<T>=ReturnType<typeof useData<T>>;
function Async<T>({s,children,lines=2}:{s:Loaded<T>;children:(d:T)=>React.ReactNode;lines?:number}){
  if(s.loading&&s.data===undefined)return <Skeleton lines={lines}/>;
  if(s.error)return <ScreenError compact error={s.error} onRetry={s.retry}/>;
  return <>{children(s.data as T)}</>;
}

const ADMIN_WIDGETS=new Set(['access.members','access.requests','settings.academic_year','settings.structure','audit.recent','sync.devices']);
const ICON:Record<string,string>={'access.members':'users','access.requests':'shield','settings.academic_year':'calendar','settings.structure':'layers','audit.recent':'clock',
  'sync.devices':'sync','cash.today':'finance','cash.supervision':'finance','checkout.quick':'receipt','headcounts.summary':'chart','headcounts.movements':'students','personnel.summary':'users','finance.recovery':'finance',
  'finance.by_fee':'tag','finance.pilotage':'finance','finance.decisions':'shield','reports.latest':'doc','documents.recent':'folder','inventory.stock':'box','inventory.counts':'checkCircle','cash.receipts':'receipt','enrollments.today':'students','products.watch':'cart','students.files':'doc'};

function AdminCard({w,d,index,go}:{w:AccessWidget;d:Loaded<Record<string,any>>;index:number;go:()=>void}){
  const x=d.data?.[w.id];const loading=d.loading&&!d.data;
  if(d.error)return <Card level="info" icon={ICON[w.id]} title={w.title} index={index}><ScreenError compact error={d.error} onRetry={d.retry}/></Card>;
  const common={icon:ICON[w.id],title:w.title,onClick:go,index,ariaLabel:`${w.title} — ouvrir`};
  if(loading)return <Card level="info" {...common}><Skeleton lines={2}/></Card>;
  switch(w.id){
    case 'access.members':{const without=x?.without_role??0;return <Card level={without?'priority':'info'} tone={without?'warn':undefined} {...common} value={n(x?.active??0)} unit="membres actifs"
      badge={without?<StatusBadge tone="warn">{plural(without,'sans rôle','sans rôle')}</StatusBadge>:<StatusBadge tone="ok">Tous ont un rôle</StatusBadge>}
      hint={without?<><b>Attribuez un rôle</b> aux {plural(without,'membre','membres')} sans accès.</>:[x?.expiring?plural(x.expiring,'droit expire sous 30 jours','droits expirent sous 30 jours'):'',x?.inactive?plural(x.inactive,'compte désactivé','comptes désactivés'):''].filter(Boolean).join(' · ')||'Aucune action requise.'}/>}
    case 'access.requests':{const p=x?.pending??0;return <Card level={p?'priority':'info'} tone={p?'warn':undefined} {...common} value={n(p)} unit={p>1?'demandes à approuver':'demande à approuver'}
      badge={p?<StatusBadge tone="warn">À traiter</StatusBadge>:undefined} hint={p?<><b>Approuvez ou refusez</b> — un second gestionnaire doit décider.</>:`${plural(x?.adjusted_roles??0,'rôle standard ajusté','rôles standards ajustés')} pour l’école.`}/>}
    case 'settings.academic_year':return x?.active?<Card level="info" tone="ok" {...common} value={x.active} badge={<StatusBadge tone="ok">En cours</StatusBadge>} hint="Année de travail de l’établissement."/>
      :<Card level="priority" tone="todo" {...common} value="Aucune" unit="année active" badge={<StatusBadge tone="todo">À compléter</StatusBadge>} hint={<><b>Préparez puis activez</b> l’année scolaire.</>}/>;
    case 'settings.structure':{const c=x?.classes??0;return <Card level={c?'info':'priority'} tone={c?undefined:'todo'} {...common} value={n(c)} unit={`classe${c>1?'s':''} · ${plural(x?.sections??0,'section','sections')}`}
      hint={c?'Classes ouvertes pour l’année active.':<><b>Ouvrez les classes</b> de l’année active.</>}/>}
    case 'sync.devices':return <Card level="secondary" {...common} hint="État des appareils, des envois en attente et des conflits de synchronisation."/>;
    case 'audit.recent':{const items:any[]=x??[];return <Card level="secondary" wide {...common}>{items.length?<ul className="ui-list">{items.slice(0,5).map((e,i)=><li key={i}><b>{auditActionLabel(e.action)}</b><small>{e.actor?`${e.actor} · `:''}{ago(e.at)}</small></li>)}</ul>
      :<EmptyState icon="clock" title="Aucune action récente" text="Les changements d’accès et de paramétrage apparaîtront ici."/>}</Card>}
    default:return null;
  }
}

function Readiness({token,open,go,members}:{token:string;open:(section:string)=>void;go:()=>void;members?:()=>void}){
  const s=useData(()=>getSettingsOverview(token),[token]);
  return <Card level="priority" wide title="Mise en service de l’établissement" icon="checkCircle" className="sh-readiness">
    <Async s={s} lines={4}>{o=>{const steps=readinessSteps(o,open,members);
      return <><ProgressJourney percent={o.readiness.percent} title={o.readiness.percent>=100?'Paramétrage complet':'Votre parcours de paramétrage'} steps={steps} max={4} showDone={!steps.some(x=>x.status==='todo'||x.status==='check')}/>
        <div className="sh-readiness-foot"><Button variant="quiet" icon="settings" onClick={go}>Tout le paramétrage</Button></div></>}}</Async>
  </Card>;
}

function BusinessCard({w,token,yearId,index,go,executive,desk,sectionScoped,sectionCount}:{w:AccessWidget;token:string;yearId?:string;index:number;go:()=>void;executive?:boolean;desk?:boolean;sectionScoped?:boolean;sectionCount?:number}){
  const common={icon:ICON[w.id],title:w.title,onClick:go,index,ariaLabel:`${w.title} — ouvrir`};
  switch(w.id){
    case 'cash.today':return <CashToday common={common} token={token}/>;
    case 'cash.supervision':return <CashSupervision common={common} token={token}/>;
    case 'checkout.quick':return <Card level="priority" {...common} hint={<><b>Nouvel encaissement</b> : retrouvez l’élève ou la famille, puis encaissez en quelques secondes.</>}/>;
    case 'cash.receipts':return <CashReceipts common={common} token={token}/>;
    case 'enrollments.today':return <Enrollments common={common} token={token}/>;
    case 'products.watch':return <ProductsWatch common={common} token={token}/>;
    case 'finance.pilotage':return <MoneyPilotage common={common} token={token} yearId={yearId} sectionCount={sectionCount}/>;
    // The cashier's desk keeps its own card (owner, 2026-11-08: « je n'ai pas demandé de changer le tableau du caissier »).
    case 'headcounts.summary':return executive||(!desk&&(w.breakdowns??[]).includes('class'))?<ExecutiveHeadcounts common={common} token={token} yearId={yearId} breakdowns={w.breakdowns??[]} scoped={sectionScoped}/>:<Headcounts common={common} token={token} yearId={yearId} breakdowns={w.breakdowns??[]}/>;
    case 'headcounts.movements':return <Movements common={common} token={token} yearId={yearId}/>;
    case 'personnel.summary':return <PersonnelSummary common={common} token={token}/>;
    case 'finance.recovery':return <Recovery common={common} token={token} yearId={yearId}/>;
    case 'finance.by_fee':return <ByFee common={common} token={token} yearId={yearId}/>;
    case 'finance.decisions':return <FinancialDecisions common={common} token={token}/>;
    case 'reports.latest':return <LatestReports common={common} token={token}/>;
    case 'documents.recent':return <RecentDocuments common={common} token={token}/>;
    case 'inventory.stock':return <Stock common={common} token={token}/>;
    case 'inventory.counts':return <Counts common={common} token={token}/>;
    case 'students.files':return <StudentFiles common={common} token={token}/>;
    default:return null;
  }
}
type Common={icon:string;title:string;onClick:()=>void;index:number;ariaLabel:string};
function CashSupervision({common,token}:{common:Common;token:string}){const s=useData(()=>cashDaySummary(token),[token]);
  return <Async s={s}>{(d:any)=>{const cdf=d?.currencies?.CDF??{};const usd=d?.currencies?.USD??{};const open=Number(d?.open_count??0),closed=Number(d?.closed_count??0);
    const gaps=(d?.sessions??[]).filter((x:any)=>x.status==='CLOSED'&&[x?.cdf?.variance,x?.usd?.variance].some(v=>v!=null&&Math.abs(Number(v))>0.0001)).length;
    return <Card level={gaps?'priority':'info'} tone={gaps?'warn':undefined} {...common}
      badge={gaps?<StatusBadge tone="warn">{gaps} écart{gaps>1?'s':''} à vérifier</StatusBadge>:<StatusBadge tone="ok">Caisses suivies</StatusBadge>}>
      <p className="ui-card-value">{n(open)}<small>{open>1?'caisses ouvertes':'caisse ouverte'}</small></p>
      <p className="ui-card-hint">{n(closed)} clôturée(s) · Solde théorique global <b>{money(cdf.expected_cash)} FC</b>{Number(usd.expected_cash||0)?<> · <b>{money(usd.expected_cash)} USD</b></>:null}{gaps?<> · <b>{gaps} clôture{gaps>1?'s':''} avec écart</b></>:null}</p>
    </Card>}}</Async>;}

// « Entrées du jour » par type de frais, toujours visibles (propriétaire, 29/11/2026 : « ça ne doit pas rester seulement global »).
function FeeSplit({items}:{items:{currency:string;fee:string;amount:string}[]}){if(!items.length)return null;
  return <ul className="ui-list ui-feeSplit" aria-label="Entrées par type de frais">{items.map(x=><li key={x.currency+x.fee}><b>{x.fee}</b><small>{money(x.amount)} {x.currency==='CDF'?'FC':x.currency}</small></li>)}</ul>}
function CashToday({common,token}:{common:Common;token:string}){const s=useData(async()=>{const c=await cashCurrent(token);const session:any=c.session;
    const split=session?await cashSessionByFee(token,session.id).then(r=>r.items).catch(()=>[]):[];return {session,split}},[token]);
  return <Card level="priority" {...common}><Async s={s}>{d=>{const c:any=d.session;return c?<><p className="ui-card-value">{money(c.cdf?.expected_cash)}<small>FC en caisse</small></p>
    <p className="ui-card-hint"><StatusBadge tone={c.status==='OPEN'?'ok':'neutral'}>{c.status==='OPEN'?'Ouverte':'Fermée'}</StatusBadge> Entrées {money(c.cdf?.receipts)} FC</p><FeeSplit items={d.split}/></>
    :<p className="ui-card-hint"><b>Ouvrez votre caisse</b> pour commencer à encaisser.</p>}}</Async></Card>}
// Desk cards (each role its own home, owner 2026-10-24): what the cashier-secretary needs at the counter.
function CashReceipts({common,token}:{common:Common;token:string}){
  const s=useData(async()=>{const c=await cashCurrent(token);const session:any=c.session;if(!session)return {session:null,items:[] as any[],split:[] as {currency:string;fee:string;amount:string}[]};
    const [j,split]=await Promise.all([cashJournal(token,session.id),cashSessionByFee(token,session.id).then(r=>r.items).catch(()=>[])]);return {session,items:j.items,split}},[token]);
  return <Card level="info" wide {...common}><Async s={s} lines={3}>{d=>{if(!d.session)return <p className="ui-card-hint"><b>Ouvrez votre caisse</b> : les encaissements du jour s’afficheront ici.</p>;
    const receipts=d.items.filter((i:any)=>i.kind==='RECEIPT');const sum=(cur:string)=>receipts.filter((i:any)=>i.currency===cur).reduce((a:number,i:any)=>a+Number(i.amount||0),0);
    return <><p className="ui-card-value">{n(receipts.length)}<small>{receipts.length>1?'reçus aujourd’hui':'reçu aujourd’hui'}</small></p>
      <p className="ui-card-hint">{(()=>{const main=schoolCurrency(),other=main==='USD'?'CDF':'USD',u=(c:string)=>c==='CDF'?'FC':c;return `${money(sum(main))} ${u(main)}${sum(other)?` · ${money(sum(other))} ${u(other)}`:''}`})()} encaissés{d.items.length>receipts.length?` · ${d.items.length-receipts.length} dépense(s)`:''}</p><FeeSplit items={d.split}/>
      {receipts.length>0&&<DayPayments receipts={receipts}/>}</>}}</Async></Card>}
/* 12/12/2026 (a cashier: « voir la liste des élèves qui ont payé ce jour ») — each payment with the pupil's name, what it paid
   and the amount, so a payment recorded on the wrong child is seen the same day. */
function DayPayments({receipts}:{receipts:any[]}){
  const [all,setAll]=useState(false);const list=[...receipts].reverse();const shown=all?list:list.slice(0,5);
  return <><ul className="ui-list day-pay">{shown.map((i:any,k:number)=><li key={k} className={i.reversed?'is-reversed':''}>
    <span><b>{i.party||i.reference}</b><small>{i.allocation_detail||i.reference}{i.class_label?` · ${i.class_label}`:''}{i.reversed?' · annulé':''}</small></span>
    <span className="day-pay-amt"><b>{money(i.amount)} {i.currency==='CDF'?'FC':i.currency}</b><small>{new Date(i.created_at).toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit'})} · {i.reference}</small></span></li>)}</ul>
    {list.length>5&&<button type="button" className="pcd-follow" onClick={e=>{e.stopPropagation();setAll(x=>!x)}}>{all?'Voir moins':`Voir tous les paiements du jour (${list.length})`}</button>}</>}
function Enrollments({common,token}:{common:Common;token:string}){const s=useData(()=>getSchoolingSummary(token),[token]);
  return <Card level="info" {...common}><Async s={s}>{(d:any)=><><p className="ui-card-value">{n(d.new_enrollments??0)}<small>{(d.new_enrollments??0)>1?'nouvelles inscriptions':'nouvelle inscription'}</small></p>
    <p className="ui-card-hint">{n(d.active_students??0)} élèves actifs{d.families_to_complete?<> · <b>{plural(d.families_to_complete,'contact à compléter','contacts à compléter')}</b></>:''}</p></>}</Async></Card>}
function ProductsWatch({common,token}:{common:Common;token:string}){const s=useData(()=>checkoutProducts(token),[token]);
  return <Card level="secondary" {...common}><Async s={s}>{(d:any)=>{const items:any[]=(d?.items??[]).filter((p:any)=>p.stock_tracking);
    const out=items.filter(p=>Number(p.stock_quantity||0)<=0);const low=items.filter(p=>Number(p.stock_quantity||0)>0&&Number(p.low_threshold||0)>0&&Number(p.stock_quantity)<=Number(p.low_threshold));
    return out.length||low.length?<><p className="ui-card-value">{n(out.length+low.length)}<small>article(s) à signaler</small></p><ul className="ui-list">{[...low,...out].slice(0,3).map(p=><li key={p.id}><b>{p.label}</b><small>{Number(p.stock_quantity||0)<=0?'Rupture':`Stock bas : ${Number(p.stock_quantity).toLocaleString('fr-FR')}`}</small></li>)}</ul></>
      :<p className="ui-card-hint">Tous les articles en vente sont disponibles.</p>}}</Async></Card>}
// breakdowns come from the server projection (section > class > option), never from browser-side permission checks.
function Headcounts({common,token,yearId,breakdowns}:{common:Common;token:string;yearId?:string;breakdowns:('section'|'class'|'option')[]}){const group=(['section','class','option'] as const).find(g=>breakdowns.includes(g))??null;const s=useData<EffectifsCounts|null>(()=>group?getEffectifsCounts(token,group,'ALL',yearId):Promise.resolve(null),[token,yearId,group]);const canOption=breakdowns.includes('option');const options=useData<EffectifsCounts|null>(()=>canOption&&group!=='option'?getEffectifsCounts(token,'option','ALL',yearId):Promise.resolve(null),[token,yearId,canOption,group]);
  return <Card level="info" {...common}><Async s={s}>{c=>c?<><div className="sh-fgt" aria-label="Effectifs actifs"><div><small>Total</small><strong>{n(c.total.active.total)}</strong></div><div><small>Filles (F)</small><strong>{n(c.total.active.female)}</strong></div><div><small>Garçons (G)</small><strong>{n(c.total.active.male)}</strong></div></div><p className="ui-card-value">{n(c.total.active.total)}<small>élèves actifs</small></p>
    <p className="ui-card-hint">{n(c.total.enrolled.total)} inscrits · {n(c.total.abandoned.total)} abandons · {c.total.deceased?.total ? `${n(c.total.deceased.total)} décès · ` : ''}{n(c.total.transferred.total)} transferts</p>
    {/* Par section (owner 2026-10-27): active pupils, girls / boys, share of the school — one hue, value printed. */}
    {c.total.active.total!==c.total.active.female+c.total.active.male&&<p className="ui-card-hint">Sexe non renseigné : {n(c.total.active.total-c.total.active.female-c.total.active.male)}</p>}{c.items.length>0&&<ul className="sh-sections" aria-label="Effectifs par section">{c.items.map(r=>{const share=c.total.active.total?Math.round(r.active.total*100/c.total.active.total):0;
      return <li key={r.code||r.label}><span><b>{r.label}</b><small>{n(r.active.female)} F · {n(r.active.male)} G</small></span><i aria-hidden="true"><em style={{width:`${share}%`}}/></i><strong>{n(r.active.total)}</strong></li>})}</ul>}{canOption&&group!=='option'&&<Async s={options}>{o=>{/* real options only; « sans option » is kept for a section that also has options (a section without any is already in the list above) */
      const withOpt=new Set(o?.items.filter(r=>r.code).map(r=>r.section));const rows=(o?.items??[]).filter(r=>r.code||withOpt.has(r.section));
      return o&&rows.length>0?<><h4 className="sh-option-title">Effectifs par option</h4><ul className="sh-sections" aria-label="Effectifs par option">{rows.map(r=><li key={r.section+'-'+r.code}><span><b>{r.code?r.label:`${r.section} · sans option`}</b><small>{n(r.active.female)} F · {n(r.active.male)} G</small></span><i aria-hidden="true"><em style={{width:`${o.total.active.total?Math.round(r.active.total*100/o.total.active.total):0}%`}}/></i><strong>{n(r.active.total)}</strong></li>)}</ul></>:null}}</Async>}</>:<p className="ui-card-hint">Ventilation des effectifs non autorisée.</p>}</Async></Card>}
function PersonnelSummary({common,token}:{common:Common;token:string}){const s=useData(()=>getPersonnelSummary(token),[token]);
  return <Card level="info" {...common}><Async s={s}>{d=><><p className="ui-card-value">{n(d.active)}<small>agents actifs</small></p>
    <p className="ui-card-hint">{n(d.teachers)} enseignant(s) · {n(d.administrative)} administratif(s){d.suspended?<> · <b>{n(d.suspended)} suspendu(s)</b></>:null}</p></>}</Async></Card>}
function Movements({common,token,yearId}:{common:Common;token:string;yearId?:string}){const s=useData(()=>getEffectifsMovements(token,'ALL',{yearId,limit:5}),[token,yearId]);
  return <Card level="secondary" {...common}><Async s={s}>{(d:any)=>(d.items??[]).length?<ul className="ui-list">{d.items.map((m:any,i:number)=><li key={i}><b>{m.student_name??m.label??m.kind}</b><small>{m.kind_label??m.kind}</small></li>)}</ul>
    :<p className="ui-card-hint">Aucun mouvement récent.</p>}</Async></Card>}
// Real recovery chart (owner, 2026-10-24): rate and amounts per due period, aligned, one currency at a time.
function Recovery({common,token,yearId}:{common:Common;token:string;yearId?:string}){
  return <Card level="info" wide icon={common.icon} title={common.title} index={common.index}><RecoveryChart token={token} yearId={yearId} onOpen={common.onClick} onPeriod={(periodOrder,currency)=>{openUnpaid({periodOrder,currency});common.onClick()}}/></Card>}
function ByFee({common,token,yearId}:{common:Common;token:string;yearId?:string}){const s=useData(()=>feeTrackingOverview(token,{yearId,currency:schoolCurrency()}),[token,yearId]);
  return <Card level="secondary" {...common}><Async s={s}>{(d:any)=><ul className="ui-list">{(d?.items??[]).slice(0,5).map((x:any,i:number)=><li key={x.category_id??i}><b>{x.category_label??x.label}</b><small>reste {money(x.remaining)} FC</small></li>)}</ul>}</Async></Card>}
function FinancialDecisions({common,token}:{common:Common;token:string}){const s=useData(()=>financeDecisions(token,'ACTIVE'),[token]);
  return <Card level="secondary" {...common}><Async s={s}>{d=>{const items=d.items??[];return <><p className="ui-card-value">{n(items.length)}<small>{items.length>1?'décisions actives':'décision active'}</small></p>
    {items.length?<ul className="ui-list">{items.slice(0,4).map(x=><li key={x.id}><b>{x.student}</b><small>{x.fee_label??'Tous frais'} · {x.decision_type}</small></li>)}</ul>
      :<p className="ui-card-hint">Aucune exonération ou réduction active à surveiller.</p>}</>}}</Async></Card>;}
function LatestReports({common,token}:{common:Common;token:string}){const s=useData(()=>generatedReports(token),[token]);
  return <Card level="secondary" {...common}><Async s={s}>{items=>{const rows=(items??[]).slice(0,4);return rows.length?<><p className="ui-card-value">{n(items.length)}<small>{items.length>1?'rapports officiels':'rapport officiel'}</small></p><ul className="ui-list">{rows.map(r=><li key={r.id}><b>{r.report_label}</b><small>{frDate(r.start_date)} · {ago(r.generated_at)}</small></li>)}</ul></>:<p className="ui-card-hint">Aucun rapport officiel généré pour le moment.</p>}}</Async></Card>;}
function RecentDocuments({common,token}:{common:Common;token:string}){const s=useData(()=>documentHistory(token,0),[token]);
  return <Card level="secondary" {...common}><Async s={s}>{d=>{const rows=(d.items??[]).slice(0,4);return rows.length?<><p className="ui-card-value">{n(d.items.length)}<small>{d.items.length>1?'documents récents':'document récent'}</small></p><ul className="ui-list">{rows.map(x=><li key={x.id}><b>{displayTitle(x.title)}</b><small>{x.format} · {ago(x.updated_at)}</small></li>)}</ul></>:<p className="ui-card-hint">Aucun document généré pour le moment.</p>}}</Async></Card>;}
function Stock({common,token}:{common:Common;token:string}){const s=useData(()=>stewardshipDashboard(token),[token]);
  return <Card level="info" {...common}><Async s={s}>{(d:any)=>{const low=d?.low_stock??[];return low.length?<><p className="ui-card-value">{n(low.length)}<small>article(s) sous le seuil</small></p><ul className="ui-list">{low.slice(0,3).map((x:any)=><li key={x.id}><b>{x.label}</b><small>{x.quantity} {x.unit}</small></li>)}</ul></>
    :<p className="ui-card-hint">Aucun stock sous son seuil d’alerte.</p>}}</Async></Card>}
function StudentFiles({common,token}:{common:Common;token:string}){const s=useData(()=>getSchoolingSummary(token),[token]);
  return <Card level="info" {...common}><Async s={s}>{(d:any)=>{const k=Number(d?.profiles_to_complete??0),a=Number(d?.active_students??0);const pct=a?Math.round((a-k)*100/a):100;
    return k?<><p className="ui-card-value">{n(k)}<small>dossier{k>1?'s':''} à compléter</small></p><p className="ui-card-hint">{pct} % des dossiers des élèves actifs sont suffisamment complets (naissance, adresse, responsable…).</p></>
      :<p className="ui-card-hint">Tous les dossiers des élèves actifs sont suffisamment complets.</p>}}</Async></Card>}
function Counts({common,token}:{common:Common;token:string}){const s=useData(()=>stewardshipCounts(token),[token]);
  return <Card level="secondary" {...common}><Async s={s}>{(d:any)=>{const open=(d?.items??[]).filter((x:any)=>x.status!=='VALIDATED');return open.length?<p className="ui-card-hint"><b>{open.length} inventaire(s) en cours</b> à terminer.</p>:<p className="ui-card-hint">Aucun inventaire en cours.</p>}}</Async></Card>}

// Home search (owner report 2026-10-25): a real search with live results, not a jump to the students tab. Choosing a
// pupil opens their file in « Élèves & inscriptions » (read once there through sessionStorage).
function StudentSpotlight({token,onClose,onPick}:{token:string;onClose:()=>void;onPick:(s:SchoolingStudent)=>void}){
  const [q,setQ]=useState('');const [hits,setHits]=useState<SchoolingStudent[]>([]);const [busy,setBusy]=useState(false);const [cur,setCur]=useState(0);const [err,setErr]=useState('');
  useEffect(()=>{const term=q.trim();if(term.length<2){setHits([]);setErr('');return}setBusy(true);
    const t=setTimeout(()=>{listStudents(token,{q:term,all_years:true,limit:8,offset:0}).then(r=>{setHits(r.items);setCur(0);setErr('')}).catch(()=>setErr('Recherche indisponible pour le moment.')).finally(()=>setBusy(false))},250);
    return()=>clearTimeout(t)},[q,token]);
  const key=(e:React.KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();onClose()}else if(e.key==='ArrowDown'){e.preventDefault();setCur(c=>Math.min(c+1,hits.length-1))}else if(e.key==='ArrowUp'){e.preventDefault();setCur(c=>Math.max(c-1,0))}else if(e.key==='Enter'&&hits[cur]){e.preventDefault();onPick(hits[cur])}};
  const term=q.trim();
  return <div className="sp-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}>
    <div className="sp-box" role="dialog" aria-modal="true" aria-label="Rechercher un élève">
      <label className="sp-input"><NavGlyph g="search" size={20}/><input autoFocus value={q} onChange={e=>setQ(e.target.value)} onKeyDown={key} placeholder="Nom, postnom, matricule ou famille…" aria-label="Rechercher un élève" role="combobox" aria-expanded={hits.length>0} aria-controls="sp-results"/><kbd>Échap</kbd></label>
      <div id="sp-results" role="listbox" className="sp-results">
        {term.length<2?<p className="sp-hint">Tapez au moins 2 lettres. Les élèves des années précédentes sont aussi trouvés.</p>
        :busy&&!hits.length?<p className="sp-hint">Recherche…</p>
        :err?<p className="sp-hint" role="alert">{err}</p>
        :!hits.length?<p className="sp-hint">Aucun élève ne correspond à « {term} ».</p>
        :hits.map((h,i)=><button type="button" role="option" aria-selected={i===cur} key={h.id} className={i===cur?'on':''} onMouseEnter={()=>setCur(i)} onClick={()=>onPick(h)}>
          <i>{(h.first_name?.[0]??h.last_name?.[0]??'?').toUpperCase()}</i>
          <span><b>{[h.last_name,h.middle_name,h.first_name].filter(Boolean).join(' ')}</b><small>{h.matricule??'sans matricule'} · {h.class_label??'classe non renseignée'}{h.academic_year_label?` · ${h.academic_year_label}`:''}{h.family_name?` · famille ${h.family_name}`:''}</small></span>
          <em>Ouvrir ›</em></button>)}
      </div>
      <p className="sp-foot"><span>↑ ↓ pour choisir · Entrée pour ouvrir</span></p>
    </div></div>}

export default function HomePage({token,me,schoolName,userName,onNavigate,yearId,yearLabel}:Props){
  const needsAdmin=me.widgets.some(w=>ADMIN_WIDGETS.has(w.id));
  const desk=me.widgets.some(w=>w.id==='cash.today'||w.id==='checkout.quick');
  const admin=useData(()=>needsAdmin?getAccessDashboard(token):Promise.resolve({} as Record<string,any>),[token,needsAdmin]);
  const openSettings=(section:string)=>{try{sessionStorage.setItem(SETTINGS_TARGET_KEY,section)}catch{/* facultatif */}onNavigate('settings')};
  const search=me.actions.find(a=>a.id==='students.search');
  const shortcuts=me.actions.filter(a=>a.id!=='students.search');
  const [spot,setSpot]=useState(false);
  useEffect(()=>{if(!search)return;const k=(e:KeyboardEvent)=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();setSpot(true)}};window.addEventListener('keydown',k);return()=>window.removeEventListener('keydown',k)},[search]);
  const pick=(s:SchoolingStudent)=>{try{sessionStorage.setItem('edusync.students.open',s.id)}catch{/* facultatif */}setSpot(false);onNavigate('students')};
  const now=new Date();const today=now.toLocaleDateString('fr-FR',{weekday:'long',day:'numeric',month:'long'});const greeting=now.getHours()>=18||now.getHours()<5?'Bonsoir':'Bonjour';
  const first=userName.split(' ')[0];
  const readiness=me.widgets.find(w=>w.id==='settings.readiness');
  const figures=me.widgets.filter(w=>w.id!=='settings.readiness'&&w.id!=='audit.recent');
  // Executive home (owner, 2026-11-08): promoteur, his assistant, gestionnaire, responsable financier — money and pupils first.
  const executive=figures.some(w=>w.id==='finance.pilotage');
  const supervisor=executive||figures.some(w=>w.id==='cash.supervision');
  // A member limited to one or several sections (directions, préfet…) sees « vos sections », never « l’école » (2026-11-09).
  const sectionScoped=(me.scoped??[]).some(x=>x.type==='SECTION'&&x.capability.startsWith('headcounts'));
  const sectionCount=new Set((me.scoped??[]).filter(x=>x.type==='SECTION').map(x=>x.value)).size;
  const journal=me.widgets.find(w=>w.id==='audit.recent');
  let index=0;
  // Every finance card opens ITS screen (owner, 2026-11-02: « Encaissements du jour » and « Articles à surveiller » used to
  // fall back to the quick checkout): today's receipts → the cash desk journal, articles → « Autres encaissements ».
  const financeTarget=(id:string):FinanceTarget|undefined=>id==='cash.today'||id==='cash.supervision'||id==='cash.receipts'?'cash':id==='products.watch'?'products':id==='checkout.quick'?'checkout':id==='finance.recovery'||id==='finance.pilotage'?'recovery':id==='finance.by_fee'?'fees':id==='finance.decisions'?'controls':id==='reports.latest'?'reports':undefined;
  const openWidget=(w:AccessWidget)=>{const target=financeTarget(w.id);if(target)setFinanceTarget(target);onNavigate(w.module)};
  const openAction=(a:{id:string;module:string})=>{const target=a.id==='cash.supervise'?'cash':a.id==='reports.open'?'reports':a.id==='checkout.new'?'checkout':undefined;if(target)setFinanceTarget(target);onNavigate(a.module)};
  const render=(w:AccessWidget)=><ScreenBoundary key={w.id} compact label={w.id}>{ADMIN_WIDGETS.has(w.id)
    ?<AdminCard w={w} d={admin} index={index++} go={()=>openWidget(w)}/>
    :<BusinessCard w={w} token={token} yearId={yearId} index={index++} go={()=>openWidget(w)} executive={executive} desk={desk} sectionScoped={sectionScoped} sectionCount={sectionCount}/>}</ScreenBoundary>;
  const byId=(id:string)=>figures.find(w=>w.id===id);
  /* Owner, 2026-11-08: « les petites cartes sur une même ligne » — small cards go by rows of four, a full-width card
     (today's receipts, recovery chart, journal) comes between two full rows, and the last row stretches to fill the line. */
  const WIDE=new Set(['cash.receipts','finance.recovery','audit.recent',...(desk?[]:['headcounts.summary'])]);
  const rows=(list:AccessWidget[])=>{const out:React.ReactNode[]=[];let buf:AccessWidget[]=[];const later:AccessWidget[]=[];
    const flush=()=>{if(buf.length)out.push(<div key={'r'+out.length} className={`ui-grid${buf.length<4?' sh-row':''}`}>{buf.map(render)}</div>);buf=[]};
    const wide=(w:AccessWidget)=>out.push(<div key={'w'+w.id} className="ui-grid">{render(w)}</div>);
    // order kept; a full-width card waits until the row of small cards before it is complete
    for(const w of list){if(WIDE.has(w.id)){if(buf.length)later.push(w);else wide(w);continue}
      buf.push(w);if(buf.length===4){flush();later.splice(0).forEach(wide)}}
    flush();later.forEach(wide);
    return <div className="sh-rows">{out}</div>};
  const pick2=(ids:string[])=>ids.map(byId).filter(Boolean) as AccessWidget[];
  const headerShortcuts=executive?shortcuts.filter(a=>a.id!=='inventory.open'):shortcuts;
  return <div className={`ui-page sh-home${supervisor?' sh-home-executive':''}`}>
    <PageHeader eyebrow={`${today.charAt(0).toUpperCase()}${today.slice(1)} · ${me.role_label}`} title={`${greeting} ${first}`}
      subtitle={<>{schoolName}{yearLabel?` · année ${yearLabel}`:''} — {executive&&!me.permissions.includes('finance.cash.other.read')?(sectionCount>1?'pilotage de vos sections : les effectifs, les finances de vos sections et les dossiers des élèves.':'pilotage de votre section : les effectifs, les finances de la section et les dossiers des élèves.'):supervisor?'pilotage de l’établissement : l’argent, les effectifs, le recouvrement et les alertes.':desk&&!needsAdmin?'votre guichet du jour : caisse, encaissements, inscriptions.':'voici ce qui demande votre attention aujourd’hui.'}</>}
      actions={headerShortcuts.slice(0,3).map((a,i)=><Button key={a.id} variant={i===0?'primary':'secondary'} icon={a.id==='members.create'||a.id==='enrollments.new'?'plus':a.id==='settings.open'?'settings':a.id==='checkout.new'?'receipt':a.id==='cash.supervise'?'finance':a.id==='reports.open'?'doc':'chevronRight'}
        onClick={()=>a.id==='settings.open'?openSettings('overview'):openAction(a)}>{a.label}</Button>)}/>
    <ScreenBoundary compact label="questions"><QuestionBox token={token} person={me.membership_id} menu={me.navigation} onOpen={onNavigate}/></ScreenBoundary>
    {search&&<button type="button" className="sh-search" onClick={()=>setSpot(true)} aria-haspopup="dialog"><NavGlyph g="search" size={18}/><span>{search.label}</span><small>nom, matricule ou famille · Ctrl K</small></button>}
    {spot&&<StudentSpotlight token={token} onClose={()=>setSpot(false)} onPick={pick}/>}
    {/* 12/12/2026: « Paiements de ma classe » — only when the school opened it to this person (« Qui voit quoi »). */}
    {/* 13/12/2026 — home by role: each card shows only for the person concerned (a préfet who teaches sees both). */}
    <ScreenBoundary compact label="finance-today"><TodayCard token={token} permissions={me.permissions} onOpenFinance={()=>onNavigate('finance')}/></ScreenBoundary>
    <ScreenBoundary compact label="attendance-today"><AttendanceTodayCard token={token} permissions={me.permissions} onOpen={()=>onNavigate('pedagogy')}/></ScreenBoundary>
    <ScreenBoundary compact label="my-courses"><MyCoursesCard token={token} onOpen={()=>onNavigate('pedagogy')}/></ScreenBoundary>
    <ScreenBoundary compact label="my-class"><MyClassCard token={token}/></ScreenBoundary>
    <ScreenBoundary compact label="conduct-week"><ConductWeekCard token={token} onOpen={()=>onNavigate('pedagogy')}/></ScreenBoundary>
    <ScreenBoundary compact label="class-standing"><ClassStandingCard token={token}/></ScreenBoundary>
    {me.widgets.length===0?(me.permissions.includes('pedagogy.grades.enter')||me.permissions.includes('pedagogy.conduct.manage')?null:<EmptyState icon="home" title="Aucun suivi pour votre rôle" text="Les modules auxquels vous avez accès sont dans le menu."/>):<>
      {readiness&&<ScreenBoundary compact label="readiness"><Readiness token={token} open={openSettings} go={()=>openSettings('overview')} members={me.navigation.some(x=>x.key==='access')?()=>onNavigate('access'):undefined}/></ScreenBoundary>}
      {executive&&(()=>{
        /* Order (owner, 2026-11-08): the money, the pupils, the day's points, then recovery and the cash desks; checks only
           for whoever acts on them (decisions, stock…); recent official reports last. Personnel and movements are summed up
           in « Le point du jour » — their screens stay one click away in the menu. */
        const money=pick2(['finance.pilotage']),pupils=pick2(['headcounts.summary']);
        // the recent official reports share the row of the small money cards (owner, 2026-11-08: no card alone on a line)
        const follow=pick2(['finance.recovery','cash.supervision','finance.by_fee','reports.latest']);
        // checks only for whoever acts on them (the gestionnaire decides); the promoteur reads them in « Le point du jour »
        const operator=me.permissions.includes('finance.decisions.create');
        const watch=operator?pick2(['finance.decisions','inventory.stock','inventory.counts']):[];
        const activity:AccessWidget[]=[];
        // Section leaders (préfet, direction de section) also follow the pupils' files, movements and staff of their section.
        const academic=me.permissions.includes('finance.cash.other.read')?[]:pick2(['students.files','headcounts.movements','personnel.summary']);
        return <>{money.length>0&&<div className="ui-grid ex-top">{money.map(render)}</div>}
          {pupils.length>0&&<div className="ui-grid ex-top">{pupils.map(render)}</div>}
          <ScreenBoundary compact label="briefing"><DailyBriefing token={token} yearId={yearId} widgets={figures} open={openWidget}/></ScreenBoundary>
          {follow.length>0&&<Section title={byId('cash.supervision')?'Recouvrement et caisses':'Recouvrement'} subtitle={byId('cash.supervision')?'Où en est l’argent attendu, l’état des caisses aujourd’hui et les derniers rapports officiels.':'Où en est l’argent attendu des élèves de votre périmètre.'} id="sh-follow">{follow.filter(w=>w.id==='finance.recovery').length>0&&<div className="ui-grid">{follow.filter(w=>w.id==='finance.recovery').map(render)}</div>}{follow.some(w=>w.id!=='finance.recovery')&&<div className="ui-grid sh-row">{follow.filter(w=>w.id!=='finance.recovery').map(render)}</div>}</Section>}
          {academic.length>0&&<Section title="Suivi de la section" subtitle="Dossiers des élèves, mouvements et personnel de votre section." id="sh-academic"><div className="ui-grid">{academic.map(render)}</div></Section>}
          {watch.length>0&&<Section title="À vérifier" subtitle="Les décisions et alertes qui relèvent de votre gestion." id="sh-watch"><div className="ui-grid">{watch.map(render)}</div></Section>}
          {(activity.length>0||journal)&&<Section title="Activité récente" subtitle="Les derniers rapports officiels de l’établissement." id="sh-activity"><div className="ui-grid">{activity.map(render)}{journal&&render(journal)}</div></Section>}</>})()}
      {!executive&&(supervisor||!desk)&&<ScreenBoundary compact label="briefing"><DailyBriefing token={token} yearId={yearId} widgets={figures} open={openWidget}/></ScreenBoundary>}
      {!executive&&figures.length>0&&(()=>{
        const overview=supervisor?figures.filter(w=>['cash.supervision','headcounts.summary','personnel.summary','finance.recovery'].includes(w.id)):figures;
        const activityIds=new Set(['reports.latest','documents.recent']);
        const activity=supervisor?figures.filter(w=>activityIds.has(w.id)):[];
        const watch=supervisor?figures.filter(w=>!['cash.supervision','headcounts.summary','personnel.summary','finance.recovery'].includes(w.id)&&!activityIds.has(w.id)):[];
        return <>{overview.length>0&&<Section title={supervisor?'Vue d’ensemble':'À suivre'} subtitle={supervisor?'Les indicateurs essentiels de l’établissement, sans actions opérationnelles.':undefined} id="sh-follow">{rows(overview)}</Section>}
          {watch.length>0&&<Section title="À vérifier" subtitle="Les exceptions et écarts à traiter en priorité." id="sh-watch"><div className="ui-grid">{watch.map(render)}</div></Section>}
          {supervisor&&(activity.length>0||journal)&&<Section title="Activité récente" subtitle="Rapports, documents et actions récentes de l’établissement." id="sh-activity"><div className="ui-grid">{activity.map(render)}{journal&&render(journal)}</div></Section>}</>})()}
      {!supervisor&&journal&&<Section title="Activité récente" id="sh-activity"><div className="ui-grid">{render(journal)}</div></Section>}
    </>}
  </div>;
}
