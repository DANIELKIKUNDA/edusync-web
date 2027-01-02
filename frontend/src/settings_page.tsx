import {OwnOrganisationCard} from './own_organisation';
// École › Paramètres, chargé seulement à l'ouverture (passe 3G du 30/11/2026 : ces écrans pesaient ~250 Ko de code
// dans le paquet principal, téléchargé par tout le monde au démarrage, caissière comprise).
import {hasUsableAccessToken} from './platform/access_token';
import {clearAllCashierBaskets} from './platform/cashier_basket';
import {OutboxCenter,useEnrollmentReference,useSchoolOffline} from './offline/school_sync';
import {setFinanceTarget} from './finance_nav';
import {startLive,useLive} from './platform/live';
import {openUnpaid} from './unpaid_nav';
import {installApp,useInstallPrompt} from './platform/install_prompt';
import {clearPlatformContext, getPlatformAuthState, getSessionCheckState, knownContext, knownPlatform, OFFLINE_PLATFORM_TOKEN, OFFLINE_SCHOOL_TOKEN, rememberPlatformContext, rememberSchoolContext, restoreOfflineContext, setPlatformAuthState, setSessionCheckState, shouldRetryCachedSession, CACHED_SESSION_RETRY_MS, SESSION_CHECK_MS} from './platform/offline_session';
import React,{Suspense,useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {SecureLogin} from './login';
import {takeAccountLink,type AccountLink} from './account_links';
import {dismissBoot} from './platform/boot';
import EffectifsPage from './effectifs';
import {
  AcademicYear,createAcademicYear,putEnrollmentWindow,activateAcademicYear,transitionAcademicYear,createClass,createSchool,FeeType,getReferenceCatalog,
  getSettingsOverview,listAcademicYears,listYearSelector,listClasses,listFeeTypes,listSchools,listSections,listTariffs,loginPlatform,loginSchool,
  putSection,ReferenceCatalog,School,SchoolClass,SchoolLoginResult,SchoolSection,SettingsOverview,Tariff,createTariff,updateSchoolIdentity,listSettingsContributions,createSettingsContribution,listSettingsProducts,createSettingsProduct,SettingsContribution,SettingsProduct,platformSchoolsPage,platformAccess,platformAudit,platformDiagnostics,platformSuspendSchool,platformReactivateSchool,platformBootstrapAdmin,platformSystemNotifications,sendPlatformSystemNotification,platformSchoolDetail,platformRbacRoles,platformMembershipState,platformAssignRole,platformRevokeRole,platformGrantCollaborator,platformRevokeCollaborator
} from './api';
import { friendlyError } from './platform/errors';
import { toast } from 'sonner';
import {useForm} from 'react-hook-form';
import {z} from 'zod';
import {zodResolver} from '@hookform/resolvers/zod';
import {FormField,formDefaults} from './platform/forms';
import {NavGlyph} from './platform/nav_icons';
import {auditActionLabel,resultLabel,schoolStatusLabel,severityLabel,yearStatusLabel} from './platform/labels';
import {AppShell,StatusChip,type ShellAccount,type ShellNavItem} from './platform/shell';
import {NotificationBell,PreferencesDialog,ProfileDialog,SecurityDialog,StepUpDialog} from './platform/account';
import {PlatformDashboard,type DashboardTarget} from './platform/dashboard';
import {SchoolsModule,type SchoolsPreset} from './platform/schools';
import {AccessDirectory,ACCESS_URL_KEYS,type AccessPreset} from './platform/identities';
import {SchoolFormDialog} from './platform/school_sheet';
import {usePlatformTheme,type ThemePref} from './platform/theme';
import {useReducedMotion} from './platform/personal_preferences';
import {refreshAccessSession,setStepUpHandler} from './platform/connectivity';
import {fetchSpaces,OfflineAdminBanner,rememberSpace,SpaceRecovery,spaceKey,SpaceSwitcher,type SpacesState} from './platform/spaces';
import {platformMe,platformAvatarBlob,uploadPlatformAvatar,schoolAvatarVersion,schoolAvatarBlob,uploadSchoolAvatar,deleteSchoolAvatar,deletePlatformAvatar,getAccessMe,type AccessMe,type PlatformMe} from './api';
import {ScreenBoundary,ScreenError} from './platform/screen_boundary';
import {Card,PageHeader,ProgressJourney,Section,Skeleton,StatusBadge,type Tone} from './platform/ui';
import {readinessSteps,SETTINGS_TARGET_KEY} from './home';
import {yearCode as yearCodeOf,ClassBatchDialog,CONTRIBUTION_PRESETS,OptionCatalog,OPTIONS_SECTION,PRODUCT_PRESETS,SetupAssistant} from './settings_wizards';
import {Button as UIButton} from './platform/ui';
import {PageTrail} from './platform/navigation';
import {PdfPreviewHost} from './platform/pdf_viewer';
import {installMobileBackCoordinator,installUnsavedFormGuard,pushMobileScreen,replaceMobileRoot} from './platform/mobile_back';
import {confirmAction,promptText} from './platform/dialogs';
import {formatDate,formatMoney,suggestNextYear} from './platform/format';
import {getPolicy,listOptions,putOption,putPolicy,schoolLogoBlob,setClassStatus,updateClass,uploadSchoolLogo,unpaidSummary,type SchoolOption} from './api';
import './settings.css';
import {TariffsSettings,TARIFF_GROUPS} from './settings_tariffs';
import {Structure} from './settings_structure';
import {CarryOverYear,yearBefore} from './settings_new_year';
import {Fees} from './settings_fees';
import {ContributionsSettings} from './settings_contributions';
import {BenefitsSettings} from './settings_benefits';
import {DocumentSettingsPanel, MaintenanceSettings, NumberingCard} from './settings_maintenance';
import {VisibilityPolicyPanel} from './visibility_policy';
import {ProductsSettings} from './settings_products';
import {EnrollmentSettingsHub} from './settings_admission';
import {hasFinance} from './finance_module';
import {PaymentPolicySettings} from './settings_payment';
import {AnticipationPlansSettings} from './settings_anticipation';
import {DateInput} from './platform/date_input';

import type {SavedSchoolSession} from './App';
import {useEntryKey} from './platform/entry_key';

function ModuleLoader(){return <div className="moduleLoader" role="status" aria-live="polite"><span className="moduleSpinner" aria-hidden="true"/><div className="loaderLine"><i/></div><b>Ouverture du module…</b><span>Préparation de votre espace de travail</span></div>}
function Loading(){return <ModuleLoader/>}
const BLOCKING_LABEL:Record<string,string>={ENROLL_STUDENT:'les inscriptions',GENERATE_FEES:'la génération des frais',CONFIGURE_TARIFF:'la saisie des tarifs',SEND_SMS:'l’envoi de SMS'};
function Kpi({icon,value,label}:{icon:string;value:React.ReactNode;label:string}){return <article><span aria-hidden="true"><NavGlyph g={icon} size={20}/></span><b>{value}</b><small>{label}</small></article>}
function Panel({title,subtitle,children}:{title:string;subtitle?:string;children:React.ReactNode}){return <section className="panel"><div className="panelHead"><div><h3>{title}</h3>{subtitle&&<p>{subtitle}</p>}</div></div>{children}</section>}

const parameterTabs=[
 ['checkCircle','Mise en service','overview'],['school','École & identité','identity'],['calendar','Années scolaires','years'],['layers','Structure & classes','structure'],['users','Inscriptions','enrollment'],['star','Avantages','benefits'],['receipt','Encaissement','payment'],['calendar','Plans anticipés','anticipation'],['receipt','Types de frais','fees'],['tag','Tarifs & barèmes','tariffs'],['box','Contributions en nature','contributions'],['cart','Articles scolaires','products'],['doc','Documents & signature','signature'],['database','Sauvegardes & diagnostic','maintenance'],['shield','Qui voit quoi','visibility'],
] as const;

type TabKey=typeof parameterTabs[number][2];
const parameterHints:Record<TabKey,string>={visibility:'Ce que chacun voit des paiements des élèves',overview:'Ce qui est prêt et ce qui reste à faire',identity:'Nom, coordonnées et logo',years:'Préparer, activer, clôturer une année',structure:'Sections et classes ouvertes',enrollment:'Conditions et règles de saisie',benefits:'Famille nombreuse, enfants du personnel',payment:'Acomptes, mois futurs, modes de paiement',anticipation:'Mois payés à l’avance selon un plan',fees:'Catalogue des frais',tariffs:'Montants par année et par classe',contributions:'Biens attendus des familles',products:'Articles vendus par l’école',signature:'Signataire et logo des documents',maintenance:'Copie des données, test, diagnostic'};
const phoneLayout=()=>typeof window!=='undefined'&&window.matchMedia('(max-width:720px)').matches;

export function SettingsPage({session,onHome,links=[],onNavigate}:{session:SavedSchoolSession;onHome:()=>void;links?:{key:string;label:string;icon:string}[];onNavigate:(module:string)=>void}){
  const token=session.token;const [tab,setTab]=useState<TabKey>('overview');const [overview,setOverview]=useState<SettingsOverview|null>(null);const [years,setYears]=useState<AcademicYear[]>([]);const [sections,setSections]=useState<SchoolSection[]>([]);const [classes,setClasses]=useState<SchoolClass[]>([]);const [fees,setFees]=useState<FeeType[]>([]);const [tariffs,setTariffs]=useState<Tariff[]>([]);const [contributions,setContributions]=useState<SettingsContribution[]>([]);const [products,setProducts]=useState<SettingsProduct[]>([]);const [refs,setRefs]=useState<ReferenceCatalog|null>(null);const [error,setError]=useState('');
  const can=(p:string)=>session.permissions.includes(p);
  // Phone: the section list is the home of the settings, a section opens as its own screen (Android back returns to the list).
  const [detail,setDetail]=useState(false);
  const open=(key:TabKey)=>{setTab(key);if(phoneLayout()){history.pushState({...(history.state||{}),edusyncSettingsDetail:key,edusyncPushed:true},'');setDetail(true);window.scrollTo(0,0)}};
  // A closed dialog may leave its own history entry above the section: unwind until the list entry.
  const back=()=>{if(!history.state?.edusyncSettingsDetail){setDetail(false);return}const unwind=()=>{if(history.state?.edusyncSettingsDetail)history.back();else window.removeEventListener('popstate',unwind)};window.addEventListener('popstate',unwind);history.back()};
  useEffect(()=>{const h=(e:Event)=>{if(!(e as CustomEvent).detail?.edusyncSettingsDetail)setDetail(false)};const r=()=>{if(!phoneLayout())setDetail(false)};window.addEventListener('edusync:android-back',h);window.addEventListener('resize',r);return()=>{window.removeEventListener('edusync:android-back',h);window.removeEventListener('resize',r)}},[]);
  // After a save, only the list that changed and the readiness are reloaded (premium pass 2026-10-24): a full reload of
  // the nine settings lists made every save wait several seconds. A call without parts reloads everything.
  type Part='overview'|'years'|'sections'|'classes'|'fees'|'tariffs'|'contributions'|'products'|'refs';
  async function refresh(parts?:Part[]){try{setError('');const want=(k:Part)=>!parts||k==='overview'||parts.includes(k);
    const load=<T,>(k:Part,allowed:boolean,fn:()=>Promise<T>,set:(v:T)=>void)=>want(k)&&allowed?fn().then(set):Promise.resolve();
    await Promise.all([load('overview',can('settings.school_identity.read'),()=>getSettingsOverview(token),setOverview),load('years',can('settings.academic_year.read'),()=>listAcademicYears(token),setYears),
      load('sections',can('settings.structure.read'),()=>listSections(token),setSections),load('classes',can('settings.structure.read'),()=>listClasses(token),setClasses),
      load('fees',can('settings.fee_types.read'),()=>listFeeTypes(token),setFees),load('tariffs',can('settings.tariffs.read'),()=>listTariffs(token),setTariffs),
      load('contributions',can('settings.contributions.read'),()=>listSettingsContributions(token),setContributions),load('products',can('settings.products.read'),()=>listSettingsProducts(token),setProducts),
      load('refs',can('settings.structure.read'),()=>getReferenceCatalog(token),setRefs)])}catch(e){setError(friendlyError(e))}}
  useEffect(()=>{void refresh()},[token]);
  const allowed=(key:TabKey)=>key==='overview'||key==='identity'?can('settings.school_identity.read'):key==='years'?can('settings.academic_year.read'):key==='structure'?can('settings.structure.read'):key==='enrollment'?can('settings.enrollment_policy.read'):key==='benefits'?can('settings.benefits.read'):key==='payment'?can('settings.payment_policy.read'):key==='anticipation'?can('finance.anticipation_plans.read'):key==='fees'?can('settings.fee_types.read'):key==='tariffs'?can('settings.tariffs.read'):key==='contributions'?can('settings.contributions.read'):key==='products'?can('settings.products.read'):key==='signature'?can('settings.documents.read'):key==='maintenance'?can('settings.backups.read')||can('settings.diagnostics.read'):key==='visibility'?hasFinance()&&can('access.roles.manage'):false;
  const label=(key:TabKey)=>parameterTabs.find(([, ,k])=>k===key)?.[1]??'Paramètres';
  const status=(key:TabKey)=>sectionStatus(key,{overview,years,classes,fees,tariffs,contributions,products});
  // A readiness step on the home opens its section directly (one-shot hand-over through sessionStorage).
  const openTarget=()=>{let target='';try{target=sessionStorage.getItem(SETTINGS_TARGET_KEY)||'';sessionStorage.removeItem(SETTINGS_TARGET_KEY)}catch{/* facultatif */}
    if(target&&target!=='overview'&&parameterTabs.some(([, ,k])=>k===target)&&allowed(target as TabKey))open(target as TabKey)};
  const latestOpen=useRef(openTarget);latestOpen.current=openTarget;
  useEffect(()=>{latestOpen.current();const go=()=>latestOpen.current();window.addEventListener('edusync:settings-open',go);return()=>window.removeEventListener('edusync:settings-open',go)},[]);
  // Phone: the overview (journey + section cards) is the home of the settings; a section opens as its own screen.
  const shown:TabKey=!detail&&phoneLayout()?'overview':tab;
  const toOverview=()=>{if(detail)back();else setTab('overview')};
  const remaining=overview?overview.readiness.items.filter(i=>i.state==='TO_COMPLETE'||i.state==='TO_CONFIRM').length:0;
  const [assistant,setAssistant]=useState(false);
  return <div className="ui-page sp-page">
    <PageTrail parents={shown==='overview'?[{label:'Accueil',onSelect:onHome}]:[{label:'Accueil',onSelect:onHome},{label:'Paramètres',onSelect:toOverview}]} current={shown==='overview'?'Paramètres':label(shown)}/>
    <div className={`settingsHeader ${detail?'phoneDetailHead':''}`}><PageHeader eyebrow="Centre de configuration" title={shown==='overview'?'Paramètres de l’établissement':label(shown)}
      subtitle={shown==='overview'?'Ce qui est prêt, ce qui manque et où agir. Le paramétrage est progressif : rien ne bloque EduSync globalement.':parameterHints[shown]}
      aside={overview&&<div className="sp-progress" aria-label={`Paramétrage ${overview.readiness.percent} %`}><b>{overview.readiness.percent}%</b><span>{remaining?`${remaining} étape${remaining>1?'s':''} restante${remaining>1?'s':''}`:'Paramétrage complet'}</span></div>}/></div>
    {error&&<div className="error">{error}</div>}
    <div className={`settingsLayout ${detail?'phoneDetail':'phoneHome'}`}><nav className="settingsNav sp-nav" aria-label="Sections des paramètres">{SETTINGS_GROUPS.map(g=>{const items=g.keys.filter(allowed);return items.length?<div key={g.title} className="sp-nav-group"><p>{g.title}</p>
      {items.map(key=>{const st=status(key);const icon=parameterTabs.find(([, ,k])=>k===key)![0];return <button key={key} className={tab===key?'active':''} aria-current={tab===key?'page':undefined} onClick={()=>open(key)}><span aria-hidden="true"><NavGlyph g={icon} size={17}/></span><span className="settingsNavText"><b>{label(key)}</b><small>{parameterHints[key]}</small></span><i className={`sp-dot sp-dot-${st.tone}`} title={st.label} aria-label={st.label}/></button>})}</div>:null})}</nav><div className="settingsContent">
    {shown==='overview'&&<SettingsHome overview={overview} allowed={allowed} status={status} open={k=>open(k)} links={links} onNavigate={onNavigate} onAssistant={refs&&can('settings.school_identity.update')?()=>setAssistant(true):undefined}/>}{assistant&&refs&&<SetupAssistant token={token} overview={overview} refs={refs} can={can} onClose={()=>setAssistant(false)} onDone={refresh}/>} {shown==='identity'&&<><IdentitySettings token={token} overview={overview} can={can} onDone={()=>refresh([])}/><NumberingCard token={token}/></>} {shown==='years'&&<Years token={token} years={years} can={can} onDone={()=>refresh(['years','classes','tariffs'])}/>} {shown==='structure'&&<Structure token={token} sections={sections} classes={classes} years={years} refs={refs} can={can} onDone={refresh}/>} {shown==='enrollment'&&<EnrollmentSettingsHub token={token} years={years} fees={fees} sections={sections} classes={classes} refs={refs} can={can} rules={<EnrollmentPolicySettings token={token} can={can} embedded/>}/>} {shown==='benefits'&&<BenefitsSettings token={token} years={years} fees={fees} can={can} onOpenFinance={can('finance.decisions.read')?()=>onNavigate('finance'):undefined}/>} {shown==='payment'&&<PaymentPolicySettings token={token} can={can}/>} {shown==='anticipation'&&<AnticipationPlansSettings token={token} years={years} fees={fees} classes={classes} sections={sections} refs={refs} can={can}/>} {shown==='fees'&&<Fees token={token} fees={fees} refs={refs} can={can} onDone={()=>refresh(['fees'])}/>} {shown==='tariffs'&&<TariffsSettings token={token} tariffs={tariffs} years={years} fees={fees} classes={classes} sections={sections} refs={refs} can={can} onDone={refresh}/>} {shown==='contributions'&&<ContributionsSettings token={token} items={contributions} can={can} onDone={()=>refresh(['contributions'])}/>} {shown==='products'&&<ProductsSettings token={token} items={products} can={can} onDone={()=>refresh(['products'])}/>} {shown==='signature'&&<DocumentSettingsPanel token={token} can={can}/>} {shown==='visibility'&&<Panel title="Qui voit quoi dans mon école" subtitle="Ce que chacun voit des paiements des élèves"><VisibilityPolicyPanel token={token}/></Panel>}{shown==='maintenance'&&<MaintenanceSettings token={token} can={can}/>}
  </div></div></div>
}

// Settings home (premium pass 2026-10-24): one progress journey + every section as a card with its status.
const SETTINGS_GROUPS:{title:string;keys:TabKey[]}[]=[
  {title:'Établissement',keys:['overview','identity','years','structure']},
  {title:'Inscriptions',keys:['enrollment','benefits']},
  {title:'Frais & tarification',keys:['fees','tariffs','payment','anticipation']},
  {title:'Catalogue',keys:['contributions','products']},
  {title:'Documents & sécurité',keys:['signature','maintenance','visibility']},
];
const READINESS_OF:Partial<Record<TabKey,string>>={identity:'IDENTITY',years:'ACADEMIC_YEAR',structure:'STRUCTURE',fees:'FEE_TYPES',tariffs:'TARIFFS',payment:'PAYMENT_POLICY',enrollment:'ENROLLMENT_POLICY'};
type SectionData={overview:SettingsOverview|null;years:AcademicYear[];classes:SchoolClass[];fees:FeeType[];tariffs:Tariff[];contributions:SettingsContribution[];products:SettingsProduct[]};
function sectionStatus(key:TabKey,d:SectionData):{tone:Tone;label:string}{
  const item=READINESS_OF[key]&&d.overview?.readiness.items.find(i=>i.code===READINESS_OF[key]);
  if(item)return item.state==='READY'?{tone:'ok',label:'Configuré'}:item.state==='TO_COMPLETE'?{tone:'todo',label:'À compléter'}:item.state==='TO_CONFIRM'?{tone:'warn',label:'À vérifier'}:{tone:'neutral',label:'Non concerné'};
  if(key==='overview')return d.overview&&d.overview.readiness.percent>=100?{tone:'ok',label:'Complet'}:{tone:'brand',label:'En cours'};
  if(key==='years')return d.years.some(y=>y.status==='ACTIVE')?{tone:'ok',label:'Configuré'}:{tone:'todo',label:'À compléter'};
  if(key==='structure')return d.classes.length?{tone:'ok',label:'Configuré'}:{tone:'todo',label:'À compléter'};
  if(key==='fees')return d.fees.length?{tone:'ok',label:'Configuré'}:{tone:'todo',label:'À compléter'};
  if(key==='tariffs')return d.tariffs.length?{tone:'ok',label:'Configuré'}:{tone:'todo',label:'À compléter'};
  if(key==='contributions')return d.contributions.length?{tone:'ok',label:'Configuré'}:{tone:'neutral',label:'Facultatif'};
  if(key==='products')return d.products.length?{tone:'ok',label:'Configuré'}:{tone:'neutral',label:'Facultatif'};
  return {tone:'neutral',label:'Facultatif'};
}
const LINK_HINT:Record<string,string>={access:'Comptes, rôles, approbations',sync:'Appareils et synchronisation',documents:'Modèles, reçus, historique'};
function SettingsHome({overview,allowed,status,open,links,onNavigate,onAssistant}:{overview:SettingsOverview|null;allowed:(k:TabKey)=>boolean;status:(k:TabKey)=>{tone:Tone;label:string};open:(k:TabKey)=>void;links:{key:string;label:string;icon:string}[];onNavigate:(m:string)=>void;onAssistant?:()=>void}){
  const tabs=new Set(parameterTabs.map(([, ,k])=>k as string));
  let index=0;
  const others=links.filter(l=>LINK_HINT[l.key]);
  return <div className="sp-home">
    {onAssistant&&<div className="sw-cta sw-cta-hero"><div><b>Assistant de mise en service</b><small>École et année, sections, options des Humanités, classes et parallèles en quelques minutes : EduSync génère les codes pour vous.</small></div><UIButton variant="primary" icon="star" onClick={onAssistant}>Lancer l’assistant</UIButton></div>}
    {allowed('overview')&&<Card level="priority" wide title="Mise en service" icon="checkCircle" className="sh-readiness">{overview?<ProgressJourney showDone percent={overview.readiness.percent}
      title={overview.readiness.percent>=100?'Paramétrage complet':'Votre parcours de paramétrage'} steps={readinessSteps(overview,section=>{if(tabs.has(section))open(section as TabKey)},links.some(l=>l.key==='access')?()=>onNavigate('access'):undefined)}/>:<Skeleton lines={4}/>}</Card>}
    {SETTINGS_GROUPS.map(g=>{const items=g.keys.filter(k=>k!=='overview'&&allowed(k));return items.length?<Section key={g.title} title={g.title} id={`sp-${g.title}`}><div className="ui-grid">{items.map(k=>{const st=status(k);
      return <Card key={k} level={st.tone==='todo'?'priority':st.tone==='neutral'?'secondary':'info'} tone={st.tone==='todo'?'todo':st.tone==='warn'?'warn':st.tone==='ok'?'ok':undefined}
        icon={parameterTabs.find(([, ,x])=>x===k)![0]} title={parameterTabs.find(([, ,x])=>x===k)![1]} badge={<StatusBadge tone={st.tone}>{st.label}</StatusBadge>} hint={parameterHints[k]} index={index++} onClick={()=>open(k)} ariaLabel={`${parameterTabs.find(([, ,x])=>x===k)![1]} — ${st.label}`}/>})}</div></Section>:null})}
    {others.length>0&&<Section title="Ailleurs dans EduSync" subtitle="Réglages gérés dans leur propre module" id="sp-elsewhere"><div className="ui-grid">{others.map(l=><Card key={l.key} level="secondary" icon={l.icon} title={l.label} hint={LINK_HINT[l.key]} index={index++} onClick={()=>onNavigate(l.key)}/>)}</div></Section>}
  </div>;
}

// Guided start: each item that is not ready opens the section that settles it; the first one is proposed as the next step.
const READINESS_TARGET:Record<string,TabKey>={IDENTITY:'identity',ACADEMIC_YEAR:'years',STRUCTURE:'structure',FEE_TYPES:'fees',TARIFFS:'tariffs',LATE_ARRIVALS:'tariffs',ENROLLMENT_POLICY:'enrollment',PAYMENT_POLICY:'payment'};
function Readiness({overview,onOpen}:{overview:SettingsOverview|null;onOpen:(k:TabKey)=>void}){if(!overview)return <Loading/>;const next=overview.readiness.items.find(i=>i.state!=='READY'&&i.state!=='NOT_APPLICABLE'&&READINESS_TARGET[i.code]);return <Panel title="École immédiatement exploitable" subtitle="Le pourcentage est informatif. Seule l’action qui manque d’un prérequis est bloquée.">{next?<div className="nextStep"><span>Prochaine étape</span><b>{next.label}</b><p>{next.detail}</p><button type="button" className="primaryBtn" onClick={()=>onOpen(READINESS_TARGET[next.code])}>Continuer</button></div>:<div className="nextStep done"><span>Mise en service</span><b>L’essentiel est prêt.</b><p>Vous pouvez compléter les autres paramètres à tout moment.</p></div>}<div className="readinessGrid">{overview.readiness.items.map(i=><div className="readinessItem" key={i.code}><em className={`status ${i.state.toLowerCase()}`}>{i.state==='READY'?'Prêt':i.state==='NOT_APPLICABLE'?'Non applicable':i.state==='TO_CONFIRM'?'À vérifier':'À compléter'}</em><b>{i.label}</b><p>{i.detail}</p>{i.blocking_only_for.length>0&&<small>Nécessaire pour : {i.blocking_only_for.map((c:string)=>BLOCKING_LABEL[c]??c.toLowerCase()).join(' · ')}</small>}{i.state!=='READY'&&READINESS_TARGET[i.code]&&<button type="button" className="linkBtn" onClick={()=>onOpen(READINESS_TARGET[i.code])}>Ouvrir <span aria-hidden="true">›</span></button>}</div>)}</div></Panel>}

// Enrollment period of a year (2026-10-24): informative and editable at any time while the year is prepared or active;
// an enrollment after the period (late enrollment, transfer) stays possible and is flagged to the secretary.
function EnrollmentWindow({token,year,editable,onDone}:{token:string;year:AcademicYear;editable:boolean;onDone:()=>Promise<void>}){
  const [edit,setEdit]=useState(false);const [start,setStart]=useState(year.enrollment_start??'');const [end,setEnd]=useState(year.enrollment_end??'');const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  useEffect(()=>{setStart(year.enrollment_start??'');setEnd(year.enrollment_end??'')},[year.enrollment_start,year.enrollment_end]);
  const today=new Date().toISOString().slice(0,10);const open=!!year.enrollment_start&&!!year.enrollment_end&&today>=year.enrollment_start&&today<=year.enrollment_end;
  async function save(){if(start&&end&&end<start){setError('La fin des inscriptions doit suivre leur début.');return}
    try{setBusy(true);setError('');await putEnrollmentWindow(token,year.id,{enrollment_start:start||null,enrollment_end:end||null});toast.success(`Période d’inscription de ${year.label} enregistrée`);setEdit(false);await onDone()}catch(e){setError(friendlyError(e))}finally{setBusy(false)}}
  if(edit)return <span className="enrollWindowEdit"><label>Inscriptions du<DateInput value={start} onChange={e=>setStart(e.target.value)}/></label><label>au<DateInput value={end} onChange={e=>setEnd(e.target.value)}/></label>
    <button type="button" className="primaryBtn" disabled={busy} onClick={()=>void save()}>{busy?'…':'Enregistrer'}</button><button type="button" className="ghost" onClick={()=>setEdit(false)}>Annuler</button>{error&&<small className="error" role="alert">{error}</small>}</span>;
  return <small className="enrollWindow">{year.enrollment_start||year.enrollment_end?<>Inscriptions : {year.enrollment_start?formatDate(year.enrollment_start):'…'} → {year.enrollment_end?formatDate(year.enrollment_end):'…'}{year.status==='ACTIVE'&&<em className={`pill ${open?'ready':''}`}>{open?'ouvertes':'hors période'}</em>}</>:'Période d’inscription non définie'}
    {editable&&<button type="button" className="linkBtn" onClick={()=>setEdit(true)}>{year.enrollment_start||year.enrollment_end?'Modifier':'Définir'}</button>}</small>;
}

function Years({token,years,can,onDone}:{token:string;years:AcademicYear[];can:(x:string)=>boolean;onDone:()=>Promise<void>}){
  const [error,setError]=useState('');const [creating,setCreating]=useState(false);const [busy,setBusy]=useState('');const next=useMemo(()=>suggestNextYear(years.map(y=>y.code)),[years]);
  const yearCode=(label:string)=>yearCodeOf(label,years.map(y=>y.code));
  const yearSchema=z.object({label:z.string().trim().min(4,'Indiquez le libellé affiché, par exemple 2027-2028.'),start_date:z.string().min(1,'Choisissez la date de rentrée.'),end_date:z.string().min(1,'Choisissez la date de fin d’année.'),enrollment_start:z.string(),enrollment_end:z.string()}).refine(v=>v.end_date>v.start_date,{message:'La fin d’année doit venir après la rentrée.',path:['end_date']}).refine(v=>!v.enrollment_start||!v.enrollment_end||v.enrollment_end>=v.enrollment_start,{message:'La fin des inscriptions doit suivre leur début.',path:['enrollment_end']}).refine(v=>!years.some(y=>y.code.toLowerCase()===yearCode(v.label).toLowerCase()),{message:'Cette année existe déjà.',path:['label']});type YearForm=z.infer<typeof yearSchema>;const yearForm=useForm<YearForm>({resolver:zodResolver(yearSchema),values:{...next,enrollment_start:'',enrollment_end:''},...formDefaults});
  const create=yearForm.handleSubmit(async form=>{try{setError('');const made=await createAcademicYear(token,{...form,code:yearCode(form.label),enrollment_start:form.enrollment_start||null,enrollment_end:form.enrollment_end||null});toast.success(`Année ${form.label} préparée`);setCreating(false);await onDone();if(mayCarry&&yearBefore(years,made))setCarry(made)}catch(e){setError(friendlyError(e))}});
  const active=years.find(y=>y.status==='ACTIVE');const [carry,setCarry]=useState<AcademicYear|null>(null);const mayCarry=can('settings.academic_year.copy_previous');const carryFrom=carry&&yearBefore(years,carry);
  const confirmText:Record<'activate'|'close'|'archive'|'reopen',(y:AcademicYear)=>{title:string;message:string;confirmLabel:string;danger?:boolean}>={
    activate:y=>({title:`Activer ${y.label} ?`,message:'Elle devient l’année en cours de l’école : les écrans et les nouvelles opérations s’y rattachent.',confirmLabel:'Activer l’année'}),
    close:y=>({title:`Clôturer ${y.label} ?`,message:'Elle ne sera plus l’année en cours. Son historique reste consultable et elle pourra être rouverte si nécessaire.',confirmLabel:'Clôturer l’année',danger:true}),
    archive:y=>({title:`Archiver ${y.label} ?`,message:'L’année passe aux archives. Rien n’est supprimé : elle reste consultable et peut être rouverte.',confirmLabel:'Archiver'}),
    reopen:y=>({title:`Rouvrir ${y.label} ?`,message:'Elle repasse en préparation. Il faudra l’activer de nouveau pour qu’elle redevienne l’année en cours.',confirmLabel:'Rouvrir'}),
  };
  async function act(y:AcademicYear,action:'activate'|'close'|'archive'|'reopen'){if(!await confirmAction(confirmText[action](y)))return;try{setBusy(y.id);setError('');if(action==='activate')await activateAcademicYear(token,y);else await transitionAcademicYear(token,y,action);toast.success(action==='activate'?`${y.label} est l’année en cours`:action==='close'?`${y.label} clôturée`:action==='archive'?`${y.label} archivée`:`${y.label} rouverte`);await onDone()}catch(e){setError(friendlyError(e))}finally{setBusy('')}}
  return <Panel title="Années scolaires" subtitle="Une année est préparée, mise en cours, clôturée puis archivée. Une année rouverte repasse en préparation.">{error&&<div className="error" role="alert">{error}</div>}
    {years.length===0&&<div className="emptyGuide"><b>Aucune année scolaire</b><p>Préparez la première année, puis activez-la : les classes, les tarifs et les inscriptions s’y rattachent.</p></div>}
    {can('settings.academic_year.create')&&(creating?<form className="gridForm validatedGridForm yearCreate" onSubmit={create} noValidate><FormField label="Libellé *" error={yearForm.formState.errors.label?.message}><input autoComplete="off" {...yearForm.register('label')}/></FormField><FormField label="Rentrée *" error={yearForm.formState.errors.start_date?.message}><DateInput {...yearForm.register('start_date')}/></FormField><FormField label="Fin d’année *" error={yearForm.formState.errors.end_date?.message}><DateInput {...yearForm.register('end_date')}/></FormField><FormField label="Début des inscriptions" hint="Facultatif, modifiable à tout moment."><DateInput {...yearForm.register('enrollment_start')}/></FormField><FormField label="Fin des inscriptions" error={yearForm.formState.errors.enrollment_end?.message} hint="Après cette date, l’inscription reste possible (inscription tardive, transfert) : elle est simplement signalée."><DateInput {...yearForm.register('enrollment_end')}/></FormField><div className="formActions"><button type="button" className="ghost" onClick={()=>setCreating(false)}>Annuler</button><button className="primaryBtn" disabled={yearForm.formState.isSubmitting}>Préparer l’année</button></div></form>:<button type="button" className="softBtn addLine" onClick={()=>setCreating(true)}>+ Préparer une nouvelle année <small>proposition : {next.label}</small></button>)}
    <div className="cardsList yearList">{years.map(y=><article key={y.id} className={y.status==='ACTIVE'?'current':''}><div><b>{y.label}</b><small>{formatDate(y.start_date)} → {formatDate(y.end_date)}</small><EnrollmentWindow token={token} year={y} editable={can('settings.academic_year.update')&&(y.status==='PREPARED'||y.status==='ACTIVE')} onDone={onDone}/></div><em className={`pill ${y.status==='ACTIVE'?'ready':''}`}>{yearStatusLabel(y.status)}</em><div className="rowActions">{y.status==='PREPARED'&&mayCarry&&yearBefore(years,y)&&<button onClick={()=>setCarry(y)}>Reprendre les réglages de {yearBefore(years,y)!.label}</button>}{y.status==='PREPARED'&&can('settings.academic_year.activate')&&(active?<small className="hint">Clôturez d’abord {active.label} pour l’activer.</small>:<button disabled={busy===y.id} onClick={()=>void act(y,'activate')}>Activer</button>)}{y.status==='ACTIVE'&&can('settings.academic_year.close')&&<button className="dangerSoft" disabled={busy===y.id} onClick={()=>void act(y,'close')}>Clôturer</button>}{y.status==='CLOSED'&&can('settings.academic_year.archive')&&<button disabled={busy===y.id} onClick={()=>void act(y,'archive')}>Archiver</button>}{(y.status==='CLOSED'||y.status==='ARCHIVED')&&can('settings.academic_year.reopen')&&<button className="ghost" disabled={busy===y.id} onClick={()=>void act(y,'reopen')}>Rouvrir</button>}</div></article>)}</div>{carry&&carryFrom&&<CarryOverYear token={token} year={carry} before={carryFrom} onDone={onDone} onClose={()=>setCarry(null)}/>}</Panel>
}


function IdentitySettings({token,overview,can,onDone}:{token:string;overview:SettingsOverview|null;can:(x:string)=>boolean;onDone:()=>Promise<void>}){const school=overview?.school;const schema=z.object({name:z.string().trim().min(2,'Nom obligatoire.'),email:z.string().trim().email('Adresse e-mail incomplète, par exemple direction@ecole.cd.').or(z.literal('')),phone:z.string().trim().regex(/^[+0-9 ()-]*$/,'Seuls les chiffres, espaces et le signe + sont acceptés.'),logo_url:z.string(),address:z.string(),city:z.string(),province:z.string(),motto:z.string().max(160,'160 caractères au plus.'),mineduc_code:z.string().trim().regex(/^[0-9A-Za-z -]*$/,'Seuls les chiffres, les lettres et le tiret sont acceptés (ex. 7-710625).').refine(v=>v.replace(/ /g,'').length<=16,'16 signes au plus.'),commune:z.string(),educational_province:z.string()});type F=z.infer<typeof schema>;const form=useForm<F>({resolver:zodResolver(schema),values:{name:school?.name??'',email:school?.email??'',phone:school?.phone??'',logo_url:school?.logo_url??'',address:school?.address??'',city:school?.city??'',province:school?.province??'',motto:school?.motto??'',mineduc_code:school?.mineduc_code??'',commune:school?.commune??'',educational_province:school?.educational_province??''},...formDefaults});const [error,setError]=useState('');const save=form.handleSubmit(async v=>{if(!school)return;try{setError('');await updateSchoolIdentity(token,{name:v.name,email:v.email||null,phone:v.phone||null,logo_url:v.logo_url||null,address:v.address||null,city:v.city||null,province:v.province||null,motto:v.motto.trim()||null,mineduc_code:v.mineduc_code.trim()||null,commune:v.commune.trim()||null,educational_province:v.educational_province.trim()||null},school.version);toast.success('Identité de l’école enregistrée');await onDone()}catch(e){setError(friendlyError(e))}});return <Panel title="École & identité" subtitle="Coordonnées institutionnelles utilisées par l’interface et les documents.">{error&&<div className="error">{error}</div>}<LogoField token={token} canUpload={can('settings.documents.manage')}/><form className="settingsEditorGrid identityForm" onSubmit={save} noValidate><fieldset disabled={!can('settings.school_identity.update')}><legend>Établissement</legend><FormField label="Nom de l’école *" error={form.formState.errors.name?.message}><input autoComplete="organization" {...form.register('name')}/></FormField><FormField label="Devise / mention" hint="Imprimée sous le nom de l’école sur les reçus et rapports (ex. Travail – Discipline – Réussite)." error={form.formState.errors.motto?.message}><input maxLength={160} {...form.register('motto')}/></FormField></fieldset><fieldset disabled={!can('settings.school_identity.update')}><legend>Contact</legend><FormField label="Téléphone" error={form.formState.errors.phone?.message}><input type="tel" inputMode="tel" autoComplete="tel" placeholder="+243 …" {...form.register('phone')}/></FormField><FormField label="E-mail" error={form.formState.errors.email?.message}><input type="email" inputMode="email" autoComplete="email" {...form.register('email')}/></FormField></fieldset><fieldset disabled={!can('settings.school_identity.update')}><legend>Adresse</legend><FormField label="Adresse"><input autoComplete="street-address" {...form.register('address')}/></FormField><FormField label="Ville"><input autoComplete="address-level2" {...form.register('city')}/></FormField><FormField label="Province"><input autoComplete="address-level1" {...form.register('province')}/></FormField></fieldset><fieldset disabled={!can('settings.school_identity.update')}><legend>Bulletin officiel</legend><p className="muted">Écrit une seule fois, imprimé sur tous les bulletins de l’école. Vous pouvez le changer quand l’État change le code.</p><FormField label="Code de l’école" hint="Le code donné par l’État, tel quel avec son tiret (ex. 7-710625) : une case par signe sur le bulletin." error={form.formState.errors.mineduc_code?.message}><input autoComplete="off" maxLength={16} placeholder="7-710625" {...form.register('mineduc_code')}/></FormField><FormField label="Commune / territoire" hint="Ex. Kampemba"><input autoComplete="off" maxLength={120} {...form.register('commune')}/></FormField><FormField label="Province éducationnelle" hint="Ex. HAUT-KATANGA 1 (ce n’est pas toujours la province)."><input autoComplete="off" maxLength={120} {...form.register('educational_province')}/></FormField></fieldset>{can('settings.school_identity.update')&&<div className="stickyActions"><button className="primaryBtn" disabled={form.formState.isSubmitting||!form.formState.isDirty}>{form.formState.isSubmitting?'Enregistrement…':'Enregistrer'}</button></div>}</form><OwnOrganisationCard token={token}/></Panel>}

// Enrollment policy as enforced by the schooling module (required fields, guardian rules). The five terrain fields stay mandatory.
const ENROLLMENT_FIXED:[string,string][]=[['last_name','Nom'],['middle_name','Post-nom'],['first_name','Prénom'],['gender','Sexe'],['class_id','Classe']];
const ENROLLMENT_OPTIONAL:[string,string][]=[['birth_date','Date de naissance'],['birth_place','Lieu de naissance'],['nationality','Nationalité'],['address','Adresse'],['previous_school','École de provenance']];
function EnrollmentPolicySettings({token,can,embedded=false}:{token:string;can:(x:string)=>boolean;embedded?:boolean}){
  const [policy,setPolicy]=useState<{version:number;payload:Record<string,unknown>}|null|undefined>(undefined);const [extra,setExtra]=useState<string[]>([]);const [guardian,setGuardian]=useState(false);const [phone,setPhone]=useState(false);const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  const editable=can('settings.enrollment_policy.manage');
  async function load(){try{setError('');const r=await getPolicy(token,'ENROLLMENT');setPolicy(r);const pl=(r?.payload??{}) as Record<string,unknown>;const req=Array.isArray(pl.required_student_fields)?pl.required_student_fields as string[]:[];setExtra(ENROLLMENT_OPTIONAL.map(([k])=>k).filter(k=>req.includes(k)));setGuardian(!!pl.guardian_required_at_enrollment);setPhone(!!pl.guardian_phone_required)}catch(e){setError(friendlyError(e))}}
  const entry = useEntryKey(token, policy !== undefined);
  useEffect(()=>{void load()},[entry]);
  async function save(e:React.FormEvent){e.preventDefault();try{setBusy(true);setError('');await putPolicy(token,'ENROLLMENT',{payload:{...(policy?.payload??{}),required_student_fields:[...ENROLLMENT_FIXED.map(([k])=>k),...extra],guardian_required_at_enrollment:guardian,guardian_phone_required:phone},status:'ACTIVE',expected_version:policy?.version??null});toast.success('Règles d’inscription enregistrées : elles s’appliquent aux prochaines inscriptions.');await load()}catch(e){setError(friendlyError(e))}finally{setBusy(false)}}
  if(policy===undefined&&!error)return <Loading/>;
  const body=<>{error&&<div className="error" role="alert">{error}</div>}
    <form className="policyForm" onSubmit={save}><fieldset disabled={!editable||busy}><legend>Informations de l’élève</legend><p className="policyHint">Toujours obligatoires : {ENROLLMENT_FIXED.map(([,l])=>l).join(', ')}.</p>
      {ENROLLMENT_OPTIONAL.map(([k,l])=><label key={k} className="switchRow"><span>{l}<small>{extra.includes(k)?'Obligatoire':'Facultatif'}</small></span><input type="checkbox" role="switch" checked={extra.includes(k)} onChange={e=>setExtra(x=>e.target.checked?[...x,k]:x.filter(y=>y!==k))}/></label>)}</fieldset>
      <fieldset disabled={!editable||busy}><legend>Responsable</legend>
      <label className="switchRow"><span>Responsable exigé à l’inscription<small>Sans responsable ni foyer existant, l’inscription est refusée.</small></span><input type="checkbox" role="switch" checked={guardian} onChange={e=>setGuardian(e.target.checked)}/></label>
      <label className="switchRow"><span>Téléphone du responsable exigé<small>Quand un responsable est saisi, son téléphone devient obligatoire.</small></span><input type="checkbox" role="switch" checked={phone} onChange={e=>setPhone(e.target.checked)}/></label></fieldset>
      {editable&&<div className="stickyActions"><button className="primaryBtn" disabled={busy}>{busy?'Enregistrement…':'Enregistrer les règles'}</button></div>}
      {!editable&&<p className="policyHint">Lecture seule : la modification demande la permission de gérer la politique d’inscription.</p>}
    </form></>;
  return embedded?body:<Panel title="Règles de saisie à l’inscription" subtitle="Informations que l’école exige pour inscrire un élève (réglage propre au Web). Les inscriptions déjà faites ne sont pas modifiées.">{body}</Panel>
}

// The logo is a stored, verified image (PNG/JPEG ≤ 1 Mo, checked by its bytes server-side), never a free URL.
function LogoField({token,canUpload}:{token:string;canUpload:boolean}){
  const [src,setSrc]=useState<string|null>(null);const [busy,setBusy]=useState(false);const [error,setError]=useState('');const input=React.useRef<HTMLInputElement>(null);
  async function load(){try{const b=await schoolLogoBlob(token);const image=b&&b.size>0&&/^image\//.test(b.type)?b:null;setSrc(old=>{if(old)URL.revokeObjectURL(old);return image?URL.createObjectURL(image):null})}catch{setSrc(null)}}
  useEffect(()=>{void load();return()=>setSrc(old=>{if(old)URL.revokeObjectURL(old);return null})},[token]);
  async function pick(f:File|undefined){if(!f)return;setError('');if(!['image/png','image/jpeg'].includes(f.type)){setError('Choisissez une image PNG ou JPEG.');return}if(f.size>1024*1024){setError('Le logo dépasse 1 Mo : réduisez l’image puis réessayez.');return}try{setBusy(true);await uploadSchoolLogo(token,f);toast.success('Logo enregistré : il apparaîtra sur les prochains documents.');await load()}catch(e){setError(friendlyError(e))}finally{setBusy(false);if(input.current)input.current.value=''}}
  return <div className="logoField"><div className="logoPreview">{src?<img src={src} alt="Logo actuel de l’école" onError={()=>setSrc(null)}/>:<span aria-hidden="true"><NavGlyph g="school" size={26}/></span>}</div><div><b>Logo de l’école</b><small>{src?'Utilisé sur les documents imprimés.':'Aucun logo : les documents s’impriment sans logo.'} PNG ou JPEG, 1 Mo maximum.</small>{error&&<span className="fieldError" role="alert">{error}</span>}</div>{canUpload&&<><input ref={input} type="file" accept="image/png,image/jpeg" hidden onChange={e=>void pick(e.target.files?.[0])}/><button type="button" className="softBtn" disabled={busy} onClick={()=>input.current?.click()}>{busy?'Envoi…':src?'Remplacer':'Ajouter un logo'}</button></>}</div>
}


// ContributionsSettings: settings_contributions.tsx (edit / deactivate, settings audit 2026-11-06).

// ProductsSettings: settings_products.tsx (stock catalogue, administrator finishing pass 2026-10-24).

