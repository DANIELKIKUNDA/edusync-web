import {hasUsableAccessToken} from './platform/access_token';
import {isWithdrawn,readRefusal,refusalSentence,type RefusalCode} from './platform/session_refusal';
import {clearAllCashierBaskets} from './platform/cashier_basket';
import {lazyPage} from './platform/lazy_page';
import {OutboxCenter,useEnrollmentReference,useSchoolOffline,useClassFinancePack,useScreenCopies} from './offline/school_sync';
import {usePlatformCopies} from './offline/platform_copies';
import {usePedagogyCopies} from './offline/pedagogy_sync';
import {setFinanceTarget} from './finance_nav';
import {startLive,useLive} from './platform/live';
import {openUnpaid} from './unpaid_nav';
import {TASK_ICON,onPedagogyTab,openPedagogyTab,tabOf} from './pedagogy_nav';
import {StandingPage} from './class_standing';
import {activeRoleId,rememberActiveRole,setActiveMembership} from './platform/active_role';
import {installApp,useInstallPrompt} from './platform/install_prompt';
import {setSchoolCurrency} from './school_currency';
import {clearPlatformContext, getPlatformAuthState, getSessionCheckState, knownContext, knownPlatform, OFFLINE_PLATFORM_TOKEN, OFFLINE_ORGANISATION_TOKEN, OFFLINE_SCHOOL_TOKEN, rememberOrganisationContext, rememberPlatformContext, rememberSchoolContext, restoreOfflineContext, setPlatformAuthState, setSessionCheckState, shouldRetryCachedSession, SIGN_IN_AFTER_MS, CACHED_SESSION_RETRY_MS, SESSION_CHECK_MS} from './platform/offline_session';
import React,{Suspense,useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react';
import {SecureLogin} from './login';
import type {OrganisationSession} from './organisation_space';
import {takeAccountLink,type AccountLink} from './account_links';
import {dismissBoot} from './platform/boot';
const OrganisationApp=lazyPage(()=>import('./organisation_space'));
const SeveralQuestionsButton=React.lazy(()=>import('./several_questions'));
const QuestionTraining=lazyPage(()=>import('./platform/question_training').then(m=>({default:m.QuestionTraining})));
const OrganisationsModule=lazyPage(()=>import('./platform/organisations').then(m=>({default:m.OrganisationsModule})));
const PersonnelPage=lazyPage(()=>import('./personnel'));
const SchoolingPage=lazyPage(()=>import('./schooling'));
const EffectifsPage=lazyPage(()=>import('./effectifs'));
const DocumentsPage=lazyPage(()=>import('./documents'));
const FinancePage=lazyPage(()=>import('./finance'));
const HomePage=lazyPage(()=>import('./home'));
const QuestionButton=React.lazy(()=>import('./questions_box').then(m=>({default:m.QuestionButton})));
const CommunicationsPage=lazyPage(()=>import('./communications'));
const SupervisionCenter=lazyPage(()=>import('./supervision_center'));
const PlatformMessaging=lazyPage(()=>import('./platform/messaging'));
const PlatformBilling=lazyPage(()=>import('./platform/billing'));
const TrialNotice=lazyPage(()=>import('./platform/trial_card').then(m=>({default:m.TrialNotice})));
const RingMe=lazyPage(()=>import('./platform/ring_me').then(m=>({default:m.RingMe})));
const SchoolSubscriptionPage=lazyPage(()=>import('./platform/school_subscription'));
const PedagogyPage=lazyPage(()=>import('./pedagogy'));
const ParentsPage=lazyPage(()=>import('./parents_school'));
const StewardshipPage=lazyPage(()=>import('./stewardship'));
const SyncAdminPage=lazyPage(()=>import('./sync_admin'));
const AccessPage=lazyPage(()=>import('./access'));
const SettingsPage=lazyPage(()=>import('./settings_page').then(m=>({default:m.SettingsPage})));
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
const TeamPage=lazyPage(()=>import('./platform/team').then(m=>({default:m.TeamPage})));
type TeamPreset={openMember?:string;addExisting?:{id:string;full_name:string;email:string};nonce:number};
const HealthPanel=lazyPage(()=>import('./platform/health').then(m=>({default:m.HealthPanel})));
const AuditPanel=lazyPage(()=>import('./platform/audit').then(m=>({default:m.AuditPanel})));
const CampaignsPanel=lazyPage(()=>import('./platform/campaigns').then(m=>({default:m.CampaignsPanel})));
import {platformMe,platformAvatarBlob,uploadPlatformAvatar,schoolAvatarVersion,schoolAvatarBlob,uploadSchoolAvatar,deleteSchoolAvatar,deletePlatformAvatar,getAccessMe,type AccessMe,type PlatformMe} from './api';
import {ScreenBoundary,ScreenError} from './platform/screen_boundary';
import {setFinanceModule} from './finance_module';
import {Button as UIButton} from './platform/ui';
import {PageTrail} from './platform/navigation';
import {PdfPreviewHost} from './platform/pdf_viewer';
import {installMobileBackCoordinator,installUnsavedFormGuard,pushMobileScreen,replaceMobileRoot} from './platform/mobile_back';
import {getPolicy,listOptions,putOption,putPolicy,schoolLogoBlob,setClassStatus,updateClass,uploadSchoolLogo,unpaidSummary,switchActiveRole,type SchoolOption} from './api';
import './settings.css';
import {DateInput} from './platform/date_input';

const BLOCKING_LABEL:Record<string,string>={ENROLL_STUDENT:'les inscriptions',GENERATE_FEES:'la génération des frais',CONFIGURE_TARIFF:'la saisie des tarifs',SEND_SMS:'l’envoi de SMS'};
const PLATFORM_TOKEN='edusync.platform.token';
const SCHOOL_SESSION='edusync.school.session';

export type SavedSchoolSession={token:string;school:SchoolLoginResult['school'];user:SchoolLoginResult['user'];permissions:string[]};

/** A reloaded or shared link to the schools or accounts screen (?school=<id>, ?user=<id>, filters) opens that screen, not the dashboard. */
const schoolsDeepLink=():'dashboard'|'schools'|'billing'|'access'|'team'|'notifications'|'audit'|'diagnostics'|'messaging'=>/[?&]billing=/.test(window.location.search)?'billing':/[?&]msg=/.test(window.location.search)?'messaging':/[?&]service=/.test(window.location.search)?'diagnostics':/[?&](aevent|aq|acat|aact|asch|aactor|ares|afrom|ato|asort)=/.test(window.location.search)?'audit':/[?&]campaign=/.test(window.location.search)?'notifications':/[?&]member=/.test(window.location.search)?'team':ACCESS_URL_KEYS.test(window.location.search)?'access':/[?&](school|q|status|config|sort|page|needs_admin|demandes)=/.test(window.location.search)?'schools':'dashboard';
function AtelierPro({token,user,onLogout,onSwitchSpace}:{token:string;user:PlatformUser;onLogout:()=>void;onSwitchSpace?:()=>void}){
  const [tab,setTab]=useState<'dashboard'|'schools'|'organisations'|'billing'|'access'|'team'|'notifications'|'audit'|'diagnostics'|'messaging'|'questions'>(schoolsDeepLink);
  // Server-computed identity and menu: a PLATFORM_CUSTOM account only sees (and only loads) what its roles open.
  const [me,setMe]=useState<PlatformMe|null>(()=>knownPlatform()?.me||null);
  const can=(key:string)=>!!me?.menu.some(m=>m.key===key);
  const has=(cap:string)=>!!me?.permissions.includes(cap);
  useEffect(()=>{replaceMobileRoot('platform',schoolsDeepLink());const h=(e:Event)=>{const d=(e as CustomEvent).detail;if(d?.edusyncScope==='platform'&&d.edusyncScreen)setTab(current=>knownPlatform()?.me.menu.some(x=>x.key===d.edusyncScreen)?d.edusyncScreen:current)};window.addEventListener('edusync:android-back',h);return()=>window.removeEventListener('edusync:android-back',h)},[]);
  const goTab=(next:typeof tab)=>{if(tab==='dashboard'&&next!=='dashboard')dashScroll.current=window.scrollY;if(next!==tab){pushMobileScreen('platform',next);/* the new screen starts with a clean URL; the left one keeps its own (back restores it) */if(window.location.search)history.replaceState(history.state,'',window.location.pathname)}setTab(next)};
  const [systemNotifications,setSystemNotifications]=useState<any>({items:[]});
  const [error,setError]=useState('');
  const [dashKey,setDashKey]=useState(0);const dashScroll=useRef(0);
  const [notificationOpen,setNotificationOpen]=useState(false);
  const [schoolsPreset,setSchoolsPreset]=useState<SchoolsPreset|null>(null);const [schoolsVisited,setSchoolsVisited]=useState(false);
  const [creatingSchool,setCreatingSchool]=useState(false);
  // The alert « Nouvelle école » pressed on this device, while EduSync is open or being restored.
  useEffect(()=>{const lead=(path:unknown)=>{if(/[?&]billing=/.test(String(path))){try{sessionStorage.removeItem('edusync.pending.push')}catch{/* private mode */}history.replaceState(history.state,'',String(path));setTab('billing');return}if(!/[?&]demandes=/.test(String(path)))return;try{sessionStorage.removeItem('edusync.pending.push')}catch{/* private mode */}setSchoolsPreset({nonce:Date.now(),openings:true});setTab('schools')};
    const rung=(e:Event)=>lead((e as CustomEvent).detail?.path);let kept:string|null=null;try{kept=sessionStorage.getItem('edusync.pending.push')}catch{/* private mode */}lead(kept);
    window.addEventListener('edusync:navigate',rung);return()=>window.removeEventListener('edusync:navigate',rung)},[]);
  const [accessPreset,setAccessPreset]=useState<AccessPreset|null>(null);const [teamPreset,setTeamPreset]=useState<TeamPreset|null>(null);const [accessVisited,setAccessVisited]=useState(false);
  // Step-up (decision 2026-10-13): sensitive actions ask for a fresh code through this dialog, then resume by themselves.
  const [stepUp,setStepUp]=useState<((ok:boolean)=>void)|null>(null);
  useEffect(()=>{setStepUpHandler(()=>new Promise<boolean>(resolve=>setStepUp(()=>resolve)));return()=>setStepUpHandler(null)},[]);
  const schoolSchema=z.object({name:z.string().trim().min(2,'Le nom de l’école est obligatoire.'),code:z.string().trim().min(2,'Le code établissement est obligatoire.').max(24,'Le code est trop long.')});type SchoolCreateForm=z.infer<typeof schoolSchema>;const schoolForm=useForm<SchoolCreateForm>({resolver:zodResolver(schoolSchema),defaultValues:{name:'',code:''},...formDefaults});
  // Lists load when their screen opens (the dashboard has its own single request): no request burst at start-up.
  async function refresh(){setDashKey(k=>k+1)}
  useEffect(()=>{let alive=true;platformMe(token).then(m=>{if(!alive)return;if(getPlatformAuthState()!=='OFFLINE_AUTHENTICATED_CACHED')rememberPlatformContext(m);setMe(m);setTab(t=>m.menu.some(x=>x.key===t)?t:(m.menu[0]?.key||'dashboard') as typeof tab)}).catch(e=>alive&&setError(friendlyError(e)));return()=>{alive=false}},[token]);
  // robot hors connexion (nuit du 31/12): the first screen of every module of the menu, prepared in the background
  usePlatformCopies(token,me?me.menu.map(x=>x.key):null,token!==OFFLINE_PLATFORM_TOKEN&&getPlatformAuthState()!=='OFFLINE_AUTHENTICATED_CACHED');
  useEffect(()=>{if(!me)return;if(tab==='schools')setSchoolsVisited(true);if(tab==='access')setAccessVisited(true)},[tab,me]);
  // Dashboard -> filtered view -> back: the dashboard stays mounted (data and scroll position kept).
  function openTarget(t:DashboardTarget){
    if(t.tab==='schools')setSchoolsPreset({status:t.status,filter:t.filter,nonce:Date.now()});
    if(t.tab==='access')setAccessPreset({activeOnly:Boolean(t.activeOnly),nonce:Date.now()});
    goTab(t.tab);window.scrollTo(0,0)}
  useLayoutEffect(()=>{if(tab==='dashboard')window.scrollTo(0,dashScroll.current)},[tab]);
  const [theme,setTheme]=usePlatformTheme(user.email);
  const [reducedMotion,setReducedMotion]=useReducedMotion(user.email,'platform');
  // Profile photo: fetched with the access token (private), shown through an object URL, initials as fallback.
  const [avatarUrl,setAvatarUrl]=useState<string|undefined>();
  async function loadAvatar(){try{const b=await platformAvatarBlob(token);setAvatarUrl(prev=>{if(prev)URL.revokeObjectURL(prev);return b?URL.createObjectURL(b):undefined})}catch{setAvatarUrl(undefined)}}
  useEffect(()=>{if(me?.avatar_version)void loadAvatar()},[me?.avatar_version]);
  useEffect(()=>()=>{if(avatarUrl)URL.revokeObjectURL(avatarUrl)},[avatarUrl]);
  const photo={url:avatarUrl,upload:async(f:File)=>{await uploadPlatformAvatar(token,f);await loadAvatar()},remove:async()=>{await deletePlatformAvatar(token);setAvatarUrl(undefined)}};
  const NAV_DEF:[typeof tab,string,string][]=[['dashboard','cockpit','Tableau de bord'],['schools','school','Écoles'],['organisations','layers','Organisations'],['access','lock','Utilisateurs & accès'],['team','users','Équipe plateforme'],['billing','finance','Abonnements'],['notifications','bell','Notifications système'],['audit','audit','Journal d’audit'],['diagnostics','pulse','État du service'],['questions','sparkles','Moteur de questions'],['messaging','bell','Messagerie']];
  const roleLabel=me?.roles.map(r=>r.label.replace(/^Manager syst[eè]me$/i,'Manager Système')).join(' · ');
  const nav:any[]=NAV_DEF.filter(([k])=>can(k)).map(([k,icon,label])=>[icon,label,tab===k,()=>goTab(k),k]);
  // Phone « ‹ » (06/12/2026): below the account's first screen (the dashboard, or its first allowed screen) it goes back.
  const platformHome=(me&&!can('dashboard')?(me.menu[0]?.key||'dashboard'):'dashboard') as typeof tab;
  return <Shell title="Plateforme EduSync" subtitle="Pilotage et administration de la plateforme EduSync" onBack={tab!==platformHome?()=>{replaceMobileRoot('platform',platformHome);setTab(platformHome);window.scrollTo(0,platformHome==='dashboard'?dashScroll.current:0)}:undefined} onLogout={onLogout} onSwitchSpace={onSwitchSpace} nav={nav} user={user} token={token} roleLabel={roleLabel} theme={theme} onTheme={setTheme} reducedMotion={reducedMotion} onReducedMotion={setReducedMotion} photo={photo}>
    <OfflineAdminBanner/>
    {error&&<div className="error">{error}</div>}
    {me&&typeof me.active_managers==='number'&&me.active_managers<(me.recommended_managers||2)&&<div className="es-alert es-alert-warn" role="status"><NavGlyph g="alert" size={16}/><span><b>Un seul Manager Système actif.</b> Ajoutez un second Manager depuis « Équipe plateforme » : en cas de téléphone perdu, il pourra rétablir votre accès sans intervention technique.</span></div>}
    {me&&tab===platformHome&&<Suspense fallback={null}><RingMe token={token} later title="Ne manquez aucun message" text="Cet appareil peut sonner quand EduSync a un message pour vous, même application fermée." done="Cet appareil sonnera pour vos messages."/></Suspense>}
    {stepUp&&<StepUpDialog token={token} onDone={ok=>{stepUp(ok);setStepUp(null)}}/>}
    {me&&has('platform.schools.read')&&<Suspense fallback={null}><SeveralQuestionsButton token={token} space="platform"/></Suspense>}
    {!me&&!error&&<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}
    {creatingSchool&&<SchoolFormDialog token={token} has={has} onClose={()=>setCreatingSchool(false)} onCreated={id=>{setCreatingSchool(false);void refresh();setSchoolsPreset({nonce:Date.now(),openId:id});goTab('schools')}}/>}
    {tab==='team'&&can('team')&&<ScreenBoundary resetKey={tab} label={tab}><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><TeamPage token={token} preset={teamPreset} onChanged={()=>{void platformMe(token).then(setMe).catch(()=>undefined)}}/></Suspense></ScreenBoundary>}
    {me&&can('dashboard')&&<div hidden={tab!=='dashboard'}><ScreenBoundary label='dashboard'><PlatformDashboard key={dashKey} token={token} userName={me?.user.full_name||user.full_name} can={can} has={has} onOpen={openTarget} onCreateSchool={()=>setCreatingSchool(true)}/></ScreenBoundary></div>}
    {can('schools')&&(schoolsVisited||tab==='schools')&&<div hidden={tab!=='schools'}><ScreenBoundary label="schools"><SchoolsModule token={token} has={has} preset={schoolsPreset} active={tab==='schools'} onChanged={()=>setDashKey(k=>k+1)}/></ScreenBoundary></div>}
    {can('access')&&(accessVisited||tab==='access')&&<div hidden={tab!=='access'}><ScreenBoundary label="access"><AccessDirectory token={token} has={has} preset={accessPreset} active={tab==='access'} onOpenSchool={id=>{setSchoolsPreset({nonce:Date.now(),openId:id});goTab('schools')}} onOpenTeam={t=>{setTeamPreset({...t,nonce:Date.now()});goTab('team')}}/></ScreenBoundary></div>}
    {tab==='questions'&&can('questions')&&<ScreenBoundary resetKey={tab} label={tab}><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><QuestionTraining token={token}/></Suspense></ScreenBoundary>}
    {tab==='organisations'&&can('organisations')&&<ScreenBoundary resetKey={tab} label={tab}><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><OrganisationsModule token={token}/></Suspense></ScreenBoundary>}
    {tab==='notifications'&&can('notifications')&&<ScreenBoundary resetKey={tab} label={tab}><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><CampaignsPanel token={token} canTeam={has('platform.collaborators.manage')}/></Suspense></ScreenBoundary>}
    {tab==='audit'&&can('audit')&&<ScreenBoundary resetKey={tab} label={tab}><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><AuditPanel token={token} canExport={has('platform.audit.export')} links={{canSchools:can('schools'),canTeam:can('team'),canAccess:can('access'),canNotify:can('notifications'),
      onOpenSchool:id=>{setSchoolsPreset({nonce:Date.now(),openId:id});goTab('schools')},onOpenMember:id=>{setTeamPreset({openMember:id,nonce:Date.now()});goTab('team')},
      onOpenUser:id=>{setAccessPreset({openUser:id,nonce:Date.now()});goTab('access')},onOpenCampaign:id=>{goTab('notifications');history.replaceState(history.state,'',`${window.location.pathname}?campaign=${id}`)}}}/></Suspense></ScreenBoundary>}
    {tab==='messaging'&&can('messaging')&&<ScreenBoundary resetKey={tab} label={tab}><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><PlatformMessaging token={token} canCredit={has('platform.sms_wallet.credit')} canAdjust={has('platform.sms_wallet.adjust')} canRetry={has('platform.messaging.retry')}/></Suspense></ScreenBoundary>}
    {tab==='billing'&&can('billing')&&<ScreenBoundary resetKey={tab} label={tab}><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><PlatformBilling token={token} has={has}/></Suspense></ScreenBoundary>}
    {tab==='diagnostics'&&can('diagnostics')&&<ScreenBoundary resetKey={tab} label={tab}><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><HealthPanel token={token} canMessaging={can('messaging')} onOpenMessaging={()=>goTab('messaging')}/></Suspense></ScreenBoundary>}
    {notificationOpen&&<PlatformNotificationDialog token={token} schools={[]} onClose={()=>setNotificationOpen(false)} onDone={async()=>{setNotificationOpen(false);setSystemNotifications(await platformSystemNotifications(token,0));await refresh()}}/>}
  </Shell>
}


function PlatformNotificationDialog({token,schools,onClose,onDone}:{token:string;schools:any[];onClose:()=>void;onDone:()=>Promise<void>}){
 const schema=z.object({title:z.string().trim().min(2,'Titre obligatoire').max(180),body:z.string().trim().min(2,'Message obligatoire').max(2000),severity:z.enum(['INFO','WARNING','CRITICAL']),target_scope:z.enum(['ALL_ACTIVE_SCHOOLS','SCHOOL']),target_school_id:z.string().optional()}).superRefine((v,c)=>{if(v.target_scope==='SCHOOL'&&!v.target_school_id)c.addIssue({code:'custom',path:['target_school_id'],message:'Choisissez une école active.'})});type F=z.infer<typeof schema>;const f=useForm<F>({resolver:zodResolver(schema),defaultValues:{title:'',body:'',severity:'INFO',target_scope:'ALL_ACTIVE_SCHOOLS',target_school_id:''},...formDefaults});const [error,setError]=useState('');const scope=f.watch('target_scope');const submit=f.handleSubmit(async v=>{try{setError('');const r=await sendPlatformSystemNotification(token,{title:v.title.trim(),body:v.body.trim(),severity:v.severity,target_scope:v.target_scope,target_school_id:v.target_scope==='SCHOOL'?v.target_school_id:null});toast.success(`Notification distribuée à ${r.recipient_count} destinataire(s)`);await onDone()}catch(e){setError(friendlyError(e))}});return <div className="wizardBackdrop"><form className="accountSecurityDialog platformNotificationDialog" onSubmit={submit} noValidate><div className="modalHead"><div><h3>Notification système</h3><p>Diffusion interne auditable. Aucun SMS ou WhatsApp n’est envoyé par cette action.</p></div><button type="button" onClick={onClose}>×</button></div><FormField label="Titre *" error={f.formState.errors.title?.message}><input {...f.register('title')}/></FormField><FormField label="Niveau *" error={f.formState.errors.severity?.message}><select {...f.register('severity')}><option value="INFO">Information</option><option value="WARNING">Avertissement</option><option value="CRITICAL">Critique</option></select></FormField><FormField label="Cible *" error={f.formState.errors.target_scope?.message}><select {...f.register('target_scope')}><option value="ALL_ACTIVE_SCHOOLS">Toutes les écoles actives</option><option value="SCHOOL">Une école</option></select></FormField>{scope==='SCHOOL'&&<FormField label="École active *" error={f.formState.errors.target_school_id?.message}><select {...f.register('target_school_id')}><option value="">Choisir…</option>{schools.filter(x=>x.status==='ACTIVE').map(x=><option key={x.id} value={x.id}>{x.name} · {x.code}</option>)}</select></FormField>}<FormField label="Message *" error={f.formState.errors.body?.message}><textarea rows={6} {...f.register('body')}/></FormField>{error&&<div className="loginFriendlyError" role="alert">{error}</div>}<div className="modalActions"><button type="button" className="ghost" onClick={onClose}>Annuler</button><button disabled={f.formState.isSubmitting}>{f.formState.isSubmitting?'Diffusion…':'Envoyer la notification'}</button></div></form></div>}


function ModuleLoader(){return <div className="moduleLoader" role="status" aria-live="polite"><span className="moduleSpinner" aria-hidden="true"/><div className="loaderLine"><i/></div><b>Ouverture du module…</b><span>Préparation de votre espace de travail</span></div>}
function Loading(){return <ModuleLoader/>}
function Kpi({icon,value,label}:{icon:string;value:React.ReactNode;label:string}){return <article><span aria-hidden="true"><NavGlyph g={icon} size={20}/></span><b>{value}</b><small>{label}</small></article>}
function Panel({title,subtitle,children}:{title:string;subtitle?:string;children:React.ReactNode}){return <section className="panel"><div className="panelHead"><div><h3>{title}</h3>{subtitle&&<p>{subtitle}</p>}</div></div>{children}</section>}

type PlatformUser={full_name:string;email:string};
// Platform bottom bar: short labels that are never cut (mobile-first pass, 2026-10-31).
const PLATFORM_SHORT:Record<string,string>={dashboard:'Pilotage',schools:'Écoles',organisations:'Groupes',billing:'Abonnements',access:'Accès',team:'Équipe',notifications:'Alertes',audit:'Journal',diagnostics:'Service',messaging:'Messages',questions:'Questions'};
function Shell({title,subtitle,onLogout,onSwitchSpace,nav,children,user,token,roleLabel,theme,onTheme,reducedMotion,onReducedMotion,photo,onBack}:{onBack?:()=>void;onSwitchSpace?:()=>void;title:string;subtitle:string;token:string;roleLabel?:string;theme:ThemePref;onTheme:(t:ThemePref)=>void;reducedMotion:boolean;onReducedMotion:(v:boolean)=>void;photo:{url?:string;upload:(f:File)=>Promise<void>;remove:()=>Promise<void>};onLogout:()=>void;nav:[string,string,boolean,(()=>void)?,string?][];children:React.ReactNode;user:PlatformUser}){const [dialog,setDialog]=useState<''|'profile'|'security'|'preferences'>('');const shellNav:ShellNavItem[]=nav.map(([icon,label,active,go,key],i)=>({key:key||label,label,icon,active,onSelect:()=>go?.(),primary:i<4,shortLabel:PLATFORM_SHORT[key||'']??label.split(' ')[0]}));const role=roleLabel||'Équipe plateforme';const context=`Plateforme EduSync · ${role}`;const account:ShellAccount={name:user.full_name||'Membre de l’équipe',email:user.email,context,role,avatarUrl:photo.url,items:[...(onSwitchSpace?[{key:'space',label:'Changer d’espace',icon:'layers',onSelect:onSwitchSpace}]:[]),{key:'profile',label:'Mon profil',icon:'user',onSelect:()=>setDialog('profile')},{key:'security',label:'Sécurité et appareils',icon:'shield',onSelect:()=>setDialog('security')},{key:'preferences',label:'Préférences',icon:'sliders',onSelect:()=>setDialog('preferences')},{key:'logout',label:'Se déconnecter',icon:'logout',onSelect:onLogout,danger:true}]};return <AppShell accountDock onBack={onBack} orgLabel="Plateforme" orgCode="Administration de la plateforme" mobileTitle="Plateforme EduSync" nav={shellNav} title={nav.find(n=>n[2])?.[1]||title} context={subtitle} tools={<>{token&&<NotificationBell token={token} canDismiss scope="platform"/>}<StatusChip/></>} account={account}>{children}{dialog==='profile'&&<ProfileDialog platform name={account.name} email={user.email} context={context} avatarUrl={photo.url} onPhotoUpload={photo.upload} onPhotoRemove={photo.remove} onClose={()=>setDialog('')}/>}{dialog==='security'&&token&&<SecurityDialog platform token={token} onClose={()=>setDialog('')} onPasswordChanged={onLogout}/>}{dialog==='preferences'&&<PreferencesDialog theme={theme} onTheme={onTheme} reducedMotion={reducedMotion} onReducedMotion={onReducedMotion} token={token} pushScope="platform" platform onClose={()=>setDialog('')}/>}</AppShell>}

// POINT 4D frozen navigation contract: ['settings','personnel','students','headcounts','home']
// Pupils not in order today, for the « Impayés » badge; refreshed by every payment (live finance events).
function useUnpaidCount(token:string,enabled:boolean){const [n,setN]=useState<number|undefined>(undefined);
  const load=()=>{if(!enabled)return;unpaidSummary(token).then(r=>setN(r.not_in_order)).catch(()=>{})};
  useEffect(load,[token,enabled]);useLive(['finance'],load);return enabled?n:undefined}
function SchoolApp({session,onLogout,onSwitchSpace}:{session:SavedSchoolSession;onLogout:()=>void;onSwitchSpace?:()=>void}){setSchoolCurrency(session.school.currency);useSchoolOffline(session);useEnrollmentReference(session);const liveToken=useRef(session.token);liveToken.current=session.token;useEffect(()=>startLive(()=>liveToken.current),[session.school.id,session.user.id]);const [dialog,setDialog]=useState<''|'profile'|'security'|'preferences'>('');const [reducedMotion,setReducedMotion]=useReducedMotion(session.user.email,`school:${session.school.id}`);const pathModule=(path:string)=>{const k=path.split('?')[0].replace(/^\//,'').split('/')[0];return ['finance','students','supervision','communications','settings','personnel','headcounts','documents','stewardship','sync','access','subscription'].includes(k)?k:'home'};const [module,setModule]=useState('home');const goModule=(next:string)=>{if(next!==module)pushMobileScreen('school',next);setModule(next)};useEffect(()=>{replaceMobileRoot('school','home');let initial=window.location.pathname;try{initial=sessionStorage.getItem('edusync.pending.push')||initial;sessionStorage.removeItem('edusync.pending.push')}catch{};const first=pathModule(initial);if(first!=='home')setModule(first);const back=(e:Event)=>{const d=(e as CustomEvent).detail;if(d?.edusyncScope==='school'&&d.edusyncScreen)setModule(d.edusyncScreen)};const navigate=(e:Event)=>{const path=(e as CustomEvent).detail?.path;if(typeof path==='string'){const next=pathModule(path);setModule(next);history.replaceState(history.state,'',path);window.scrollTo(0,0)}};window.addEventListener('edusync:android-back',back);window.addEventListener('edusync:navigate',navigate);return()=>{window.removeEventListener('edusync:android-back',back);window.removeEventListener('edusync:navigate',navigate)}},[]);const [shellYears,setShellYears]=useState<AcademicYear[]>([]);const [selectedYearId,setSelectedYearId]=useState('');useEffect(()=>{let alive=true;listYearSelector(session.token).then(years=>{if(!alive)return;setShellYears(years);const saved=localStorage.getItem(`edusync.year.${session.school.id}`);const selected=(saved&&years.some(y=>y.id===saved)?saved:years.find(y=>y.status==='ACTIVE')?.id)||years[0]?.id||'';setSelectedYearId(selected)}).catch(()=>{if(alive)setShellYears([])});return()=>{alive=false}},[session.token,session.school.id]);function selectShellYear(id:string){setSelectedYearId(id);if(id)localStorage.setItem(`edusync.year.${session.school.id}`,id)}useClassFinancePack(session.token,selectedYearId,session.permissions.includes('finance.recovery.monthly.read'));useScreenCopies(session.token,selectedYearId,session.permissions);usePedagogyCopies(session.token,session.permissions);const selectedYear=shellYears.find(y=>y.id===selectedYearId);
  // Navigation, widgets and shortcuts come from the server (/access/me, owner decision 8): effective capabilities,
  // never a guess from prefixes or role names. Until it answers, only the home entry is shown.
  const [me,setMe]=useState<AccessMe|null>(null),[meError,setMeError]=useState<unknown>(null),[meAttempt,setMeAttempt]=useState(0);
  useEffect(()=>{let alive=true;getAccessMe(session.token).then(m=>{if(alive){setFinanceModule(m.finance_module);setMe(m);setMeError(null)}}).catch(e=>{if(alive)setMeError(e)});return()=>{alive=false}},[session.token,meAttempt]);
  // « Je travaille comme… » (owner, 2026-11-30): the role chosen by this member applies once we know who is signed in;
  // the first answer was computed with all the roles, so it is asked again once with the chosen one.
  const roleRefetched=useRef(false);
  useEffect(()=>{if(!me)return;setActiveMembership(me.membership_id);if(activeRoleId()&&!roleRefetched.current){roleRefetched.current=true;setMeAttempt(x=>x+1)}},[me?.membership_id]);
  useEffect(()=>()=>setActiveMembership(null),[]);
  const heldRoles=me?.roles??[];const activeRole=heldRoles.find(r=>r.id===activeRoleId());
  async function workAs(roleId:string|null){try{await switchActiveRole(session.token,roleId,activeRoleId());rememberActiveRole(roleId);
    toast.success(roleId?`Vous travaillez comme ${heldRoles.find(r=>r.id===roleId)?.label??'ce rôle'}`:'Vous travaillez avec tous vos rôles');window.setTimeout(()=>window.location.reload(),400)}
    catch(e){toast.error(friendlyError(e))}}
  const nav=me?.navigation??[{key:'home',label:'Accueil',icon:'home'}];
  const canOpenModule=(key:string)=>nav.some(x=>x.key===key);
  useEffect(()=>{if(me&&!canOpenModule(module))setModule('home')},[me]);
  const currentLabel=nav.find(x=>x.key===module)?.label||'EduSync';
  // Phone bottom bar (mobile-first pass, 2026-10-31 — Material 3 / Apple HIG: 3 to 5 destinations, the role's own work
  // first): Accueil + the 3 modules where this member works most, read from what the server already projects for them
  // (home widgets weigh 2, shortcuts 1 — never a role name), then « Moi » (the account). It was the same 4 entries for everyone, so the
  // Intendant or the administrator had no work module in it.
  const shortLabels:Record<string,string>={home:'Accueil',subscription:'Abonnement',pedagogy:'Pédagogie',parents:'Parents',students:'Élèves',finance:'Finance',documents:'Documents',stewardship:'Intendance',headcounts:'Effectifs',personnel:'Personnel',supervision:'Alertes',standing:'Paiements',communications:'Messages',settings:'Réglages',access:nav.find(x=>x.key==='access')?.label==='Journal d’audit'?'Audit':'Accès',sync:'Synchro'};
  const weight=(key:string)=>2*(me?.widgets??[]).filter(w=>w.module===key).length+(me?.actions??[]).filter(a=>a.module===key).length;
  // Ordered by importance (the main work module right after Accueil); a module where the member has nothing on the home
  // comes only to fill the bar, and the school settings last (read-only for most roles, always reachable from the menu).
  // Executive home (owner, 2026-11-08): the promoteur / gestionnaire / responsable financier work on the money, the
  // headcounts and the pupils — never the stock first, even if a stock card exists for them.
  const execBar=(me?.widgets??[]).some(w=>w.id==='finance.pilotage')?['finance','headcounts','students'].filter(k=>nav.some(x=>x.key===k)):null;
  const ranked=execBar&&execBar.length===3?execBar:nav.filter(x=>x.key!=='home').map((x,i)=>({key:x.key,score:weight(x.key)-(x.key==='settings'||x.key==='sync'?0.5:0),i})).sort((a,b)=>b.score-a.score||a.i-b.i).slice(0,3).map(x=>x.key);
  const barRank=new Map(['home',...ranked].map((k,i)=>[k,i]));
  // Whoever collects (the server grants the « Nouvel encaissement » shortcut) works at the desk: the finance entry of the
  // bar reads « Encaisser » and opens the checkout directly (owner, 2026-10-31); the other finance screens stay in its tabs.
  const collects=(me?.actions??[]).some(a=>a.id==='checkout.new');
  const shellNavBase:ShellNavItem[]=nav.map(({icon,label,key})=>({key,label,icon:collects&&key==='finance'?'receipt':icon,active:module===key,
    onSelect:collects&&key==='finance'?()=>{setFinanceTarget('checkout');goModule('finance')}:()=>goModule(key),primary:barRank.has(key),rank:barRank.get(key),
    shortLabel:collects&&key==='finance'?'Encaisser':shortLabels[key]}));
  // « Qui n'a pas payé ? » in the phone bar (owner, 2026-11-30: « très important… préfet, directeur, caissier ») for whoever
  // follows the recovery, right after Accueil, with the number of pupils not in order today (same list, same count).
  const followsRecovery=session.permissions.includes('finance.recovery.monthly.read')&&session.permissions.includes('finance.recovery.tab.unpaid')&&canOpenModule('finance');
  const unpaidCount=useUnpaidCount(session.token,followsRecovery);
  // The entry stays highlighted while the list is shown (opened from the bar); any other destination clears it.
  const [unpaidOn,setUnpaidOn]=useState(false);useEffect(()=>{if(module!=='finance')setUnpaidOn(false)},[module]);
  const modulesNav:ShellNavItem[]=followsRecovery?[...shellNavBase.map(x=>({...x,active:x.active&&!unpaidOn,onSelect:()=>{setUnpaidOn(false);x.onSelect()},
      rank:x.primary&&(x.rank??0)>=1?(x.rank??0)+1:x.rank})),
    {key:'unpaid',label:'Qui n’a pas payé ?',shortLabel:'Impayés',icon:'alert',active:unpaidOn,primary:true,rank:1,badge:unpaidCount,
     onSelect:()=>{setUnpaidOn(true);openUnpaid({});goModule('finance')}}]:shellNavBase;
  // The work of the day, not the modules (owner, 2026-12-25): « Appel », « Cotes », « Conduite »… straight from the bar; the
  // server says which ones this member has and which take the three places. The others and the modules are in the menu.
  const [pedagogyTab,setPedagogyTab]=useState('');useEffect(()=>onPedagogyTab(setPedagogyTab),[]);
  const tasks=me?.daily_tasks??[];const held=(c:string)=>session.permissions.includes(c);
  const taskItems:ShellNavItem[]=tasks.flatMap((t,i)=>{const tab=tabOf(t.key,held);return tab===null?[]:[{key:`task-${t.key}`,label:t.label,icon:TASK_ICON[t.key],phoneOnly:true,
    active:module==='pedagogy'&&pedagogyTab===tab,primary:t.in_bar,rank:i+1,onSelect:()=>{openPedagogyTab(tab);goModule('pedagogy')}}]});
  const taskShown=module==='pedagogy'?taskItems.find(x=>x.active)?.label:undefined;
  const payments=tasks.findIndex(t=>t.key==='payments');
  // the money button opens the screen that matches the right: « Impayés », « Recouvrement » (list closed by the school) or « Paiements »
  const paymentsKey=payments<0?'':tasks[payments].target==='recovery'?'finance':tasks[payments].target;
  const shellNav:ShellNavItem[]=!tasks.length?modulesNav:modulesNav.flatMap(x=>{
    const paying=!!paymentsKey&&x.key===paymentsKey;
    const kept={...x,...(paying&&paymentsKey==='finance'?{shortLabel:tasks[payments].label,onSelect:()=>{setFinanceTarget('recovery');x.onSelect()}}:{}),behindTask:x.key==='pedagogy'&&!!taskShown,primary:x.key==='home'||(paying&&tasks[payments].in_bar),rank:x.key==='home'?0:paying?payments+1:x.rank};
    return x.key==='home'?[kept,...taskItems]:[kept]});
  const yearLabel=selectedYear?.label;
  // Profile photo of the school account (owner request 2026-11-06), like the platform: private, object URL, initials as fallback.
  const [schoolAvatar,setSchoolAvatar]=useState<string|undefined>();
  async function loadSchoolAvatar(){try{const v=await schoolAvatarVersion(session.token);const b=v?await schoolAvatarBlob(session.token):null;setSchoolAvatar(prev=>{if(prev)URL.revokeObjectURL(prev);return b?URL.createObjectURL(b):undefined})}catch{setSchoolAvatar(undefined)}}
  useEffect(()=>{void loadSchoolAvatar()},[session.token]);
  const installable=useInstallPrompt();   // owner 2026-11-30: EduSync on the home screen, in one tap
  const account:ShellAccount={name:session.user.full_name,email:session.user.email,avatarUrl:schoolAvatar,context:`${session.school.name} · ${session.school.code}`,detail:yearLabel?(/^ann[ée]e/i.test(yearLabel)?yearLabel:`Année ${yearLabel}`):undefined,role:activeRole?`Je travaille comme : ${activeRole.label}`:undefined,items:[
    ...(onSwitchSpace?[{key:'space',label:'Changer d’espace',icon:'layers',onSelect:onSwitchSpace}]:[]),
    ...(heldRoles.length>1?[...heldRoles.map(r=>({key:`role-${r.id}`,label:`Travailler comme : ${r.label}`,icon:activeRole?.id===r.id?'check':'user',onSelect:()=>{if(activeRole?.id!==r.id)void workAs(r.id)}})),
      {key:'role-all',label:'Travailler avec tous mes rôles',icon:!activeRole?'check':'users',onSelect:()=>{if(activeRole)void workAs(null)}}]:[]),
    {key:'profile',label:'Mon profil',icon:'user',onSelect:()=>setDialog('profile')},
    ...(canOpenModule('settings')?[{key:'settings',label:'Paramètres de l’école',icon:'settings',onSelect:()=>goModule('settings')}]:[]),
    {key:'security',label:'Sécurité et appareils',icon:'shield',onSelect:()=>setDialog('security')},
    {key:'preferences',label:'Préférences',icon:'sliders',onSelect:()=>setDialog('preferences')},
    ...(installable?[{key:'install',label:'Installer l’application',icon:'download',onSelect:()=>{void installApp()}}]:[]),
    {key:'logout',label:'Se déconnecter',icon:'logout',onSelect:onLogout,danger:true}]};
  const yearSelect=(where:string)=>shellYears.length>0&&<label className={`es-year es-year-${where}`} title="Année scolaire consultée"><NavGlyph g="calendar" size={15}/><span>Année</span><select aria-label="Année scolaire consultée" value={selectedYearId} onChange={e=>selectShellYear(e.target.value)}>{shellYears.map(y=><option key={y.id} value={y.id} title={y.status==='ACTIVE'?'Année en cours':y.status==='CLOSED'?'Année clôturée':undefined}>{y.code||y.label}</option>)}</select></label>;
  const tools=<>{yearSelect('top')}<ScreenBoundary compact label="questions"><Suspense fallback={null}><QuestionButton token={session.token} person={me?.membership_id??''} menu={nav} onOpen={goModule}/></Suspense></ScreenBoundary><StatusChip compact={false}/><OutboxCenter/>{session.permissions.includes('notifications.internal.read')&&<NotificationBell token={session.token} canDismiss={session.permissions.includes('notifications.internal.dismiss')}/>}</>;
  // Same shell conventions as the platform (owner decision 10): account docked in the sidebar, space switch in the
  // account menu, breadcrumb back to the home, one local boundary per screen (decision 11).
  return <AppShell accountDock onBack={module!=='home'?()=>{replaceMobileRoot('school','home');setModule('home');window.scrollTo(0,0)}:undefined} orgLabel={session.school.name} orgCode={session.school.code} drawerTools={yearSelect('drawer')} nav={shellNav} title={currentLabel} context={`${session.school.name}${yearLabel?` · ${yearLabel}`:''}`} tools={tools} account={account}>
    <OfflineAdminBanner space="SCHOOL" permissions={me?.permissions??session.permissions}/>
    {module==='home'&&session.permissions.includes('subscription.account.read')&&<Suspense fallback={null}><TrialNotice token={session.token} onOpen={()=>goModule('subscription')}/></Suspense>}
    {module==='home'&&session.permissions.includes('notifications.internal.read')&&<Suspense fallback={null}><RingMe token={session.token} scope={session.school.id} later title="Ne manquez aucun message" text="Cet appareil peut sonner quand EduSync a un message pour vous, même application fermée." done="Cet appareil sonnera pour vos messages."/></Suspense>}
    {module!=='home'&&module!=='settings'&&<PageTrail parents={[{label:'Accueil',onSelect:()=>goModule('home')}]} current={taskShown??currentLabel}/>}
    <ScreenBoundary resetKey={module} label={module}><Suspense fallback={<ModuleLoader/>}>{module==='settings'?<SettingsPage session={session} onHome={()=>goModule('home')} links={nav.filter(x=>['access','sync','documents'].includes(x.key))} onNavigate={goModule}/>:module==='subscription'?<SchoolSubscriptionPage token={session.token}/>:module==='standing'?<StandingPage token={session.token}/>:module==='pedagogy'?<PedagogyPage token={session.token} permissions={session.permissions}/>:module==='parents'?<ParentsPage token={session.token}/>:module==='personnel'?<PersonnelPage token={session.token} permissions={session.permissions} schoolName={session.school.name}/>:module==='students'?<SchoolingPage token={session.token} permissions={session.permissions} schoolName={session.school.name} onNavigate={goModule}/>:module==='headcounts'?<EffectifsPage token={session.token} permissions={session.permissions} schoolName={session.school.name} yearId={selectedYearId||undefined}/>:module==='finance'?<FinancePage yearId={selectedYearId || undefined} token={session.token} permissions={session.permissions} schoolName={session.school.name}/>:module==='documents'?<DocumentsPage token={session.token} permissions={session.permissions} schoolName={session.school.name}/>:module==='stewardship'?<StewardshipPage token={session.token} permissions={session.permissions}/>:module==='sync'?<SyncAdminPage token={session.token} permissions={session.permissions}/>:module==='access'?<AccessPage token={session.token} permissions={session.permissions} userName={session.user.full_name}/>:module==='supervision'?<SupervisionCenter token={session.token} canEvaluate={session.permissions.includes('notifications.internal.configure')}/>:module==='communications'?<CommunicationsPage token={session.token} permissions={session.permissions} schoolId={session.school.id} schoolName={session.school.name} onNavigate={goModule}/>:module==='home'?(me?<HomePage token={session.token} me={me} schoolName={session.school.name} userName={session.user.full_name} onNavigate={goModule} yearId={selectedYearId||undefined} yearLabel={selectedYear?.label}/>:meError?<ScreenError error={meError} onRetry={()=>setMeAttempt(a=>a+1)}/>:<ModuleLoader/>):<Panel title="Module" subtitle="Ce module sera activé lorsqu’il disposera de ses contrats métier certifiés."><div/></Panel>}</Suspense></ScreenBoundary>
    {dialog==='profile'&&<ProfileDialog name={session.user.full_name} email={session.user.email} context={`${session.school.name} · ${session.school.code}`} detail={yearLabel} onClose={()=>setDialog('')} avatarUrl={schoolAvatar} onPhotoUpload={async f=>{await uploadSchoolAvatar(session.token,f);await loadSchoolAvatar()}} onPhotoRemove={async()=>{await deleteSchoolAvatar(session.token);setSchoolAvatar(undefined)}}/>}
    {dialog==='security'&&<SecurityDialog token={session.token} onClose={()=>setDialog('')} onPasswordChanged={onLogout}/>}
    {dialog==='preferences'&&<PreferencesDialog reducedMotion={reducedMotion} onReducedMotion={setReducedMotion} token={session.token} pushScope={session.school.id} platform={false} canPush={session.permissions.includes('notifications.internal.read')} onClose={()=>setDialog('')}/>}
  </AppShell>}

export function App({initialLink=null}:{initialLink?:AccountLink|null}={}){
  // Account link e-mailed by EduSync (#invitation=… / #reset=…), read by main.tsx BEFORE any session restoration (fix
  // 2026-10-24: an invitation opened from the installed Android PWA stayed on the boot screen forever). An already-open
  // PWA receives a new link as a same-document navigation: hashchange, no reload.
  const [pendingLink,setPendingLink]=useState<AccountLink|null>(initialLink);
  useEffect(()=>{const h=()=>{const l=takeAccountLink();if(l){console.info('edusync.invitation',{stage:'link',result:'received-open-app'});setPendingLink(l)}};
    window.addEventListener('hashchange',h);return()=>window.removeEventListener('hashchange',h)},[]);
  useEffect(()=>{const offBack=installMobileBackCoordinator();const offDirty=installUnsavedFormGuard();return()=>{offBack();offDirty()}},[]);
  const [platformToken,setPlatformToken]=useState('');
  const [platformUser,setPlatformUser]=useState<PlatformUser>({full_name:'',email:''});
  const [schoolSession,setSchoolSession]=useState<SavedSchoolSession|null>(null);
  const [organisationSession,setOrganisationSession]=useState<OrganisationSession|null>(null);
  const [restoring,setRestoring]=useState(true);
  const [signInMessage,setSignInMessage]=useState('');
  const [reconnecting,setReconnecting]=useState(false);       // sign-in asked by the person, the copy stays behind it
  const undecided=useRef(true);                                // the server has not said yet whether this browser is signed in
  const checkSession=useRef<()=>void>(()=>undefined);
  const currentAccessToken=useRef('');
  currentAccessToken.current=schoolSession?.token||organisationSession?.token||platformToken;
  const sessionRevision=useRef(0);
  const sessionCheck=useRef<AbortController|null>(null);
  function invalidateSessionCheck(){
    undecided.current=false;setReconnecting(false);
    sessionRevision.current++;
    sessionCheck.current?.abort();
    setSessionCheckState('idle');
  }
  // Spaces of the identity (server truth): the "Changer d’espace" entry only exists when there is more than one.
  const [spaces,setSpaces]=useState<SpacesState|null>(null);const [switching,setSwitching]=useState(false);const [recovery,setRecovery]=useState<SpacesState|null>(null);
  const activeKey=schoolSession?spaceKey({scope:'SCHOOL',school_code:schoolSession.school.code}):organisationSession?spaceKey({scope:'ORGANISATION',organisation_code:organisationSession.organisation.code}):platformToken?'PLATFORM':'';
  useEffect(()=>{if(!activeKey){setSpaces(null);return}let alive=true;rememberSpace(activeKey);fetchSpaces().then(x=>{if(alive)setSpaces(x)}).catch(()=>undefined);return()=>{alive=false}},[activeKey]);
  /* Applies the server's answer to a change of space: the previous space is forgotten entirely (its screens are
     unmounted, its token is already dead server-side); each space keeps its own last page and filters. */
  function applySpace(r:any){
    setSwitching(false);setRecovery(null);
    if(!r){clear();return}
    invalidateSessionCheck();
    try{if(activeKey)sessionStorage.setItem(`edusync.url.${activeKey}`,window.location.search)}catch{/* facultatif */}
    const next=spaceKey({scope:r.scope,school_code:r.school?.code,organisation_code:r.organisation?.code});
    let saved='';try{saved=sessionStorage.getItem(`edusync.url.${next}`)||''}catch{/* facultatif */}
    history.replaceState(null,'',window.location.pathname+saved);
    if(r.scope==='ORGANISATION')openOrganisation({token:r.access_token,organisation:r.organisation,user:r.user});
    else if(r.scope==='SCHOOL'){setPlatformToken('');openSchool({token:r.access_token,school:r.school,user:r.user,permissions:r.permissions||[]})}
    else{setSchoolSession(null);setOrganisationSession(null);setPlatformUser({full_name:r.user?.full_name||'',email:r.user?.email||''});setPlatformToken(r.access_token)}
    toast.success(r.scope==='SCHOOL'?`Espace ouvert : ${r.school?.name}`:r.scope==='ORGANISATION'?`Espace ouvert : ${r.organisation?.name}`:'Espace ouvert : Plateforme EduSync');
  }
  // The access was withdrawn, confirmed by the server: the copy of this device is forgotten, the operations waiting to be sent
  // are kept for the next sign-in of the same person. Nothing else than a confirmed refusal or « Se déconnecter » comes here.
  function withdraw(code:RefusalCode){
    invalidateSessionCheck();clearPlatformContext();setPlatformToken('');setSchoolSession(null);setOrganisationSession(null);
    setSignInMessage(refusalSentence(code));
  }
  // The token of the current space can no longer be renewed: only this space was withdrawn (the identity picks another one
  // without signing in again), or the renewal is asked again and its cause decides (session_refusal.ts).
  const checking=useRef(false);
  async function onRefused(){
    if(checking.current)return;
    checking.current=true;
    const revision=sessionRevision.current;
    try{
      const st=await fetchSpaces();
      if(revision!==sessionRevision.current)return;
      if(st&&!st.current_valid&&st.contexts.length)setRecovery(st);
      else if(!st)checkSession.current();
    }catch{/* réseau : l’écran courant signale l’erreur */}
    finally{checking.current=false}
  }
  useEffect(()=>{const h=()=>{void onRefused()};window.addEventListener('edusync:space-check',h);return()=>window.removeEventListener('edusync:space-check',h)},[]);
  useEffect(()=>{
    let alive=true, running=false, first=true;
    let lastSuccessfulCheck=0;
    restoreOfflineContext();
    async function restore(){
      if(running)return;
      // An account link is handled first: no session restoration behind it, and the boot screen is released at once
      // (the former early return here never ended `restoring`: endless boot screen).
      if(initialLink){if(alive)setRestoring(false);return}
      running=true;
      const revision=sessionRevision.current;
      const isCurrent=()=>alive&&revision===sessionRevision.current;
      const lost=getSessionCheckState()==='reconnect';if(!lost)setSessionCheckState('checking');     // « Se reconnecter » stays until it is solved
      let interrupted=false,reconnect=false;
      let refreshStatus:number|undefined;
      // Offline first (owner, 2026-11-15, slow network: Google itself took 5 s): when this device already knows the session,
      // the app opens AT ONCE on it and checks with the server in the background — never a boot screen waiting for the network.
      if(first){first=false;if(knownContext()){applyCachedContext();if(alive)setRestoring(false)}}
      // Never wait forever for the session service, but give a slow network its chance (30 s, was 10 s).
      const ctl=new AbortController();
      sessionCheck.current=ctl;
      const timer=window.setTimeout(()=>ctl.abort(),SESSION_CHECK_MS);
      // Nobody known here: the sign-in shows without waiting for a slow server; if it confirms, the space opens by itself.
      const signIn=window.setTimeout(()=>{if(isCurrent())setRestoring(false)},SIGN_IN_AFTER_MS);
      try{
        let r=await refreshAccessSession(ctl.signal);
        refreshStatus=r.status;
        if(!isCurrent())return;
        if(r.status===401||r.status===403){
          let code=await readRefusal(r);
          if(!isWithdrawn(code)){
            // Owner, 2026-11-15 (« obligé de se reconnecter »): a renewal sent just before the phone slept can carry an OLD key
            // although the sign-in is alive. Asked once more with the current key before concluding anything.
            r=await refreshAccessSession(ctl.signal);refreshStatus=r.status;
            if(!isCurrent())return;
            if(r.status===401||r.status===403)code=await readRefusal(r);
          }
          if(r.status===401||r.status===403){
            if(isWithdrawn(code)){
              // Perhaps only this space was withdrawn: the identity then picks another one. No answer never means « signed out ».
              const st=await fetchSpaces(ctl.signal).catch(()=>null);
              if(!isCurrent())return;
              withdraw(code);if(st&&!st.current_valid&&st.contexts.length)setRecovery(st);
              if(alive)setRestoring(false);
              return;
            }
            undecided.current=false;
            if(knownContext()){reconnect=true;if(!hasUsableAccessToken(currentAccessToken.current))applyCachedContext()}
            else{setPlatformToken('');setSchoolSession(null);setOrganisationSession(null)}
            return;
          }
        }
        if(!r.ok)throw new Error('SESSION_SERVICE_UNAVAILABLE');
        const d=await r.json();if(!isCurrent())return;
        if(!d.access_token)throw new Error('SESSION_SERVICE_UNAVAILABLE');
        lastSuccessfulCheck=Date.now();undecided.current=false;setSignInMessage('');setReconnecting(false);
        if(d.scope==='SCHOOL'&&d.school&&d.user){setPlatformAuthState('ONLINE_AUTHENTICATED');setPlatformToken('');openSchool({token:d.access_token,school:d.school,user:d.user,permissions:d.permissions||[]});}
        else if(d.scope==='ORGANISATION'&&d.organisation&&d.user)openOrganisation({token:d.access_token,organisation:d.organisation,user:d.user});
        else if(d.scope==='PLATFORM'){
          const previous=knownPlatform();
          if(previous&&d.user?.email&&previous.me.user.email.toLowerCase()!==d.user.email.toLowerCase())clearPlatformContext();
          setPlatformAuthState('ONLINE_AUTHENTICATED');setPlatformToken(d.access_token);
          if(d.user)setPlatformUser({full_name:d.user.full_name,email:d.user.email});
        }
      }catch(error){
        console.warn('EduSync session verification interrupted',{kind:error instanceof Error?error.name:'unknown',status:refreshStatus});
        // A timeout is not proof of revocation. Restore display-only context,
        // never a cached bearer token or authority to perform a mutation.
        // How long it stays usable: OFFLINE_DAYS (offline_session.ts).
        if(!isCurrent())return;
        interrupted=true;
        // A background timeout must not downgrade an access token that is still usable.
        // A truly refused session is handled above, before this transient-error path.
        if(!hasUsableAccessToken(currentAccessToken.current))applyCachedContext();
      }finally{
        clearTimeout(timer);clearTimeout(signIn);
        running=false;
        if(sessionCheck.current===ctl)sessionCheck.current=null;
        if(isCurrent()){
          setSessionCheckState(reconnect||(interrupted&&lost)?'reconnect':interrupted?'interrupted':'idle');
          setRestoring(false);
        }
      }
    }
    function applyCachedContext(){
      if(!alive)return;
      const cached=knownContext();
      if(cached?.kind==='PLATFORM'){setPlatformAuthState('OFFLINE_AUTHENTICATED_CACHED');setPlatformUser(cached.me.user);setPlatformToken(OFFLINE_PLATFORM_TOKEN);}
      else if(cached?.kind==='ORGANISATION'){setPlatformAuthState('OFFLINE_AUTHENTICATED_CACHED');setOrganisationSession(s=>s?.token===OFFLINE_ORGANISATION_TOKEN?s:{...(s||cached.session),token:OFFLINE_ORGANISATION_TOKEN});}
      else if(cached?.kind==='SCHOOL'){setPlatformAuthState('OFFLINE_AUTHENTICATED_CACHED');setSchoolSession(s=>s?.token===OFFLINE_SCHOOL_TOKEN?s:{...(s||cached.session),token:OFFLINE_SCHOOL_TOKEN});}
    }
    // The browser's online/offline events are only hints (networks drop for a second or two): connectivity.ts verifies with
    // the server and publishes OFFLINE (→ offline mode) or ONLINE (→ the session is restored here) once confirmed.
    // Every time the server answers again after a doubt (even a short one), the session is revalidated: a revocation decided
    // meanwhile is obeyed, and a session reopened from the device becomes online again.
    let lastNet='ONLINE';
    const probe=(e:Event)=>{const s=(e as CustomEvent).detail?.state;const back=s==='ONLINE'&&(lastNet!=='ONLINE'||shouldRetryCachedSession());lastNet=s||lastNet;
      // The server has already said « sign in again »: a hesitating network is no reason to ask it again (a wake-up or « Se reconnecter » is).
      if(back&&getSessionCheckState()!=='reconnect'&&(knownContext()||undecided.current))void restore()};
    window.addEventListener('edusync:connectivity',probe);
    // Owner, 2026-11-15: « En ligne » next to « Hors connexion ». A session reopened from the device because the first check
    // timed out stayed cached for good when the network itself never dropped (no OFFLINE → ONLINE transition to wait for).
    // While the session is cached and the browser is online, it is revalidated every CACHED_SESSION_RETRY_MS.
    const retry=window.setInterval(()=>{if(getSessionCheckState()==='reconnect')return;if(shouldRetryCachedSession()||((knownContext()||undecided.current)&&navigator.onLine!==false&&getSessionCheckState()==='interrupted'))void restore()},CACHED_SESSION_RETRY_MS);
    const retryNow=()=>{if(knownContext()&&navigator.onLine!==false&&(shouldRetryCachedSession()||Date.now()-lastSuccessfulCheck>=60_000))void restore()};   // « Réessayer maintenant » of the reconnection banner
    window.addEventListener('edusync:session-retry',retryNow);
    const back=()=>{if(undecided.current&&!knownContext())void restore()};window.addEventListener('online',back);
    checkSession.current=()=>void restore();
    void restore();
    return()=>{alive=false;window.removeEventListener('online',back);sessionCheck.current?.abort();window.clearInterval(retry);window.removeEventListener('edusync:session-retry',retryNow);window.removeEventListener('edusync:connectivity',probe)};
  },[]);
  useEffect(()=>{const h=(e:Event)=>{const d=(e as CustomEvent).detail||{};if(!d.token)return;if(d.scope==='SCHOOL')setSchoolSession(prev=>prev?{...prev,token:d.token}:prev);else if(d.scope==='ORGANISATION')setOrganisationSession(prev=>prev?{...prev,token:d.token}:prev);else setPlatformToken(prev=>prev?d.token:prev)};window.addEventListener('edusync:token-refreshed',h);return()=>window.removeEventListener('edusync:token-refreshed',h)},[]);
  useEffect(()=>{const h=()=>setReconnecting(true);window.addEventListener('edusync:reconnect',h);return()=>window.removeEventListener('edusync:reconnect',h)},[]);
  /** « Se déconnecter », asked by the person: the only place that ends the sign-in on the server. */
  function clear(){invalidateSessionCheck();setSignInMessage('');clearAllCashierBaskets();clearPlatformContext();setRecovery(null);setSwitching(false);void fetch('/api/v1/auth/logout',{method:'POST',credentials:'include'}).catch(()=>{});localStorage.removeItem(PLATFORM_TOKEN);localStorage.removeItem(SCHOOL_SESSION);setPlatformToken('');setSchoolSession(null);setOrganisationSession(null)}
  // No other space stays open behind it; its copy makes it open without network (offline/organisation_copies.ts).
  function openOrganisation(next:OrganisationSession){rememberOrganisationContext(next);setPlatformAuthState('ONLINE_AUTHENTICATED');setPlatformToken('');setSchoolSession(null);setOrganisationSession(next)}
  // A school session validated online becomes the school's offline context BEFORE its screens mount, so their first
  // reads (/access/me, settings…) are already kept for an offline reopening.
  function openSchool(next:SavedSchoolSession){if(next.token!==OFFLINE_SCHOOL_TOKEN)rememberSchoolContext(next);setOrganisationSession(null);setSchoolSession(next)}
  // A school session validated online becomes the school's offline context (display only, no token).
  useEffect(()=>{if(schoolSession&&schoolSession.token!==OFFLINE_SCHOOL_TOKEN&&getPlatformAuthState()!=='OFFLINE_AUTHENTICATED_CACHED')rememberSchoolContext(schoolSession)},[schoolSession]);
  useEffect(()=>{if(!restoring)dismissBoot()},[restoring]);
  // While the persistent session is checked, the static boot screen (index.html) stays on screen: one continuous start.
  if(restoring)return null;
  // A link received while a session is open (PWA already open): the link screen first, then back to the open space.
  if(pendingLink&&(schoolSession||organisationSession||platformToken))return <SecureLogin key={`link:${pendingLink.token.slice(0,8)}`} initialLink={pendingLink} onLinkHandled={()=>setPendingLink(null)}
    onPlatform={(token,user)=>{invalidateSessionCheck();setPendingLink(null);setSchoolSession(null);setOrganisationSession(null);setPlatformUser(user);setPlatformToken(token)}} onOrganisation={s=>{invalidateSessionCheck();setPendingLink(null);openOrganisation(s)}} onSchool={s=>{invalidateSessionCheck();setPendingLink(null);setPlatformToken('');openSchool(s)}}/>;
  if(recovery)return <SpaceRecovery spaces={recovery} onSwitched={applySpace} onLogout={()=>{setRecovery(null);clear()}}/>;
  // The space stays mounted under the sign-in, so that nothing being typed is lost if the person comes back to it. The keys
  // below carry the person: somebody else signing in here gets fresh screens, never those left open by the previous one.
  const reconnect=reconnecting&&<div className="es-reconnect-layer"><SecureLogin key="reconnect" onContinue={()=>setReconnecting(false)}
    onPlatform={(token,user)=>{invalidateSessionCheck();setSchoolSession(null);setPlatformAuthState('ONLINE_AUTHENTICATED');setPlatformUser(user);setPlatformToken(token)}} onOrganisation={s=>{invalidateSessionCheck();openOrganisation(s)}} onSchool={s=>{invalidateSessionCheck();setPlatformToken('');openSchool(s)}}/></div>;
  const switcher=switching&&<div className="es-stepup-layer es-space-layer"><SpaceSwitcher onClose={()=>setSwitching(false)} onSwitched={applySpace}/></div>;
  const openSwitcher=spaces&&spaces.contexts.length>1?()=>setSwitching(true):undefined;
  if(schoolSession)return <><SchoolApp key={`school:${schoolSession.school.id}:${schoolSession.user.id}`} session={schoolSession} onLogout={clear} onSwitchSpace={openSwitcher}/>{switcher}{reconnect}<PdfPreviewHost/></>;
  if(organisationSession)return <><ScreenBoundary label="organisation"><Suspense fallback={<div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}><OrganisationApp key={`organisation:${organisationSession.organisation.id}:${organisationSession.user.id}`} session={organisationSession} onLogout={clear} onSwitchSpace={openSwitcher}/></Suspense></ScreenBoundary>{switcher}{reconnect}{reconnect}<PdfPreviewHost/></>;
  if(platformToken)return <><AtelierPro key={`platform:${platformUser.email}`} token={platformToken} user={platformUser} onLogout={clear} onSwitchSpace={openSwitcher}/>{switcher}{reconnect}<PdfPreviewHost/></>;
  return <SecureLogin key='login' signInMessage={signInMessage} initialLink={pendingLink} onLinkHandled={()=>setPendingLink(null)}
    onPlatform={(token,user)=>{invalidateSessionCheck();setSignInMessage('');setPendingLink(null);setPlatformUser(user);setPlatformToken(token)}} onOrganisation={s=>{invalidateSessionCheck();setSignInMessage('');setPendingLink(null);openOrganisation(s)}} onSchool={s=>{invalidateSessionCheck();setSignInMessage('');setPendingLink(null);openSchool(s)}}/>;
}
