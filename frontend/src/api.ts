import type {AgentFamilies,AgentTask,AnswerInput} from './finance_agent';
import type {AttendanceReport,CallInput,ClassCall,ContactInput,CorrectionInput,DayCalls,ExcuseInput,MonthRegister,SchoolDaysSettings,WatchList} from './attendance';
import type {PrintedSchool} from './offline/student_exports';
import {namedBlob} from './document_io';
import {studentImportTemplateCopyPath,contributionRegisterPath,enrollmentRegisterCopyPath,depositsCopyPath,headcountsCopyPath} from './offline/screen_copies';
import { explainHttpError, friendlyHttpMessage, reportTechnical, UserFacingError } from './platform/errors';
import {schoolCurrency} from './school_currency';

export type School={id:string;name:string;code:string;status:'ACTIVE'|'SUSPENDED'|'DISABLED';logo_url?:string|null;email?:string|null;phone?:string|null;version:number};
export type PlatformLoginResult={access_token:string;token_type:'bearer';expires_in:number;scope:'PLATFORM';user:{id:string;email:string;full_name:string}};
export type SchoolLoginResult={access_token:string;token_type:'bearer';expires_in:number;scope:'SCHOOL';user:{id:string;email:string;full_name:string};school:{id:string;code:string;name:string;currency?:'CDF'|'USD'};permissions:string[]};
export type ReadinessItem={code:string;label:string;state:'READY'|'TO_CONFIRM'|'TO_COMPLETE'|'NOT_APPLICABLE';detail:string;blocking_only_for:string[]};
export type SettingsOverview={school:{id:string;code:string;name:string;email?:string|null;phone?:string|null;logo_url?:string|null;address?:string|null;city?:string|null;province?:string|null;motto?:string|null;mineduc_code?:string|null;commune?:string|null;educational_province?:string|null;version:number};readiness:{percent:number;global_blocking:false;items:ReadinessItem[]};bootstrap?:{suggested_year_code?:string|null;internal_notifications_enabled:boolean;external_sms_enabled:boolean;version:number}|null};
export type AcademicYear={id:string;code:string;label:string;start_date:string;end_date:string;status:'PREPARED'|'ACTIVE'|'CLOSED'|'ARCHIVED';version:number;enrollment_start?:string|null;enrollment_end?:string|null};
export type SchoolSection={id:string;code:string;label:string;enabled:boolean;version:number};
export type SchoolClass={id:string;academic_year_id:string;section_id:string;option_id?:string|null;reference_code?:string|null;code:string;label:string;enabled:boolean;status?:'ACTIVE'|'INACTIVE'|'ARCHIVED';student_count?:number;academic_year_status?:string;version:number;section_code?:string;section_label?:string;academic_year_code?:string;academic_year_label?:string};
export type FeeType={id:string;code:string;label:string;periodicity:'ONE_TIME'|'MONTHLY'|'PERIODIC'|'OPTIONAL';default_currency:'CDF'|'USD';regulatory:boolean;enabled:boolean;version:number};
export type TariffScope='SCHOOL'|'SECTION'|'ACADEMIC_CLASS'|'OPTION_GROUP'|'CLASS';
export type TariffStatus='ACTIVE'|'PENDING_OFFICIAL'|'INACTIVE';
export type Tariff={id:string;academic_year_id:string;fee_type_id:string;class_id?:string|null;section_id?:string|null;option_id?:string|null;scope_type:TariffScope;scope_ref:string;scope_label?:string|null;effective_from:string;status:TariffStatus;source_reference?:string|null;currency:'CDF'|'USD';amount:string|null;billing_months:string[];enabled:boolean;version:number;fee_code?:string;fee_label?:string;fee_periodicity?:string;class_label?:string|null;section_label?:string|null;priority?:number};
export type BillingPolicy={billing_months:string[];month_due_at_enrollment:string|null;departure_month_not_due_until_day?:number|null;version:number|null};
export type ReferenceCatalog={sections:{code:string;label:string;sort_order:number}[];classes:{code:string;section_code:string;label:string;sort_order:number}[];fee_types:{code:string;label:string;periodicity:FeeType['periodicity'];default_currency:'CDF'|'USD';sort_order:number}[]};

const API=import.meta.env.VITE_API_BASE_URL ?? '/api/v1';

async function errorDetail(r:Response, fallback:string){let body:unknown=null;try{body=await r.clone().json();reportTechnical(body,`HTTP ${r.status}`)}catch{/* réponse non JSON */}return r.status?explainHttpError(r.status,body):fallback}
function auth(token:string){return {'Authorization':`Bearer ${token}`,'Content-Type':'application/json'};}
function mutationHeaders(token:string,extra:Record<string,string>={}){return {...auth(token),'Idempotency-Key':crypto.randomUUID(),...extra}}

/** Platform accounts (option B): after the password the server asks for the second factor instead of opening a session. */
export type MfaStep={mfa_required:boolean;mfa_enrollment_required:boolean;mfa_token:string;expires_in:number;scope:'PLATFORM'|'SCHOOL'|'ORGANISATION';methods:('TOTP'|'RECOVERY_CODE')[]};
export function isMfaStep(r:unknown):r is MfaStep{return !!r&&typeof (r as {mfa_token?:unknown}).mfa_token==='string'}
export type MfaEnrollment={secret:string;otpauth_uri:string;qr_svg:string;account:string;issuer:string;digits:number;period:number};
export type PlatformMfaStatus={enrolled:boolean;method:'TOTP'|null;confirmed_at:string|null;recovery_codes_remaining:number;required:boolean;self_disable_allowed:boolean};
export class MfaError extends Error{constructor(public status:number,message:string){super(message)}}
async function mfaFailure(r:Response):Promise<never>{let detail='';try{const b=await r.json();if(typeof b?.detail==='string'&&b.detail.length<240)detail=b.detail}catch{/* non JSON */}throw new MfaError(r.status,detail||friendlyHttpMessage(r.status))}
async function mfaPost<T>(path:string,body:unknown):Promise<T>{const r=await fetch(`${API}/auth/mfa${path}`,{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok)return mfaFailure(r);return r.json() as Promise<T>}
export function mfaVerify(mfa_token:string,input:{code?:string;recovery_code?:string}){return mfaPost<PlatformLoginResult&{recovery_codes_remaining?:number}>('/verify',{mfa_token,...input})}
export function mfaEnrollStart(mfa_token:string){return mfaPost<MfaEnrollment>('/enroll/start',{mfa_token})}
export function mfaEnrollConfirm(mfa_token:string,code:string){return mfaPost<PlatformLoginResult&{recovery_codes:string[]}>('/enroll/confirm',{mfa_token,code})}
export async function platformMfaStatus(token:string){return json<PlatformMfaStatus>(await fetch(`${API}/auth/platform/mfa`,{headers:auth(token),cache:'no-store'}),'État de la validation en deux étapes indisponible')}
export async function platformStepUp(token:string,code:string):Promise<{confirmed:boolean;valid_seconds:number}>{const r=await fetch(`${API}/auth/platform/mfa/step-up`,{method:'POST',headers:auth(token),body:JSON.stringify({code})});if(!r.ok)return mfaFailure(r);return r.json()}
export async function regenerateRecoveryCodes(token:string,code:string):Promise<{recovery_codes:string[]}>{const r=await fetch(`${API}/auth/platform/mfa/recovery-codes`,{method:'POST',headers:auth(token),body:JSON.stringify({code})});if(!r.ok)return mfaFailure(r);return r.json()}

/** N2: a temporary password set by a school must be replaced before any session (owner decision 2026-10-14). */
export type PasswordChangeStep={password_change_required:true;change_token:string;expires_in:number};
export function isPasswordChangeStep(r:unknown):r is PasswordChangeStep{return !!r&&(r as {password_change_required?:unknown}).password_change_required===true}
export async function firstPasswordChange(change_token:string,new_password:string):Promise<{changed:boolean}>{const r=await fetch(`${API}/auth/password/first-change`,{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},body:JSON.stringify({change_token,new_password})});if(!r.ok)return mfaFailure(r);return r.json()}

export async function loginPlatform(email:string,password:string):Promise<PlatformLoginResult|MfaStep>{
  const r=await fetch(`${API}/auth/login`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password,scope:'PLATFORM'})});
  if(!r.ok)throw new HttpLoginError(r.status);return r.json();
}
export type LoginContext={scope:'SCHOOL'|'PLATFORM'|'ORGANISATION';school_code:string|null;organisation_code?:string|null;label:string};
export type OrganisationLoginResult={access_token:string;token_type:'bearer';expires_in:number;scope:'ORGANISATION';user:{id:string;email:string;full_name:string};organisation:{id:string;code:string;name:string;role_label:string}};
export type AutoLoginResult=PlatformLoginResult|SchoolLoginResult|OrganisationLoginResult|MfaStep|PasswordChangeStep|{choice_required:true;contexts:LoginContext[]};
/** Sign-in without a school code: the server determines the context after authentication. When the account
 * opens several spaces it returns the list and no session is created until the user picks one. */
export async function loginAuto(email:string,password:string):Promise<AutoLoginResult>{
  const r=await fetch(`${API}/auth/login`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password,scope:'AUTO'})});
  if(!r.ok)throw new HttpLoginError(r.status);return r.json();
}
export class HttpLoginError extends Error{constructor(public status:number){super(`HTTP ${status}`)}}
export async function loginSchool(email:string,password:string,schoolCode:string):Promise<SchoolLoginResult>{
  const r=await fetch(`${API}/auth/login`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password,scope:'SCHOOL',school_code:schoolCode})});
  if(!r.ok)throw new Error(await errorDetail(r,'Connexion école impossible'));return r.json();
}

export async function loginOrganisation(email:string,password:string,organisationCode:string):Promise<OrganisationLoginResult|MfaStep>{
  const r=await fetch(`${API}/auth/login`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password,scope:'ORGANISATION',organisation_code:organisationCode})});
  if(!r.ok)throw new HttpLoginError(r.status);return r.json();
}

export async function changeMyPassword(token:string,input:{current_password:string;new_password:string}){const r=await fetch(`${API}/auth/password`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Modification du mot de passe impossible'));return r.json();}
export async function listSchools(token:string):Promise<School[]>{const r=await fetch(`${API}/platform/schools`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Chargement impossible'));return r.json();}
export async function createSchool(token:string,input:{name:string;code:string}):Promise<School>{const r=await fetch(`${API}/platform/schools`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Création impossible'));return r.json();}
export type DashboardWatchItem={key:string;tone:'action'|'info';count:number;title:string;detail:string;target:{tab:string;status?:string;filter?:string}|null};
export type PlatformDashboardData={kpis:{schools:number;active_schools:number;active_accesses:number;actions_required:number};watchlist:DashboardWatchItem[];trend:{months:{month:string;active:number}[];has_data:boolean};recent_activity:{id:string;occurred_at:string;action:string;entity_type:string;result:string;school_code:string|null;school_name:string|null;actor:string|null}[]|null;generated_at:string};
export async function platformDashboard(token:string,signal?:AbortSignal):Promise<PlatformDashboardData>{const r=await fetch(`${API}/platform/dashboard`,{headers:auth(token),signal});if(!r.ok)throw new Error(await errorDetail(r,'Tableau de bord indisponible'));return r.json();}
export async function platformSchoolsPage(token:string,q='',status='',offset=0,needsAdmin=false):Promise<any>{const r=await fetch(`${API}/platform/schools-page${qp({q:q||undefined,status:status||undefined,needs_admin:needsAdmin?'true':undefined,offset,limit:50})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Annuaire des écoles indisponible'));return r.json();}
export async function platformAccess(token:string,q='',offset=0,activeOnly=false):Promise<any>{const r=await fetch(`${API}/platform/access${qp({q:q||undefined,active_only:activeOnly?'true':undefined,offset,limit:50})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Accès plateforme indisponibles'));return r.json();}
export async function platformAudit(token:string,cursor?:{at:string;id:string}):Promise<any>{const r=await fetch(`${API}/platform/audit${qp({limit:50,cursor_at:cursor?.at,cursor_id:cursor?.id})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Audit plateforme indisponible'));return r.json();}
export async function platformSystemNotifications(token:string,offset=0):Promise<any>{const r=await fetch(`${API}/platform/system-notifications${qp({offset,limit:50})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Notifications système indisponibles'));return r.json();}
export async function sendPlatformSystemNotification(token:string,input:{title:string;body:string;severity:'INFO'|'WARNING'|'CRITICAL';target_scope:'ALL_ACTIVE_SCHOOLS'|'SCHOOL';target_school_id?:string|null}):Promise<any>{const r=await fetch(`${API}/platform/system-notifications`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Envoi de la notification système impossible'));return r.json();}
export async function platformDiagnostics(token:string):Promise<any>{const r=await fetch(`${API}/platform/diagnostics`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Diagnostics indisponibles'));return r.json();}
export async function platformSuspendSchool(token:string,schoolId:string,reason:string):Promise<any>{const r=await fetch(`${API}/platform/schools/${schoolId}/suspend`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Suspension impossible'));return r.json();}
export async function platformReactivateSchool(token:string,schoolId:string):Promise<any>{const r=await fetch(`${API}/platform/schools/${schoolId}/reactivate`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new Error(await errorDetail(r,'Réactivation impossible'));return r.json();}
export async function platformBootstrapAdmin(token:string,schoolId:string,input:{email:string;full_name:string;password:string}):Promise<any>{const r=await fetch(`${API}/platform/schools/${schoolId}/bootstrap-admin`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Création de l’administrateur impossible'));return r.json();}

export async function getSettingsOverview(token:string):Promise<SettingsOverview>{const r=await fetch(`${API}/settings/overview`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Paramètres indisponibles'));return r.json();}
export async function getReferenceCatalog(token:string):Promise<ReferenceCatalog>{const r=await fetch(`${API}/settings/reference-catalog`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Référentiel indisponible'));return r.json();}
export async function updateSchoolIdentity(token:string,input:{name:string;email?:string|null;phone?:string|null;logo_url?:string|null;address?:string|null;city?:string|null;province?:string|null;motto?:string|null;mineduc_code?:string|null;commune?:string|null;educational_province?:string|null},version:number){const r=await fetch(`${API}/settings/identity`,{method:'PATCH',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Mise à jour impossible'));return r.json();}

export async function listAcademicYears(token:string):Promise<AcademicYear[]>{const r=await fetch(`${API}/settings/academic-years`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Années indisponibles'));return r.json();}
// Shell year selector: every school member may see the years (non-sensitive), unlike year administration.
export async function listYearSelector(token:string):Promise<AcademicYear[]>{const r=await fetch(`${API}/settings/academic-years/selector`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Années scolaires indisponibles'));return r.json();}
export type CarriedKind='CLASSES'|'PRICES'|'ARRIVALS'|'DISCOUNTS'|'ADMISSION'|'PROGRAMMES'|'CRITERIA';
export type CarriedOver={carried:Record<CarriedKind,number>;left:string[]};
/** What a year would hand over to the next one, counted before anything is written. */
export async function yearToCarryOver(token:string,yearId:string):Promise<Record<CarriedKind,number>>{const r=await fetch(`${API}/settings/academic-years/${yearId}/to-carry-over`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Réglages de l’année indisponibles'));return r.json();}
export async function carryOverYear(token:string,yearId:string,sourceId:string,answers:{prices:'SAME'|'TO_CONFIRM';arrivals:'SAME'|'TO_CONFIRM'}):Promise<CarriedOver>{const r=await fetch(`${API}/settings/academic-years/${yearId}/copy-configuration`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({source_year_id:sourceId,...answers})});if(!r.ok)throw new Error(await errorDetail(r,'Reprise des réglages impossible'));return r.json();}
export async function createAcademicYear(token:string,input:{code:string;label:string;start_date:string;end_date:string;enrollment_start?:string|null;enrollment_end?:string|null}):Promise<AcademicYear>{const r=await fetch(`${API}/settings/academic-years`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Création année impossible'));return r.json();}
export async function activateAcademicYear(token:string,year:AcademicYear):Promise<AcademicYear>{const r=await fetch(`${API}/settings/academic-years/${year.id}/activate`,{method:'POST',headers:mutationHeaders(token,{'If-Match':String(year.version)})});if(!r.ok)throw new Error(await errorDetail(r,'Activation impossible'));return r.json();}
export async function transitionAcademicYear(token:string,year:AcademicYear,action:'close'|'archive'|'reopen'):Promise<AcademicYear>{const r=await fetch(`${API}/settings/academic-years/${year.id}/${action}`,{method:'POST',headers:mutationHeaders(token,{'If-Match':String(year.version)})});if(!r.ok)throw new Error(await errorDetail(r,`Transition ${action} impossible`));return r.json();}

export async function listSections(token:string):Promise<SchoolSection[]>{const r=await fetch(`${API}/settings/sections`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Sections indisponibles'));return r.json();}
export async function putSection(token:string,input:{code:string;label:string;enabled:boolean;expected_version?:number|null}):Promise<SchoolSection>{const r=await fetch(`${API}/settings/sections/${input.code}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Section impossible à enregistrer'));return r.json();}

// Operational class list (enrollment, filters): every school member, unlike class structure administration.
export async function listClassSelector(token:string,yearId?:string,capability?:string):Promise<SchoolClass[]>{const qs=qp({year_id:yearId,capability});const r=await fetch(`${API}/settings/classes/selector${qs}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Classes indisponibles'));return r.json();}
export async function listClasses(token:string,yearId?:string):Promise<SchoolClass[]>{const qs=yearId?`?year_id=${encodeURIComponent(yearId)}`:'';const r=await fetch(`${API}/settings/classes${qs}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Classes indisponibles'));return r.json();}
export async function createClass(token:string,input:{academic_year_id:string;section_id:string;reference_code?:string|null;code:string;label:string;option_id?:string|null}):Promise<SchoolClass>{const r=await fetch(`${API}/settings/classes`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Classe impossible à créer'));return r.json();}
export async function updateClass(token:string,c:SchoolClass,input:{code:string;label:string}):Promise<SchoolClass>{const r=await fetch(`${API}/settings/classes/${c.id}`,{method:'PUT',headers:mutationHeaders(token,{'If-Match':String(c.version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Classe impossible à modifier'));return r.json()}
export async function setClassOption(token:string,c:SchoolClass,optionId:string|null):Promise<SchoolClass>{const r=await fetch(`${API}/settings/classes/${c.id}/option`,{method:'PUT',headers:mutationHeaders(token,{'If-Match':String(c.version)}),body:JSON.stringify({option_id:optionId})});if(!r.ok)throw new Error(await errorDetail(r,'Option impossible à rattacher'));return r.json()}
export async function setClassStatus(token:string,c:SchoolClass,status:'ACTIVE'|'INACTIVE'|'ARCHIVED'):Promise<SchoolClass>{const r=await fetch(`${API}/settings/classes/${c.id}/status`,{method:'POST',headers:mutationHeaders(token,{'If-Match':String(c.version)}),body:JSON.stringify({status})});if(!r.ok)throw new Error(await errorDetail(r,'Statut de classe impossible à changer'));return r.json()}
export type SchoolOption={id:string;section_id:string;section_code:string;code:string;label:string;tariff_group_code?:string|null;enabled:boolean;version:number};
// Operational filters (every school member); the administration list above requires settings.structure.read.
export async function listOptionSelector(token:string,capability?:string):Promise<SchoolOption[]>{const r=await fetch(`${API}/settings/options/selector${qp({capability})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Options indisponibles'));return r.json()}
export async function listOptions(token:string):Promise<SchoolOption[]>{const r=await fetch(`${API}/settings/options`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Options indisponibles'));return r.json()}
export async function putOption(token:string,input:{section_id:string;code:string;label:string;enabled:boolean;expected_version?:number|null;tariff_group_code?:string|null}):Promise<SchoolOption>{const r=await fetch(`${API}/settings/options/${encodeURIComponent(input.code)}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Option impossible à enregistrer'));return r.json()}

export async function listFeeTypes(token:string):Promise<FeeType[]>{const r=await fetch(`${API}/settings/fee-types`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Types de frais indisponibles'));return r.json();}
export async function updateFeeType(token:string,f:FeeType,input:{label:string;periodicity:FeeType['periodicity'];default_currency:'CDF'|'USD';regulatory:boolean;enabled:boolean}):Promise<FeeType>{const r=await fetch(`${API}/settings/fee-types/${f.id}`,{method:'PUT',headers:mutationHeaders(token,{'If-Match':String(f.version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Type de frais impossible à modifier'));return r.json()}
export async function createFeeType(token:string,input:{code:string;label:string;periodicity:FeeType['periodicity'];default_currency:'CDF'|'USD';regulatory?:boolean}):Promise<FeeType>{const r=await fetch(`${API}/settings/fee-types`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Type de frais impossible à créer'));return r.json();}

export async function listTariffs(token:string):Promise<Tariff[]>{const r=await fetch(`${API}/settings/tariffs`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Tarifs indisponibles'));return r.json();}
export async function putTariffRule(token:string,input:{academic_year_id:string;fee_type_id:string;scope_type:TariffScope;scope_ref:string|null;amount:string|null;currency:'CDF'|'USD';status:TariffStatus;effective_from:string|null;source_reference:string|null}):Promise<Tariff>{const r=await fetch(`${API}/settings/tariff-rules`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Règle tarifaire impossible à enregistrer'));return r.json()}
export type FeeSchedule={id:string;class_id:string;class_label:string;fee_type_id:string;fee_label:string;period_code:string;period_label:string|null;period_order:number|null;due_date:string|null;amount:string;currency:'CDF'|'USD';charge_count:number};
export type ApplyTariffsResult={materialized:number;monthly:number;tranches:number;single:number;pending_skipped:number;charges_created:number;charges_updated:number};
export async function applyTariffs(token:string,academic_year_id:string):Promise<ApplyTariffsResult>{const r=await fetch(`${API}/settings/tariffs/apply`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({academic_year_id})});if(!r.ok)throw new Error(await errorDetail(r,'Application des barèmes impossible'));return r.json()}
export async function listFeeSchedules(token:string,yearId:string):Promise<FeeSchedule[]>{const r=await fetch(`${API}/settings/fee-schedules?year_id=${encodeURIComponent(yearId)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Échéances indisponibles'));return r.json()}
export type ExigibilityBand={first_day:number;last_day:number|null;percent:string};
export type ExigibilityRule={id:string;fee_type_id:string;fee_code:string;fee_label:string;prior_mode:'NOT_APPLICABLE'|'FULL'|'CUSTOM';prior_percent:string|null;bands:ExigibilityBand[]};
export type AnnualExigibilityPolicy={id:string;academic_year_id:string;version:number;status:'DRAFT'|'ACTIVE'|'SUPERSEDED';effective_from:string;rule_count?:number;approved_at:string|null;rules?:ExigibilityRule[]};
export async function listAnnualExigibility(token:string,yearId:string):Promise<AnnualExigibilityPolicy[]>{const r=await fetch(`${API}/settings/annual-exigibility?year_id=${encodeURIComponent(yearId)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Politiques financières indisponibles'));return r.json()}
export async function getAnnualExigibility(token:string,id:string):Promise<AnnualExigibilityPolicy>{const r=await fetch(`${API}/settings/annual-exigibility/${id}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Politique financière indisponible'));return r.json()}
export async function createAnnualExigibility(token:string,input:{academic_year_id:string;effective_from:string;source_policy_id?:string|null}):Promise<AnnualExigibilityPolicy>{const r=await fetch(`${API}/settings/annual-exigibility`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Création de la politique impossible'));return r.json()}
export async function putAnnualExigibilityRule(token:string,policyId:string,input:{fee_type_id:string;prior_mode:ExigibilityRule['prior_mode'];prior_percent:string|null;bands:ExigibilityBand[]}):Promise<AnnualExigibilityPolicy>{const r=await fetch(`${API}/settings/annual-exigibility/${policyId}/rules`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Règle d’exigibilité impossible à enregistrer'));return r.json()}
export async function activateAnnualExigibility(token:string,policyId:string,yearId:string):Promise<unknown>{const r=await fetch(`${API}/settings/annual-exigibility/${policyId}/activate?year_id=${encodeURIComponent(yearId)}`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new Error(await errorDetail(r,'Activation impossible'));return r.json()}
export type BenefitPolicy={id:string;academic_year_id:string;benefit_type:string;enabled:boolean;min_children:number;max_beneficiaries:number;discount_percent:string;free_beneficiaries:number;applies_to_fee_code:string|null;applies_to_fee_codes?:string[];per_group?:boolean;selection_mode:string;notes:string|null;version:number};
export async function getBenefitPolicies(token:string,yearId:string):Promise<BenefitPolicy[]>{const r=await fetch(`${API}/settings/benefit-policies?year_id=${encodeURIComponent(yearId)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Avantages indisponibles'));return r.json()}
export async function putBenefitPolicy(token:string,type:string,input:{academic_year_id:string;enabled:boolean;min_children:number;max_beneficiaries:number;discount_percent:string;free_beneficiaries:number;applies_to_fee_code:string|null;applies_to_fee_codes?:string[];per_group?:boolean;expected_version:number|null}):Promise<BenefitPolicy>{const r=await fetch(`${API}/settings/benefit-policies/${type}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Politique d’avantage impossible à enregistrer'));return r.json()}
export type AdmissionCondition={id:string;academic_year_id:string;fee_type_id:string|null;fee_code?:string|null;fee_label?:string|null;label:string;scope_type:string;scope_ref:string;scope_refs?:string[]|null;required:boolean;payment_timing:string;bundle_code:string|null;can_pay_later:boolean;active:boolean;sort_order:number;version:number};
export async function getAdmissionConditions(token:string,yearId:string):Promise<{items:AdmissionCondition[];review:{reviewed_at:string|null}}>{const r=await fetch(`${API}/settings/admission-conditions?year_id=${encodeURIComponent(yearId)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Conditions d’inscription indisponibles'));return r.json()}
export async function putAdmissionCondition(token:string,input:Record<string,unknown>):Promise<AdmissionCondition>{const r=await fetch(`${API}/settings/admission-conditions`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Condition impossible à enregistrer'));return r.json()}
export async function setAdmissionConditionActive(token:string,id:string,active:boolean):Promise<AdmissionCondition>{const r=await fetch(`${API}/settings/admission-conditions/${id}/active`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({active})});if(!r.ok)throw new Error(await errorDetail(r,'Condition impossible à modifier'));return r.json()}
export async function reviewAdmissionConditions(token:string):Promise<unknown>{const r=await fetch(`${API}/settings/admission-conditions/review`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new Error(await errorDetail(r,'Validation impossible'));return r.json()}
export async function getBillingPolicy(token:string):Promise<BillingPolicy>{const r=await fetch(`${API}/settings/billing-policy`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Mois de facturation indisponibles'));return r.json()}
export async function putBillingPolicy(token:string,input:{billing_months:string[];month_due_at_enrollment:string|null;departure_month_not_due_until_day?:number|null;expected_version:number|null}):Promise<BillingPolicy>{const r=await fetch(`${API}/settings/billing-policy`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Mois de facturation impossibles à enregistrer'));return r.json()}
export async function createTariff(token:string,input:{academic_year_id:string;fee_type_id:string;currency:'CDF'|'USD';amount:string;class_id?:string|null;section_id?:string|null;billing_months?:string[]}):Promise<Tariff>{const r=await fetch(`${API}/settings/tariffs`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Tarif impossible à créer'));return r.json();}

export async function getPolicy(token:string,kind:string){const r=await fetch(`${API}/settings/policies/${kind}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Politique indisponible'));return r.status===204?null:r.json();}
export async function putPolicy(token:string,kind:string,input:{payload:Record<string,unknown>;status?:'DRAFT'|'ACTIVE'|'ARCHIVED';expected_version?:number|null}){const r=await fetch(`${API}/settings/policies/${kind}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Politique impossible à enregistrer'));return r.json();}

export type SettingsContribution={id:string;code:string;label:string;unit:string;enabled:boolean;required_quantity?:string|number;version:number};
export type SettingsProduct={id:string;code:string;label:string;currency:'CDF'|'USD';unit_price:string;stock_tracking:boolean;enabled:boolean;version:number;quantity?:string;low_threshold?:string;last_movement_at?:string|null};
export async function listSettingsContributions(token:string):Promise<SettingsContribution[]>{const r=await fetch(`${API}/settings/contributions`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Contributions indisponibles'));return r.json();}
export async function createSettingsContribution(token:string,input:{code:string;label:string;unit:string;required_quantity?:number}):Promise<SettingsContribution>{const r=await fetch(`${API}/settings/contributions`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Contribution impossible à créer'));return r.json();}
export async function updateSettingsContribution(token:string,c:SettingsContribution,input:{label:string;unit:string;enabled:boolean;required_quantity?:string|null}):Promise<SettingsContribution>{const r=await fetch(`${API}/settings/contributions/${c.id}`,{method:'PUT',headers:mutationHeaders(token,{'If-Match':String(c.version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Contribution impossible à modifier'));return r.json()}
export async function listSettingsProducts(token:string):Promise<SettingsProduct[]>{const r=await fetch(`${API}/settings/products`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Articles indisponibles'));return r.json();}
export async function createSettingsProduct(token:string,input:{code:string;label:string;currency:'CDF'|'USD';unit_price:string;stock_tracking:boolean;opening_quantity?:string;low_threshold?:string}):Promise<SettingsProduct>{const r=await fetch(`${API}/settings/products`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Article impossible à créer'));return r.json();}

// Point 4B — Personnel
export type StaffCategory='ENSEIGNANT'|'ADMINISTRATIF'|'OUVRIER'|'AUTRE';
export type StaffStatus='ACTIVE'|'SUSPENDED'|'INACTIVE'|'LEFT';
export type StaffAssignment={id:string;function_id:string;function_code?:string;function_label?:string;function_category?:string;scope_type:'SCHOOL'|'SECTION'|'CLASS';scope_value?:string|null;section_label?:string|null;class_label?:string|null;is_primary:boolean;is_titular:boolean;titular_class_id?:string|null;titular_class_label?:string|null;start_date:string;end_date?:string|null;end_reason?:string|null;version:number};
export type StaffMember={id:string;school_id:string;employee_no:string;last_name:string;first_name?:string|null;middle_name?:string|null;gender?:'M'|'F'|'X'|null;birth_date?:string|null;phone?:string|null;email?:string|null;address?:string|null;category:StaffCategory;qualification?:string|null;specialty?:string|null;hire_date?:string|null;status:StaffStatus;exit_date?:string|null;exit_reason?:string|null;photo_url?:string|null;notes?:string|null;version:number;active_assignment_count?:number;has_linked_access?:boolean;staff_children_count?:number;assignments?:StaffAssignment[];history?:StaffHistoryEvent[];access_links?:StaffAccessLink[];staff_children?:StaffChildLink[]};
export type StaffFunction={id:string;code:string;label:string;category:string;enabled:boolean;sort_order:number;version:number};
export type StaffSummary={total:number;active:number;suspended:number;left:number;teachers:number;administrative:number;workers:number;other:number;active_assignments:number;linked_accounts:number;staff_children:number};
export type StaffDirectoryResponse={items:StaffMember[];total:number;limit:number;offset:number};
export type StaffHistoryEvent={id:string;staff_id:string;from_status?:string|null;to_status:string;effective_date:string;reason?:string|null;created_at:string;employee_no?:string;last_name?:string;first_name?:string|null;middle_name?:string|null};
export type StaffAccessLink={id:string;membership_id:string;active:boolean;membership_active?:boolean;email?:string|null;full_name?:string|null;linked_at:string;unlinked_at?:string|null;reason?:string|null};
export type StaffChildLink={id:string;student_id:string;relationship:string;active:boolean;responsibility_mode?:'FAMILY'|'PAYROLL'|'SCHOOL'|'THIRD_PARTY'|null;effective_from?:string|null;effective_until?:string|null;preference_version?:number|null};
export type StaffInput={employee_no:string|null;last_name:string;first_name?:string|null;middle_name?:string|null;gender?:'M'|'F'|'X'|null;birth_date?:string|null;phone?:string|null;email?:string|null;address?:string|null;category:StaffCategory;qualification?:string|null;specialty?:string|null;hire_date?:string|null;photo_url?:string|null;notes?:string|null;initial_assignment?:{function_id:string;scope_type:'SCHOOL'|'SECTION'|'CLASS';scope_value?:string|null;section_id?:string;class_id?:string;is_primary?:boolean}};

export async function getPersonnelSummary(token:string):Promise<StaffSummary>{const r=await fetch(`${API}/personnel/summary`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Synthèse Personnel indisponible'));return r.json();}
export async function listPersonnel(token:string,params:{q?:string;status?:string;category?:string;limit?:number;offset?:number}={}):Promise<StaffDirectoryResponse>{const qs=new URLSearchParams();if(params.q)qs.set('q',params.q);if(params.status)qs.set('status',params.status);if(params.category)qs.set('category',params.category);qs.set('limit',String(params.limit??100));qs.set('offset',String(params.offset??0));const r=await fetch(`${API}/personnel?${qs}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Annuaire Personnel indisponible'));return r.json();}
export async function getStaffProfile(token:string,id:string):Promise<StaffMember>{const r=await fetch(`${API}/personnel/${id}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Fiche agent indisponible'));return r.json();}
export async function createStaff(token:string,input:StaffInput):Promise<StaffMember>{const r=await fetch(`${API}/personnel`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Création agent impossible'));return r.json();}
export async function updateStaff(token:string,id:string,input:StaffInput,version:number):Promise<StaffMember>{const r=await fetch(`${API}/personnel/${id}`,{method:'PUT',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Modification agent impossible'));return r.json();}
export async function changeStaffStatus(token:string,id:string,version:number,input:{status:Exclude<StaffStatus,'LEFT'>;effective_date:string;reason:string}):Promise<StaffMember>{const r=await fetch(`${API}/personnel/${id}/status`,{method:'PATCH',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Changement de statut impossible'));return r.json();}
export async function exitStaff(token:string,id:string,version:number,input:{effective_date:string;reason:string}):Promise<StaffMember>{const r=await fetch(`${API}/personnel/${id}/exit`,{method:'POST',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Sortie agent impossible'));return r.json();}
export async function reactivateStaff(token:string,id:string,version:number,input:{effective_date:string;reason:string}):Promise<StaffMember>{const r=await fetch(`${API}/personnel/${id}/reactivate`,{method:'POST',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Réactivation impossible'));return r.json();}
export async function listStaffFunctions(token:string):Promise<StaffFunction[]>{const r=await fetch(`${API}/personnel/catalog/functions`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Fonctions Personnel indisponibles'));return r.json();}
export async function createStaffFunction(token:string,input:{code:string;label:string;category:string;sort_order?:number}):Promise<StaffFunction>{const r=await fetch(`${API}/personnel/catalog/functions`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Fonction impossible à créer'));return r.json();}
export async function addStaffAssignment(token:string,input:{staff_id:string;function_id:string;scope_type:'SCHOOL'|'SECTION'|'CLASS';scope_value?:string|null;section_id?:string|null;class_id?:string|null;is_primary?:boolean;is_titular?:boolean;titular_class_id?:string|null;start_date:string}):Promise<StaffAssignment>{const r=await fetch(`${API}/personnel/assignments`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Affectation impossible à créer'));return r.json();}
export async function endStaffAssignment(token:string,id:string,version:number,input:{effective_date:string;reason:string}):Promise<StaffAssignment>{const r=await fetch(`${API}/personnel/assignments/${id}/end`,{method:'POST',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,"Fin d'affectation impossible"));return r.json();}
export async function listPersonnelHistory(token:string,limit=100,offset=0):Promise<StaffHistoryEvent[]>{const r=await fetch(`${API}/personnel/history/events?limit=${limit}&offset=${offset}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Historique Personnel indisponible'));const b=await r.json();return b.items??b;}

async function fetchProtectedBlob(token:string,url:string,fallback:string):Promise<Blob>{const r=await fetch(url,{headers:{'Authorization':`Bearer ${token}`}});if(!r.ok)throw new Error(await errorDetail(r,fallback));return namedBlob(r);}
export async function personnelRegisterPdf(token:string,filters:{q?:string;status?:string;category?:string}={}):Promise<Blob>{const qs=new URLSearchParams();if(filters.q)qs.set('q',filters.q);if(filters.status)qs.set('status',filters.status);if(filters.category)qs.set('category',filters.category);
  // without network: drawn by the device from the list the screen keeps (same filters, limit 200) — robot hors connexion, 31/12/2026
  const list=new URLSearchParams(qs);list.set('limit','200');list.set('offset','0');
  return recoveryExportOrCopy(token,`/personnel/exports/register.pdf?${qs}`,`/personnel?${list}`,'PDF Personnel impossible',
    async data=>(await import('./offline/personnel_exports')).registerDocument('pdf',data,await deviceSchoolName()));}
export async function personnelRegisterXlsx(token:string,filters:{q?:string;status?:string;category?:string}={}):Promise<Blob>{const qs=new URLSearchParams();if(filters.q)qs.set('q',filters.q);if(filters.status)qs.set('status',filters.status);if(filters.category)qs.set('category',filters.category);
  // without network: drawn by the device from the list the screen keeps (same filters, limit 200) — robot hors connexion, 31/12/2026
  const list=new URLSearchParams(qs);list.set('limit','200');list.set('offset','0');
  return recoveryExportOrCopy(token,`/personnel/exports/register.xlsx?${qs}`,`/personnel?${list}`,'Excel Personnel impossible',
    async data=>(await import('./offline/personnel_exports')).registerDocument('xlsx',data,await deviceSchoolName()));}
export async function staffProfilePdf(token:string,id:string):Promise<Blob>{return fetchProtectedBlob(token,`${API}/personnel/${id}/profile.pdf`,'Fiche PDF impossible');}
export type PersonnelScopeOptions={schoolwide?:boolean;sections:{id:string;code:string;label:string}[];classes:{id:string;code:string;label:string;section_id:string;section_code:string;section_label:string}[]};
export async function getPersonnelScopeOptions(token:string):Promise<PersonnelScopeOptions>{const r=await fetch(`${API}/personnel/scope-options`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Périmètres Personnel indisponibles'));return r.json();}

// Point 4C — Élèves / Familles / Inscriptions
// Point 4C — Élèves / Familles / Inscriptions
export type StudentStatus='ACTIVE'|'ABANDON'|'TRANSFERRED'|'SUSPENDED'|'INACTIVE';
export type FamilyGuardian={id:string;guardian_id?:string;full_name:string;phone?:string|null;email?:string|null;occupation?:string|null;role:'PERE'|'MERE'|'TUTEUR'|'AUTRE';is_primary:boolean};
export type StudentEnrollment={id:string;academic_year_id:string;academic_year_code?:string;academic_year_label?:string;class_id:string;class_label?:string;section_label?:string;status:string;enrollment_kind:string;enrolled_on:string};
export type StudentHistory={id:string;event_type:string;effective_date:string;reason:string;destination?:string|null;created_at:string};
export type SchoolingStudent={id:string;school_id:string;family_id:string;family_code?:string;family_name?:string;family_phone?:string|null;contact_status?:'COMPLETE'|'TO_COMPLETE';matricule:string;last_name:string;middle_name:string;first_name:string;gender?:'M'|'F'|'X'|null;birth_date?:string|null;birth_place?:string|null;nationality?:string|null;address?:string|null;previous_school?:string|null;status:StudentStatus;/** Counted apart from the dropouts. */deceased?:boolean;profile_completeness:number;version:number;class_id?:string|null;class_label?:string|null;class_code?:string|null;class_option_id?:string|null;class_reference_code?:string|null;section_id?:string|null;academic_year_id?:string|null;academic_year_label?:string|null;enrollment_status?:string|null;section_code?:string|null;section_label?:string|null;enrollment_kind?:string|null;staff_child?:boolean;large_family_beneficiary?:boolean;guardians?:FamilyGuardian[];enrollments?:StudentEnrollment[];history?:StudentHistory[]};
export type SchoolingSummary={total_students:number;active_students:number;profiles_to_complete?:number;new_enrollments:number;reenrollments:number;families:number;families_to_complete:number;guardians:number;large_family_candidates:number;staff_children:number;abandoned:number;deceased?:number;transferred:number};
export type HouseholdCandidate={id:string;code:string;display_name:string;phone?:string|null;address?:string|null;contact_status:string;score:number;sources:string[];child_count:number;guardians?:FamilyGuardian[];confidence:'CERTAIN'|'POSSIBLE'};
export type GuardianInput={full_name:string;role:'PERE'|'MERE'|'TUTEUR'|'AUTRE';phone?:string|null;email?:string|null;address?:string|null;occupation?:string|null;is_primary?:boolean};
export type EnrollmentBenefitView={min_children:number;beneficiary_limit:number;per_group?:boolean;discount_percent:string;fee_code:string;fee_codes?:string[];fee_labels?:string[];all_fees?:boolean;family_enrolled_children?:number;family_beneficiaries?:number};
export type EnrollmentBenefits={large_family:EnrollmentBenefitView|null;large_family_notice?:string|null;staff_child:EnrollmentBenefitView|null;staff:{id:string;full_name:string;employee_no:string;beneficiaries?:number}[]};
export async function enrollmentBenefits(token:string,familyId?:string|null):Promise<EnrollmentBenefits>{const r=await fetch(`${API}/schooling/enrollment-benefits${familyId?`?family_id=${encodeURIComponent(familyId)}`:''}`,{headers:auth(token)});if(!r.ok)return {large_family:null,large_family_notice:`Les avantages de l’école n’ont pas pu être chargés (${await errorDetail(r,'erreur du serveur')}). Fermez puis rouvrez le formulaire.`,staff_child:null,staff:[]};return r.json()}
export type EnrollmentChildInput={student_id?:string|null;last_name?:string|null;middle_name?:string|null;first_name?:string|null;class_id:string;gender?:'M'|'F'|'X'|null;birth_date?:string|null;birth_place?:string|null;nationality?:string|null;address?:string|null;previous_school?:string|null;origin?:'NEW'|'REENROLLMENT'|'TRANSFER_IN';origin_school?:string|null;staff_member_id?:string|null;staff_beneficiary?:boolean;large_family_beneficiary?:boolean;notes?:string|null;condition_waiver?:string|null};
export type EnrollmentBatchInput={family_id?:string|null;household_query?:string|null;household_confidence?:'CERTAIN'|'POSSIBLE'|'NONE';primary_guardian?:GuardianInput|null;additional_guardians?:GuardianInput[];children:EnrollmentChildInput[];admission_notes?:string|null;payment?:AdmissionPayment|null};
export type SchoolFamily={id:string;school_id:string;code:string;display_name:string;display_name_origin:string;phone?:string|null;email?:string|null;address?:string|null;contact_status:'COMPLETE'|'TO_COMPLETE';child_count:number;guardians?:FamilyGuardian[];version:number};
export async function getSchoolingSummary(token:string):Promise<SchoolingSummary>{const r=await fetch(`${API}/schooling/summary`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Synthèse élèves indisponible'));return r.json();}
/** The pupils counted by one card of « Élèves & inscriptions »: the card opens exactly this list (2026-12-19). */
export type StudentKind='NEW'|'REENROLLMENT'|'STAFF_CHILD'|'MOVED'|'TO_COMPLETE';
export type StudentFilters={kind?:StudentKind|'';q?:string;status?:string;class_id?:string;section_id?:string;option_id?:string;gender?:'M'|'F'|'';academic_year_id?:string;all_years?:boolean};
function studentQuery(f:StudentFilters){const qs=new URLSearchParams();for(const k of ['q','status','class_id','section_id','option_id','gender','academic_year_id','kind'] as const){const v=f[k];if(v)qs.set(k,String(v))}if(f.all_years)qs.set('all_years','true');return qs}
export async function listStudents(token:string,params:StudentFilters&{limit?:number;offset?:number}={}):Promise<{items:SchoolingStudent[];limit:number;offset:number;has_more?:boolean}>{const qs=studentQuery(params);qs.set('limit',String(params.limit??200));qs.set('offset',String(params.offset??0));const r=await fetch(`${API}/schooling/students?${qs}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Annuaire élèves indisponible'));return r.json();}
export async function getStudent(token:string,id:string):Promise<SchoolingStudent>{const r=await fetch(`${API}/schooling/students/${id}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Fiche élève indisponible'));return r.json();}
export async function resolveHouseholds(token:string,query:string):Promise<HouseholdCandidate[]>{const qs=new URLSearchParams({q:query});const r=await fetch(`${API}/schooling/families/resolve/candidates?${qs}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Recherche foyer impossible'));return r.json();}
// Atomic enrollment (owner report 2026-11-06): the conditions fixed by the school are paid in the same operation.
export type AdmissionPayment={mode:'CASH'|'MOBILE_MONEY'|'BANQUE'|'AUTRE';reference?:string|null};
export type AdmissionItem={charge_id:string;label:string;currency:string;amount:string};
export type AdmissionChild={index:number;enrollment_id:string;student_id:string|null;name:string;class_label:string;items:AdmissionItem[];totals:Record<string,string>;exemption:{kind:'WAIVER'|'BENEFIT'|'STAFF_CHILD';label:string;reason?:string|null}|null;to_pay:boolean;configured:boolean;complete:boolean;missing?:string[];blocked?:boolean};
export type AdmissionConditions={children:AdmissionChild[];totals:Record<string,string>;requires_payment:boolean;blocked?:boolean;blocked_message?:string|null};
export type AdmissionPreview={conditions:AdmissionConditions;can_collect:boolean;can_waive:boolean;dossier?:EnrollmentDossier;offline?:{generated_at:string}};
export type DossierWaiver={index:number;reason:string;status:'REQUESTED'|'APPROVED';by?:string;requested_by?:string;at?:string};
export type EnrollmentDossier={id:string;status:'PENDING'|'COMPLETED'|'CANCELLED';label:string;children_count:number;totals:Record<string,string>;waivers:DossierWaiver[];created_at:string;completed_at:string|null;family_id:string|null;cancel_reason:string|null;version:number;payload:EnrollmentBatchInput};
// Offline enrollment (owner, 2026-11-08): per class, what a new pupil pays at enrollment — downloaded while online (same dry
// run as the preview on the server), read back from the device's copy when the network is down.
export type OfflineAdmissionClass={class_id:string;class_label:string;available:boolean;reason?:string;items:{label:string;currency:string;amount:string}[];totals:Record<string,string>;missing:string[];configured:boolean};
export type OfflineAdmissionPack={generated_at:string;classes:OfflineAdmissionClass[];policy:{conditions_exempt_staff_children:boolean;conditions_exempt_benefit_beneficiaries:boolean};can_collect:boolean};
export async function offlineAdmissionPack(token:string):Promise<OfflineAdmissionPack>{const r=await fetch(`${API}/schooling/enrollments/offline-admission`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Montants d’inscription indisponibles hors connexion'));return r.json()}
export async function previewFamilyEnrollment(token:string,input:EnrollmentBatchInput):Promise<AdmissionPreview>{const r=await fetch(`${API}/schooling/enrollments/family/preview`,{method:'POST',headers:{...auth(token),'Content-Type':'application/json'},body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Vérification de l’inscription impossible'));return r.json()}
export async function createEnrollmentDossier(token:string,input:EnrollmentBatchInput):Promise<EnrollmentDossier>{const r=await fetch(`${API}/schooling/enrollment-dossiers`,{method:'POST',headers:mutationHeaders(token,{'Content-Type':'application/json'}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Dossier impossible à enregistrer'));return r.json()}
export async function listEnrollmentDossiers(token:string):Promise<EnrollmentDossier[]>{const r=await fetch(`${API}/schooling/enrollment-dossiers`,{headers:auth(token)});if(!r.ok)return [];return (await r.json()).items??[]}
export async function previewEnrollmentDossier(token:string,id:string):Promise<AdmissionPreview>{const r=await fetch(`${API}/schooling/enrollment-dossiers/${encodeURIComponent(id)}/preview`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Dossier indisponible'));return r.json()}
export async function setDossierWaiver(token:string,d:EnrollmentDossier,index:number,reason:string|null):Promise<EnrollmentDossier>{const r=await fetch(`${API}/schooling/enrollment-dossiers/${encodeURIComponent(d.id)}/waivers`,{method:'POST',headers:mutationHeaders(token,{'Content-Type':'application/json'}),body:JSON.stringify({index,reason,expected_version:d.version})});if(!r.ok)throw new Error(await errorDetail(r,'Dérogation impossible'));return r.json()}
export async function completeEnrollmentDossier(token:string,d:EnrollmentDossier,payment:AdmissionPayment|null):Promise<any>{const r=await fetch(`${API}/schooling/enrollment-dossiers/${encodeURIComponent(d.id)}/complete`,{method:'POST',headers:mutationHeaders(token,{'Content-Type':'application/json'}),body:JSON.stringify({payment,expected_version:d.version})});if(!r.ok)throw new Error(await errorDetail(r,'Inscription impossible'));return r.json()}
export async function cancelEnrollmentDossier(token:string,d:EnrollmentDossier,reason:string):Promise<EnrollmentDossier>{const r=await fetch(`${API}/schooling/enrollment-dossiers/${encodeURIComponent(d.id)}/cancel`,{method:'POST',headers:mutationHeaders(token,{'Content-Type':'application/json'}),body:JSON.stringify({reason,expected_version:d.version})});if(!r.ok)throw new Error(await errorDetail(r,'Annulation impossible'));return r.json()}
export async function enrollFamily(token:string,input:EnrollmentBatchInput){const r=await fetch(`${API}/schooling/enrollments/family`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Inscription impossible'));return r.json();}
export async function updateStudent(token:string,id:string,version:number,input:Partial<Pick<SchoolingStudent,'last_name'|'middle_name'|'first_name'|'gender'|'birth_date'|'birth_place'|'nationality'|'address'|'previous_school'>>){const r=await fetch(`${API}/schooling/students/${id}`,{method:'PATCH',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Modification élève impossible'));return r.json();}
/** 11/12/2026: a pupil moves to another class of the year (his marks follow him — pedagogy class_change). Offline: kept in the outbox. */
export async function changeStudentClass(token:string,id:string,body:{class_id:string;effective_date:string;reason:string}){
  return json<any>(await fetch(`${API}/schooling/students/${encodeURIComponent(id)}/class-change`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Changement de classe non enregistré')}
/* 12/12/2026 — « Qui voit quoi dans mon école »: the school's policy, and the « in order » view it opens. */
export type VisibilityPolicy={audiences:{code:string;label:string;level:number;chosen:boolean;max:number}[];levels:{level:number;label:string}[];
  templates:{code:string;levels:Record<string,number>}[];can_manage:boolean};
export async function getVisibilityPolicy(token:string){return json<VisibilityPolicy>(await fetch(`${API}/settings/visibility-policy`,{headers:auth(token)}),'Réglage indisponible')}
export async function putVisibilityPolicy(token:string,body:{template?:string;levels?:Record<string,number>}){
  return json<VisibilityPolicy>(await fetch(`${API}/settings/visibility-policy`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Réglage non enregistré')}
export type StandingRow={student_id:string;student_name:string;in_order:boolean;late?:number;missing?:string[];remaining?:string;partial?:boolean};
export type Standing={class_label:string;level:number;fees:{key:string;label:string;periods:{key:string;label:string}[]}[];
  data:{level:number;fee_label:string;period_label:string;title:string;column:string;counts:{students:number;in_order:number;not_in_order:number};rows:StandingRow[];currency?:string;remaining?:string}|null};
/** 13/12/2026 — « Ma classe »: the titular's own classes, counted like « Effectifs » (no money). */
export type MyClass={class_id:string;label:string;section_label:string;active:number;active_f:number;active_m:number;abandoned:number;deceased?:number;transferred:number;arrived_this_month:number};
/** 13/12/2026 — home by role: the teacher's cells still empty (period now open), the discipline director's week. */
export type GradesTodo={teaches:boolean;items:{class_id:string;class_label:string;course_code:string;course_label:string;period:string;missing:number}[]};
export async function getMyGradesTodo(token:string){return json<GradesTodo>(await fetch(`${API}/pedagogy/grades/mine/todo`,{headers:auth(token)}),'Cotes indisponibles')}
export type ConductWeek={manages:boolean;facts?:number;grave?:number;pupils?:number;classes?:{class_id:string;label:string;facts:number;grave:number}[]};
export async function getConductWeek(token:string){return json<ConductWeek>(await fetch(`${API}/pedagogy/conduct/week`,{headers:auth(token)}),'Conduite indisponible')}
export async function getMyClasses(token:string){return json<{items:MyClass[]}>(await fetch(`${API}/classes/mine`,{headers:auth(token)}),'Classe indisponible')}
export async function getStandingClasses(token:string){return json<{items:{class_id:string;label:string;section_label:string;level:number}[]}>(await fetch(`${API}/finance/standing/classes`,{headers:auth(token)}),'Classes indisponibles')}
export async function getStanding(token:string,classId:string,column?:string){const q=new URLSearchParams({class_id:classId});if(column)q.set('column',column);
  return json<Standing>(await fetch(`${API}/finance/standing?${q}`,{headers:auth(token)}),'Situation indisponible')}
export async function studentLifecycle(token:string,id:string,version:number,eventType:'ABANDON'|'DEATH'|'TRANSFER'|'REINTEGRATE'|'SUSPEND',input:{effective_date:string;reason:string;destination?:string|null}){const path=eventType==='ABANDON'?'abandon':eventType==='DEATH'?'death':eventType==='TRANSFER'?'transfer':eventType==='SUSPEND'?'suspend':'reintegrate';const r=await fetch(`${API}/schooling/students/${id}/${path}`,{method:'POST',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Opération scolaire impossible'));return r.json();}
/** ALL: every family ever known; YEAR: with a child enrolled this year; TO_COMPLETE: of this year, contact to complete. */
export type FamilyScope='ALL'|'YEAR'|'TO_COMPLETE';
export async function listFamilies(token:string,q='',params:{limit?:number;offset?:number;scope?:FamilyScope}={}):Promise<{items:SchoolFamily[];limit?:number;offset?:number;has_more?:boolean}>{const qs=new URLSearchParams();if(q)qs.set('q',q);if(params.scope&&params.scope!=='ALL')qs.set('enrolled_only','true');if(params.scope==='TO_COMPLETE')qs.set('contact_status','TO_COMPLETE');qs.set('limit',String(params.limit??50));qs.set('offset',String(params.offset??0));const r=await fetch(`${API}/schooling/families?${qs}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Répertoire familles indisponible'));return r.json();}
export async function updateFamily(token:string,id:string,version:number,input:{phone?:string;email?:string;address?:string}){const r=await fetch(`${API}/schooling/families/${id}`,{method:'PATCH',headers:mutationHeaders(token,{'If-Match':String(version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Le contact n’a pas pu être enregistré'));return r.json();}
export async function addFamilyGuardian(token:string,familyId:string,input:GuardianInput){const r=await fetch(`${API}/schooling/families/${familyId}/guardians`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Responsable impossible à ajouter'));return r.json();}
async function studentDirectoryExport(token:string,format:'pdf'|'xlsx',filters:StudentFilters):Promise<Blob>{
  const params=studentQuery(filters);
  let response: Response | undefined;
  try {
    response=await fetch(`${API}/schooling/exports/students.${format}?${params}`,{headers:auth(token)});
  } catch (error) {
    if (error instanceof UserFacingError && !['OFFLINE_NOT_CACHED','SESSION_RESTORING'].includes(error.code)) throw error;
  }
  if (response?.ok) return namedBlob(response);
  if (response && response.status<500) throw new Error(await errorDetail(response,'Export élèves impossible'));
  params.set('limit','1000');
  params.set('offset','0');
  const copy=await fetch(`${API}/schooling/students/offline-export-rows?${params}`,{headers:auth(token)});
  if(!copy.ok)throw new Error(await errorDetail(copy,'Copie locale de l’annuaire indisponible'));
  const {items,school_name,school}=await copy.json();
  const {studentDirectoryDocument}=await import('./offline/student_exports');
  return studentDirectoryDocument(format,school||school_name||'EduSync',items);
}
export function studentDirectoryPdf(token:string,filters:StudentFilters={}):Promise<Blob>{
  return studentDirectoryExport(token,'pdf',filters);
}
export function studentDirectoryXlsx(token:string,filters:StudentFilters={}):Promise<Blob>{
  return studentDirectoryExport(token,'xlsx',filters);
}
// Enrollment register (enrollments.export): same year / section / class filters as the directory; the server applies the reader's scope.
export async function enrollmentRegister(token:string,kind:'pdf'|'xlsx',filters:StudentFilters={}):Promise<Blob>{
  const year=filters.academic_year_id||undefined, section=filters.section_id||undefined, cls=filters.class_id||undefined;
  let response: Response | undefined;
  try {
    response=await fetch(`${API}/schooling/exports/enrollments.${kind}${qp({academic_year_id:year,section_id:section,class_id:cls})}`,{headers:auth(token)});
  } catch(error) {
    if(error instanceof UserFacingError&&!['OFFLINE_NOT_CACHED','SESSION_RESTORING'].includes(error.code))throw error;
  }
  if(response?.ok)return namedBlob(response);
  if(response&&response.status<500)throw new Error(await errorDetail(response,'Registre des inscriptions indisponible'));
  const copy=await fetch(API+enrollmentRegisterCopyPath(year,section,cls),{headers:auth(token)});
  if(!copy.ok)throw new Error(await errorDetail(copy,'Copie du registre des inscriptions indisponible'));
  const {items,school_name,school}=await copy.json() as {items:{cells:string[]}[];school_name?:string;school?:PrintedSchool};
  const {enrollmentRegisterDocument}=await import('./offline/student_exports');
  return enrollmentRegisterDocument(kind,school||school_name||'EduSync',items.map(row=>row.cells));
}
async function familyDirectoryExport(token:string,kind:'pdf'|'xlsx',query:string,scope:FamilyScope='YEAR'):Promise<Blob>{
  const q=query||undefined;
  let response:Response|undefined;
  try {
    response=await fetch(`${API}/schooling/exports/families.${kind}${qp({q,enrolled_only:scope==='ALL'?'false':undefined,contact_status:scope==='TO_COMPLETE'?scope:undefined})}`,{headers:auth(token)});
  } catch(error) {
    if(error instanceof UserFacingError&&!['OFFLINE_NOT_CACHED','SESSION_RESTORING'].includes(error.code))throw error;
  }
  if(response?.ok)return namedBlob(response);
  if(response&&response.status<500)throw new Error(await errorDetail(response,'Export familles impossible'));
  // the copy kept on the device is the directory of the year: never printed under another title
  if(scope!=='YEAR')throw new Error('Ce document demande internet. Sans réseau, imprimez le répertoire « De l’année ».');
  const copy=await fetch(`${API}/schooling/families/offline-export-rows${qp({q,limit:1000,offset:0})}`,{headers:auth(token)});
  if(!copy.ok)throw new Error(await errorDetail(copy,'Copie locale du répertoire des familles indisponible'));
  const {items,school_name,school}=await copy.json() as {items:{cells:string[]}[];school_name?:string;school?:PrintedSchool};
  const {familyDirectoryDocument}=await import('./offline/student_exports');
  return familyDirectoryDocument(kind,school||school_name||'EduSync',items.map(row=>row.cells));
}
export function familyDirectoryPdf(token:string,q='',scope:FamilyScope='YEAR'):Promise<Blob>{return familyDirectoryExport(token,'pdf',q,scope);}
export function familyDirectoryXlsx(token:string,q='',scope:FamilyScope='YEAR'):Promise<Blob>{return familyDirectoryExport(token,'xlsx',q,scope);}
export async function studentProfilePdf(token:string,id:string):Promise<Blob>{return documentWithLocalCopy(token,`/schooling/students/${id}/profile.pdf`,`/schooling/students/${id}/offline-copy`,'application/pdf');}

// Point 4D — Effectifs & dépôts (préservation Desktop)
export type EffectifsScope='ALL'|'MATERNELLE'|'PRIMAIRE'|'SECONDAIRE';
export type FGT={female:number;male:number;total:number};
export type EffectifsRow={section:string;label:string;code:string;enrolled:FGT;abandoned:FGT;transferred:FGT;active:FGT;deceased?:FGT};
export type EffectifsOverview={active_students:number;active_girls:number;active_boys:number;active_classes:number;average_per_class:number;scope:EffectifsScope;academic_year:AcademicYear};
export type EffectifsCounts={items:EffectifsRow[];total:EffectifsRow;scope:EffectifsScope;group_by:'class'|'section'|'option';academic_year:AcademicYear};
export type EffectifsMovement={id:string;event_type:'ABANDON'|'DEATH'|'TRANSFER'|'SUSPEND'|'REINTEGRATE'|'CLASS_CHANGE';effective_date:string;reason:string;destination?:string|null;matricule:string;student_name:string;gender?:string|null;section_label:string;class_label:string};
export type DepositRow={id:string;deposited_on:string;quantity:string;notes?:string|null;matricule:string;student_name:string;gender?:string|null;section_label:string;class_label:string;contribution_label:string;unit:string;recorded_by_name:string};
export type ContributionType={id:string;code:string;label:string;unit:string};
function qp(params:Record<string,string|number|undefined|null>){const q=new URLSearchParams();Object.entries(params).forEach(([k,v])=>{if(v!==undefined&&v!==null&&v!=='')q.set(k,String(v))});const s=q.toString();return s?`?${s}`:''}
export async function getEffectifsOverview(token:string,scope:EffectifsScope='ALL',yearId?:string):Promise<EffectifsOverview>{const r=await fetch(`${API}/effectifs/overview${qp({scope,year_id:yearId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Effectifs indisponibles'));return r.json()}
export async function getEffectifsCounts(token:string,groupBy:'class'|'section'|'option',scope:EffectifsScope='ALL',yearId?:string):Promise<EffectifsCounts>{const r=await fetch(`${API}/effectifs/counts${qp({group_by:groupBy,scope,year_id:yearId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Tableau des effectifs indisponible'));return r.json()}
export async function getEffectifsMovements(token:string,scope:EffectifsScope='ALL',input:{yearId?:string;classId?:string;eventType?:string;q?:string;limit?:number;offset?:number}={}):Promise<{items:EffectifsMovement[];total:number;limit:number;offset:number}>{const r=await fetch(`${API}/effectifs/movements${qp({scope,year_id:input.yearId,class_id:input.classId,event_type:input.eventType,q:input.q,limit:input.limit??50,offset:input.offset??0})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Mouvements indisponibles'));return r.json()}
export async function getDepositRegister(token:string,scope:EffectifsScope='ALL',input:{yearId?:string;classId?:string;contributionTypeId?:string;q?:string;limit?:number;offset?:number}={}):Promise<{items:DepositRow[];total:number;limit:number;offset:number}>{const r=await fetch(`${API}/effectifs/deposits${qp({scope,year_id:input.yearId,class_id:input.classId,contribution_type_id:input.contributionTypeId,q:input.q,limit:input.limit??100,offset:input.offset??0})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Registre des dépôts indisponible'));return r.json()}
export async function listContributionTypes(token:string):Promise<ContributionType[]>{const r=await fetch(`${API}/effectifs/contribution-types`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Contributions indisponibles'));return r.json()}
export async function depositEnrollmentRows(token:string,scope:EffectifsScope,yearId?:string){
  const response=await fetch(API+contributionRegisterPath(scope,yearId),{headers:auth(token)});
  return json<{rows:{student_id:string;enrollment_id?:string}[]}>(response,'Registre des contributions indisponible');
}
export async function recordMaterialDeposit(token:string,input:{enrollment_id:string;contribution_type_id:string;quantity:number;deposited_on?:string;notes?:string|null;scope?:EffectifsScope}){const r=await fetch(`${API}/effectifs/deposits`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Dépôt impossible à enregistrer'));const b=await r.json();return b.body??b}
async function documentWithLocalCopy(token: string, livePath: string, copyPath: string, contentType: string): Promise<Blob> {
  let response: Response | undefined;
  try {
    response = await fetch(API+livePath,{headers:auth(token)});
  } catch (error) {
    if (error instanceof UserFacingError && !['OFFLINE_NOT_CACHED','SESSION_RESTORING'].includes(error.code)) throw error;
  }
  if (response?.ok) return namedBlob(response);
  if (response && response.status < 500) throw new Error(await errorDetail(response,'Export impossible'));
  const copy = await fetch(API+copyPath,{headers:auth(token)});
  if (!copy.ok) throw new Error(await errorDetail(copy,'Copie locale du document indisponible'));
  const {data,filename} = await copy.json() as {data:string;filename?:string};
  const bytes=Uint8Array.from(atob(data), character => character.charCodeAt(0));
  // Without network the document keeps a real file name too (the server's, or the last part of its address).
  const name=filename||livePath.split('?')[0].split('/').pop()||'document';
  return new File([bytes],name,{type:contentType});
}

const XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

export function fetchEffectifsExport(token:string,kind:'pdf'|'xlsx'|'print',groupBy:'class'|'section'|'option',scope:EffectifsScope,yearId?:string):Promise<Blob>{
  const format = kind==='xlsx' ? 'xlsx' : 'pdf';
  const path = kind==='print' ? 'print/counts.pdf' : `exports/counts.${format}`;
  return documentWithLocalCopy(token,`/effectifs/${path}${qp({group_by:groupBy,scope,year_id:yearId})}`,
    headcountsCopyPath(format,groupBy,scope,yearId),format==='xlsx'?XLSX_TYPE:'application/pdf');
}

export function fetchDepositsExport(token:string,scope:EffectifsScope,yearId?:string):Promise<Blob>{
  return documentWithLocalCopy(token,`/effectifs/exports/deposits.xlsx${qp({scope,year_id:yearId})}`,depositsCopyPath(scope,yearId),XLSX_TYPE);
}

// Point 5 — Centre documentaire
export type DocumentCatalogItem={code:string;label:string;module:string;formats:string[];preservation:string;status:string;source:string;capability?:string|null;archive_codes?:string[]};
export async function getDocumentCatalog(token:string):Promise<{items:DocumentCatalogItem[];families?:DocumentCatalogItem[];canonical_count:number;visible_count:number;doctrine:string}>{const r=await fetch(`${API}/documents/catalog`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Catalogue documentaire indisponible'));return r.json()}
export function studentImportTemplate(token:string,academicYearId?:string):Promise<Blob>{
  return documentWithLocalCopy(token,'/documents/student-import-template.xlsx'+qp({academic_year_id:academicYearId}),
    studentImportTemplateCopyPath(academicYearId),XLSX_TYPE);
}

// Point 6A — Encaissement industriel
export type CheckoutPerson={student_id:string;family_id:string;matricule:string;last_name:string;middle_name:string;first_name:string;family_name?:string;phone?:string;enrollment_id:string;class_label:string};
export type CheckoutCharge={requires?:string[];together?:string[];id:string;label:string;currency:'CDF'|'USD';net_amount:string;paid_amount:string;remaining:string;periodicity:'ONE_OFF'|'MONTHLY'|'PERIODIC'|'INSTALLMENT';period_label?:string|null;period_order?:number|null;sequence_group?:string|null;sequence_order?:number|null;eligible:boolean;lock_reason?:string|null};
export async function checkoutSearch(token:string,q:string):Promise<{items:CheckoutPerson[]}>{const r=await fetch(`${API}/finance/checkout/search?q=${encodeURIComponent(q)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Recherche encaissement impossible'));return r.json()}
export async function checkoutFamily(token:string,id:string):Promise<{items:CheckoutPerson[]}>{const r=await fetch(`${API}/finance/checkout/family/${id}/children`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Famille indisponible'));return r.json()}
export type RegistrationBundleDue={ready:boolean;items:Array<{charge_id:string;fee_code:string;label:string;currency:'CDF'|'USD';balance:string}>;totals:Record<string,string>};
export async function checkoutRegistrationBundle(token:string,id:string):Promise<RegistrationBundleDue>{
 const r=await fetch(`${API}/finance/checkout/registration-bundle/${id}`,{headers:auth(token)});
 if(!r.ok)throw new Error(await errorDetail(r,'Obligations d’inscription indisponibles'));return r.json();
}
export async function checkoutBalance(token:string,id:string):Promise<{items:CheckoutCharge[];rhythm?:PaymentRhythm|null}>{const r=await fetch(`${API}/finance/checkout/balance/${id}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Situation financière indisponible'));return r.json()}
export type PaymentOptions={accepted_modes:string[];partial_payments_enabled:boolean;partial_min_amount:string;future_charge_payments_enabled:boolean;advance_payments_enabled:boolean};
export async function paymentOptions(token:string):Promise<PaymentOptions|null>{const r=await fetch(`${API}/finance/checkout/payment-options`,{headers:auth(token)});return r.ok?r.json():null}
export type PaymentPolicy=PaymentOptions&{partial_reporting_mode:string;version:number|null};
export async function getPaymentPolicy(token:string):Promise<PaymentPolicy>{const r=await fetch(`${API}/settings/payment-policy`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Règles d’encaissement indisponibles'));return r.json()}
export async function putPaymentPolicy(token:string,input:Record<string,unknown>):Promise<PaymentPolicy>{const r=await fetch(`${API}/settings/payment-policy`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Règles d’encaissement impossibles à enregistrer'));return r.json()}
export async function checkoutCollect(token:string,body:{enrollment_id:string;charge_ids:string[];amount:string;currency:string;mode?:string;reference?:string|null},key:string){const r=await fetch(`${API}/finance/checkout/collect`,{method:'POST',headers:{...auth(token),'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Encaissement refusé'));return r.json()}

export type TenderWithFundResult={payment:{id:string;receipt_number:string;amount:string;currency:string;replayed?:boolean};fund:{id:string;receipt_number:string;amount:string;currency:string};payment_amount:string;fund_amount:string;replayed:boolean};
export async function checkoutCollectWithFund(token:string,body:{enrollment_id:string;charge_ids:string[];amount:string;currency:string;mode:string;reference?:string|null},key:string):Promise<TenderWithFundResult>{
 const r=await fetch(`${API}/finance/checkout/collect-with-fund`,{method:'POST',headers:{...auth(token),'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify(body)});
 if(!r.ok)throw new Error(await errorDetail(r,'Encaissement avec fonds anticipé refusé'));return r.json();
}

// Point 6B — Autres encaissements / dettes transannuelles / ventes d'articles
export type OldDebt={enrollment_id:string;academic_year_id:string;academic_year:string;class_label:string;charge_id:string;label:string;currency:'CDF'|'USD';net_amount:string;paid_amount:string;remaining:string;period_label?:string|null;periodicity:string};
export type SaleProduct={id:string;code:string;label:string;currency:'CDF'|'USD';unit_price:string;stock_tracking:boolean;stock_quantity?:string|null;low_threshold?:string|null};
export async function checkoutOldDebts(token:string,studentId:string):Promise<{items:OldDebt[]}>{const r=await fetch(`${API}/finance/checkout/old-debts/${studentId}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Anciennes dettes indisponibles'));return r.json()}
export async function checkoutProducts(token:string,q=''):Promise<{items:SaleProduct[]}>{const r=await fetch(`${API}/finance/checkout/products?q=${encodeURIComponent(q)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Articles indisponibles'));return r.json()}
export async function checkoutSellProduct(token:string,body:{student_id?:string|null;enrollment_id?:string|null;product_id:string;quantity:string},key:string){const r=await fetch(`${API}/finance/checkout/products/sell`,{method:'POST',headers:{...auth(token),'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Vente refusée'));return r.json()}
// Point 6C — Recouvrement / suivi mensuel
export type RecoveryMonthlyRow={ord?:number;month_label:string;debtors:number|null;in_order:number|null;not_in_order:number|null;expected:string;cash_collected:string;outside_cash:string;regularized_total:string;remaining:string;recovery_rate:string|number};
export async function recoveryMonthly(token:string,yearId?:string,currency:string=schoolCurrency()):Promise<{academic_year:{id:string;label:string;start_date:string};currency:string;items:RecoveryMonthlyRow[];total:RecoveryMonthlyRow}>{const r=await fetch(`${API}/finance/recovery/monthly${qp({year_id:yearId,currency})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Suivi mensuel indisponible'));return r.json()}
// Executive money view (owner, 2026-11-08): money received today / week / month / since the start of the year, and what remains to recover.
type PilotagePeriods={today:string;week:string;month:string;year:string;today_receipts?:string;today_cancellations?:string;today_expenses?:string;year_history?:string};
export type FeeShare={fee:string;amount:string};
export type FinancePilotage={academic_year:{id:string;label:string;start_date:string;period_start?:string};today:string;week_start:string;month_start:string;cash:{CDF:PilotagePeriods;USD:PilotagePeriods}|null;recovery:{CDF:PilotageRecovery;USD:PilotageRecovery}};
// « Reste à recouvrer » par type de frais (propriétaire, 29/11/2026) ; overdue = la part déjà échue aujourd'hui.
export type RecoveryByFee={fee_type_id:string|null;fee:string;expected:string;regularized:string;remaining:string;overdue:string|null;debtors:number};
export type PilotageRecovery={expected:string;regularized:string;remaining:string;rate:string;by_fee?:RecoveryByFee[]};
export async function financePilotage(token:string,yearId?:string):Promise<FinancePilotage>{const r=await fetch(`${API}/finance/recovery/pilotage${qp({year_id:yearId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Situation financière indisponible'));return r.json()}
/** Recovery documents without network (owner, 2026-12-09): the server PDF when it answers; otherwise the device draws it
 * from the copy of the same screen it keeps (same letterhead, same columns). Same rule as the pupil directory above. */
async function recoveryExportOrCopy(token:string,exportPath:string,screenPath:string,fallback:string,build:(data:any)=>Promise<Blob>):Promise<Blob>{
  let response:Response|undefined;
  try {
    response=await fetch(API+exportPath,{headers:auth(token)});
  } catch(error) {
    if(error instanceof UserFacingError&&!['OFFLINE_NOT_CACHED','SESSION_RESTORING'].includes(error.code))throw error;
  }
  if(response?.ok)return namedBlob(response);
  if(response&&response.status<500)throw new Error(await errorDetail(response,fallback));
  const copy=await fetch(API+screenPath,{headers:auth(token)});
  if(!copy.ok)throw new Error(await errorDetail(copy,'Ce tableau n’est pas encore gardé sur l’appareil : ouvrez-le une fois avec le réseau.'));
  return build(await copy.json());
}
/** The school's name on a document the device draws: the name of the space this device keeps. */
async function deviceSchoolName():Promise<string>{return (await import('./platform/offline_session')).knownSchool()?.session.school?.name||'EduSync'}
/** « Excel (sans numéro) » of a periodic report: the server's workbook when it answers, otherwise the device's (same columns). */
export async function periodicReportExcel(token:string,path:string,xlsxPath:string,type:string):Promise<Blob>{
  return recoveryExportOrCopy(token,xlsxPath,path,'Export du rapport impossible',
    async data=>(await import('./offline/report_exports')).periodicReportDocument(data,type,await deviceSchoolName()));
}
export async function recoveryMonthlyExport(token:string,kind:'pdf'|'xlsx',yearId?:string,currency:string=schoolCurrency()):Promise<Blob>{
  const q=qp({year_id:yearId,currency});
  return recoveryExportOrCopy(token,`/finance/recovery/monthly.${kind}${q}`,`/finance/recovery/monthly${q}`,'Export du suivi mensuel impossible',
    async data=>(await import('./offline/recovery_exports')).monthlyDocument(kind,data));
}
export async function recoveryClasses(token:string,yearId?:string):Promise<any>{const r=await fetch(`${API}/finance/recovery/classes${qp({year_id:yearId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Classes indisponibles'));return r.json()}
export async function recoveryClassRegister(token:string,classId:string,yearId?:string,currency:string=schoolCurrency()):Promise<any>{const r=await fetch(`${API}/finance/recovery/class-register${qp({class_id:classId,year_id:yearId,currency})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Registre indisponible'));return r.json()}
export async function recoveryClassRegisterExport(token:string,kind:'pdf'|'xlsx',classId:string,yearId?:string,currency:string=schoolCurrency()):Promise<Blob>{
  const q=qp({class_id:classId,year_id:yearId,currency});
  return recoveryExportOrCopy(token,`/finance/recovery/class-register.${kind}${q}`,`/finance/recovery/class-register${q}`,'Export du registre impossible',
    async data=>(await import('./offline/recovery_exports')).classRegisterDocument(kind,data,currency));
}
export async function recoveryClassRegisterBundleExport(token:string,kind:'pdf'|'xlsx',scope:'section'|'school',yearId?:string,currency:string=schoolCurrency(),sectionId?:string):Promise<Blob>{return fetchProtectedBlob(token,`${API}/finance/recovery/class-register-bundle.${kind}${qp({scope,section_id:sectionId,year_id:yearId,currency})}`,'Export groupé des registres impossible')}
export async function recoverySections(token:string,yearId?:string):Promise<any>{const r=await fetch(`${API}/finance/recovery/sections${qp({year_id:yearId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Sections indisponibles'));return r.json()}
export async function recoveryFees(token:string,yearId?:string,sectionId?:string):Promise<any>{const r=await fetch(`${API}/finance/recovery/fees${qp({year_id:yearId,section_id:sectionId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Types de frais indisponibles'));return r.json()}
export type FollowupRow={student_id:string;matricule:string;student_name:string;terminal?:string|null;due:string;settled:string;remaining:string;missing:string[];status:'OK'|'PARTIAL'|'NONE'|'NA';status_label:string};
export type FollowupResponse={academic_year:{id:string;label:string};class_label:string;currency:'CDF'|'USD';fees:Array<{key:string;label:string;periods:Array<{key:string;label:string;order:number}>}>;
  data:null|{class_label:string;currency:'CDF'|'USD';fee_label:string;period_label:string;column:string;cumulative:boolean;periods:string[];title:string;counts:{students:number;in_order:number;not_in_order:number;partial:number};expected:string;remaining:string;rate:number;rows:FollowupRow[]}};
type FollowupQuery={class_id:string;column?:string;cumulative?:boolean;currency?:string;year_id?:string;all_students?:boolean};
const followupQs=(f:FollowupQuery)=>qp({...f,cumulative:f.cumulative===false?'false':undefined,all_students:f.all_students?'true':undefined} as any);
/** Suivi financier (2026-10-25): pupils in order / not in order for a fee up to a period, per class. */
export async function fetchFollowup(token:string,f:FollowupQuery):Promise<FollowupResponse & {cachedAt?: number}> {
  const response = await fetch(`${API}/finance/recovery/followup${followupQs(f)}`, {headers:auth(token)});
  if (!response.ok) throw new Error(await errorDetail(response,'Suivi financier indisponible'));
  const cachedAt = Number(response.headers.get('X-EduSync-Cached-At'));
  return {...await response.json(), cachedAt: cachedAt > 0 ? cachedAt : undefined};
}
export async function followupFile(token:string,kind:'pdf'|'xlsx',f:FollowupQuery):Promise<Blob>{return fetchProtectedBlob(token,`${API}/finance/recovery/followup.${kind}${followupQs(f)}`,'Liste indisponible')}
export async function recoverySummary(token:string,kind:'class'|'section'|'school',yearId?:string,currency:string=schoolCurrency(),classId?:string,sectionId?:string,periodOrder?:number,feeTypeId?:string):Promise<any>{const r=await fetch(`${API}/finance/recovery/summary/${kind}${qp({year_id:yearId,currency,class_id:classId,section_id:sectionId,period_order:periodOrder,fee_type_id:feeTypeId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Synthèse indisponible'));return r.json()}
export async function recoverySummaryExport(token:string,kind:'class'|'section'|'school',fmt:'pdf'|'xlsx',yearId?:string,currency:string=schoolCurrency(),classId?:string,sectionId?:string,periodOrder?:number,feeTypeId?:string):Promise<Blob>{
  // The copy is the screen's own address: the class only for a class, the section only for a section (as recovery.tsx reads it).
  const screen=qp({year_id:yearId,currency,class_id:kind==='class'?classId:undefined,section_id:kind==='section'?sectionId:undefined,
    period_order:kind==='class'?undefined:periodOrder,fee_type_id:kind==='class'?undefined:feeTypeId});
  return recoveryExportOrCopy(token,`/finance/recovery/summary/${kind}.${fmt}${qp({year_id:yearId,currency,class_id:classId,section_id:sectionId,period_order:periodOrder,fee_type_id:feeTypeId})}`,
    `/finance/recovery/summary/${kind}${screen}`,'Export de la synthèse impossible',
    async data=>(await import('./offline/recovery_exports')).summaryDocument(fmt,kind,data));
}
// Rapport de recouvrement de direction (2026-11-14): one fee and one period, one fee up to a date, or every fee already due.
export type DirectionReportParams={yearId?:string;currency?:string;feeTypeId?:string;periodOrder?:number;asOf?:string};
const directionQuery=(p:DirectionReportParams)=>qp({year_id:p.yearId,currency:p.currency,fee_type_id:p.feeTypeId,period_order:p.periodOrder,as_of:p.asOf});
export async function recoveryDirectionReport(token:string,p:DirectionReportParams):Promise<any>{const r=await fetch(`${API}/finance/recovery/direction-report${directionQuery(p)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Rapport de recouvrement indisponible'));return r.json()}
export async function recoveryDigestSend(token:string,kind:'WEEK'|'MONTH',currency:string='CDF'):Promise<{sent:string[];already_sent:string[];without_email:string[]}>{const r=await fetch(`${API}/finance/recovery/digest/send`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({kind,currency})});if(!r.ok)throw new Error(await errorDetail(r,'Envoi impossible'));return r.json()}
export async function recoveryDigestPdf(token:string,kind:'WEEK'|'MONTH',currency:string='CDF'):Promise<Blob>{return fetchProtectedBlob(token,`${API}/finance/recovery/digest.pdf${qp({kind,currency})}`,'Rapport impossible à produire')}
export async function recoveryDirectionReportPdf(token:string,p:DirectionReportParams):Promise<Blob>{return fetchProtectedBlob(token,`${API}/finance/recovery/direction-report.pdf${directionQuery(p)}`,'Rapport de recouvrement impossible à produire')}
// Point 6F — Caisse industrielle multi-caissier
export type CashCurrencySummary={opening:string;receipts:string;expenses:string;reversals?:string;expected_cash:string;counted?:string|null;variance?:string|null};
export type CashSession={id:string;membership_id:string;business_date:string;opened_at:string;closed_at?:string|null;status:'OPEN'|'CLOSED';cdf:CashCurrencySummary;usd:CashCurrencySummary};
export async function cashCurrent(token:string):Promise<{session:CashSession|null}>{const r=await fetch(`${API}/finance/cash/current`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'État de caisse indisponible'));return r.json()}
/** 2026-11-27: reopening the same day after a closure is asked first — the answer comes back as {confirm, message}. */
export async function cashOpen(token:string,opening_cdf='0',opening_usd='0',confirm_reopen=false):Promise<CashSession|{confirm:true;message:string}>{const r=await fetch(`${API}/finance/cash/open`,{method:'POST',headers:{...mutationHeaders(token),'Content-Type':'application/json'},body:JSON.stringify({opening_cdf,opening_usd,confirm_reopen})});
  if(r.status===409){try{const b=await r.clone().json();if(b?.detail?.code==='REOPEN_SAME_DAY')return {confirm:true,message:String(b.detail.message)}}catch{/* non JSON */}}
  if(!r.ok)throw new Error(await errorDetail(r,'Ouverture de caisse impossible'));return r.json()}
export async function cashClose(token:string,counted_cdf:string,counted_usd:string,note?:string):Promise<CashSession>{const r=await fetch(`${API}/finance/cash/close`,{method:'POST',headers:{...mutationHeaders(token),'Content-Type':'application/json'},body:JSON.stringify({counted_cdf,counted_usd,note})});if(!r.ok)throw new Error(await errorDetail(r,'Clôture de caisse impossible'));return r.json()}
export async function cashHistory(token:string,day:string):Promise<{items:CashSession[]}>{const r=await fetch(`${API}/finance/cash/history${qp({day})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Historique de caisse indisponible'));return r.json()}
export type CashJournalMovement = {
  created_at: string; kind: string; reference: string; amount: string; currency: 'CDF' | 'USD';
  payment_id?: string | null; reversed?: boolean; pending?: boolean; party?: string | null;
  class_label?: string | null; reason?: string | null; allocation_detail?: string | null;
};
export async function cashJournal(token:string,id:string):Promise<{session:CashSession;items:CashJournalMovement[]}>{const r=await fetch(`${API}/finance/cash/${id}/journal`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Journal de caisse indisponible'));return r.json()}

export type CashSessionRow=CashSession&{cashier_name:string;counted_cdf?:string|null;counted_usd?:string|null;close_note?:string|null};
export type CashSessionsPage={start:string;end:string;total:number;items:CashSessionRow[];all_cashiers:boolean;page_totals:Record<'CDF'|'USD',{receipts:string;expenses:string;reversals:string;expected_cash:string}>};
/** Cash sessions of a period (2026-10-25): own sessions, or every cashier with finance.cash.other.read. */
export async function cashSessions(token:string,f:{start?:string;end?:string;status?:string;membership_id?:string;limit?:number;offset?:number}):Promise<CashSessionsPage>{const r=await fetch(`${API}/finance/cash/sessions${qp(f as any)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Historique des caisses indisponible'));return r.json()}
export async function cashSessionsXlsx(token:string,f:{start?:string;end?:string;status?:string;membership_id?:string}):Promise<Blob>{return fetchProtectedBlob(token,`${API}/finance/cash/sessions.xlsx${qp(f as any)}`,'Export des caisses indisponible')}
export async function cashSessionJournalFile(token:string,id:string,kind:'pdf'|'xlsx'):Promise<Blob>{return fetchProtectedBlob(token,`${API}/finance/cash/${id}/journal.${kind}`,'Journal de caisse indisponible')}
export async function cashDaySummary(token:string,day?:string):Promise<any>{const r=await fetch(`${API}/finance/cash/day-summary${qp({day})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Situation globale indisponible'));return r.json()}
// Point 6G — Rapports financiers dynamiques
export type FinanceReportTemplate={id?:string;code:string;label:string;description?:string|null;scope_mode:'MY_CASH'|'ONE_CASHIER'|'ALL_CASHIERS';sections:string[];system_template:boolean;enabled:boolean};
export type CommTemplate={id:string;code:string;label:string;channel:string;body:string;enabled:boolean;version:number;updated_at:string};
export async function commTemplates(token:string):Promise<{items:CommTemplate[];variables:string[]}>{const r=await fetch(`${API}/communications/templates`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Modèles indisponibles'));return r.json()}
export async function saveCommTemplate(token:string,b:{code:string;label:string;channel:string;body:string}):Promise<{id:string;version:number}>{const r=await fetch(`${API}/communications/templates`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(b)});if(!r.ok)throw new Error(await errorDetail(r,'Modèle non enregistré'));return r.json()}
export async function previewCommTemplate(token:string,body:string,values:Record<string,string>):Promise<{text:string;estimated_segments:number;sms_units:number}>{const r=await fetch(`${API}/communications/templates/preview`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({body,values})});if(!r.ok)throw new Error(await errorDetail(r,'Aperçu indisponible'));return r.json()}
export async function financeReportTemplates(token:string):Promise<{items:FinanceReportTemplate[]}>{const r=await fetch(`${API}/finance/reports/templates`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Modèles de rapports indisponibles'));return r.json()}
export async function financeReportPreview(token:string,template_code:string,period:'TODAY'|'WEEK'|'MONTH'|'CUSTOM',currency:'CDF'|'USD',start?:string,end?:string):Promise<any>{const r=await fetch(`${API}/finance/reports/preview${qp({template_code,period,currency,start,end})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Rapport indisponible'));return r.json()}

// Point 6H — Décisions financières / responsabilités / crédits
export type FinanceDecision={id:string;student:string;class_label:string;fee_label?:string|null;decision_type:string;currency:'CDF'|'USD';amount:string;value_type?:string|null;scope_type?:string|null;reason:string;effective_date:string;status:'ACTIVE'|'CANCELLED'};
export type FinanceResponsibility={id:string;enrollment_id:string;student:string;class_label:string;responsibility_mode:'FAMILY'|'PAYROLL'|'SCHOOL'|'THIRD_PARTY';responsible_label?:string|null;effective_from:string;effective_until?:string|null;notes?:string|null};
export type FinanceCredit={id:string;student?:string|null;class_label?:string|null;currency:'CDF'|'USD';original_amount:string;consumed_amount:string;remaining:string;origin:string;status:string;created_at:string};
export async function financeDecisions(token:string,status='ACTIVE'):Promise<{items:FinanceDecision[]}>{const r=await fetch(`${API}/finance/controls/decisions?status=${status}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Décisions indisponibles'));return r.json();}
export async function financeDecisionCreate(token:string,input:any){const r=await fetch(`${API}/finance/controls/decisions`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Décision impossible'));return r.json();}
export async function financeDecisionCancel(token:string,id:string,reason:string){const r=await fetch(`${API}/finance/controls/decisions/${id}/cancel`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Annulation impossible'));return r.json();}
export async function financeResponsibilities(token:string):Promise<{items:FinanceResponsibility[]}>{const r=await fetch(`${API}/finance/controls/responsibilities`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Responsabilités indisponibles'));return r.json();}
export async function financeResponsibilitySet(token:string,input:any){const r=await fetch(`${API}/finance/controls/responsibilities`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Responsabilité impossible'));return r.json();}
export async function financeCredits(token:string,status='OPEN'):Promise<{items:FinanceCredit[];read_only:boolean}>{const r=await fetch(`${API}/finance/controls/credits?status=${status}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Crédits indisponibles'));return r.json();}
// Point 6I — Suivi des frais (projection de pilotage; aucune dette parallèle)
export type FeeTrackingRow={student_id:string;matricule:string;student_name:string;class_label:string;fee_type_id:string;fee_label:string;category_label:string;net_expected:string;regularized:string;remaining:string;decisions:string};
export async function feeTrackingTaxonomy(token:string,input:{yearId?:string;currency?:string;classId?:string;sectionId?:string}={}):Promise<any>{const r=await fetch(`${API}/finance/fees/taxonomy${qp({year_id:input.yearId,currency:input.currency??schoolCurrency(),class_id:input.classId,section_id:input.sectionId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Types de frais indisponibles'));return r.json()}
export async function feeTrackingOverview(token:string,input:{yearId?:string;currency?:string;feeTypeId?:string;categoryId?:string;classId?:string;sectionId?:string}={}):Promise<any>{const r=await fetch(`${API}/finance/fees/overview${qp({year_id:input.yearId,currency:input.currency??schoolCurrency(),fee_type_id:input.feeTypeId,category_id:input.categoryId,class_id:input.classId,section_id:input.sectionId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Suivi des frais indisponible'));return r.json()}
export async function feeTrackingStudents(token:string,input:{yearId?:string;currency?:string;feeTypeId?:string;categoryId?:string;classId?:string;sectionId?:string;status?:string;q?:string;limit?:number;offset?:number}={}):Promise<{items:FeeTrackingRow[];total:number;totals?:{net_expected:string;regularized:string;remaining:string}}>{
  const url=(q?:string)=>`${API}/finance/fees/students${qp({year_id:input.yearId,currency:input.currency??schoolCurrency(),fee_type_id:input.feeTypeId,category_id:input.categoryId,class_id:input.classId,section_id:input.sectionId,status:input.status,q,limit:input.limit?String(input.limit):undefined,offset:input.offset?String(input.offset):undefined})}`;
  let r:Response;
  try{r=await fetch(url(input.q),{headers:auth(token)})}
  catch(e){
    // without network, a search is made on the device in the list kept for the same filters (robot hors connexion, 01/01/2027)
    if(!input.q?.trim()||input.offset)throw e;
    const kept=await fetch(url(undefined),{headers:auth(token)}).then(x=>x.ok?x.json() as Promise<{items:FeeTrackingRow[];total:number}>:null).catch(()=>null);
    const found=kept?(await import('./offline/fee_search')).searchOnDevice(kept,input.q):null;
    if(!found)throw e;return found}
  if(!r.ok)throw new Error(await errorDetail(r,'Détail des frais indisponible'));return r.json()}
export async function studentFeeSummary(token:string,id:string,currency:string=schoolCurrency()):Promise<any>{const r=await fetch(`${API}/finance/fees/student/${id}${qp({currency})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Situation financière élève indisponible'));return r.json()}
export async function familyFeeSummary(token:string,id:string,currency:string=schoolCurrency()):Promise<any>{const r=await fetch(`${API}/finance/fees/family/${id}${qp({currency})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Situation financière famille indisponible'));return r.json()}
export async function getFamily(token:string,id:string):Promise<any>{const r=await fetch(`${API}/schooling/families/${id}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Fiche famille indisponible'));return r.json()}
// Point 9 — Intendance industrielle
export async function stewardshipDashboard(token:string):Promise<any>{const r=await fetch(`${API}/stewardship/dashboard`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Cockpit Intendance indisponible'));return r.json()}
export async function stewardshipStock(token:string):Promise<any>{const r=await fetch(`${API}/stewardship/stock`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Stock indisponible'));return r.json()}
export async function stewardshipMovements(token:string):Promise<any>{const r=await fetch(`${API}/stewardship/stock/movements`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Mouvements indisponibles'));return r.json()}
export async function stewardshipAssets(token:string):Promise<any>{const r=await fetch(`${API}/stewardship/assets`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Patrimoine indisponible'));return r.json()}
export async function stewardshipLocations(token:string):Promise<any>{const r=await fetch(`${API}/stewardship/locations`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Locaux indisponibles'));return r.json()}
export async function stewardshipSaleStock(token:string):Promise<any>{const r=await fetch(`${API}/stewardship/sale-stock`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Stock de vente indisponible'));return r.json()}
export async function stewardshipMove(token:string,input:any):Promise<any>{const r=await fetch(`${API}/stewardship/stock/movements`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Mouvement de stock impossible'));return r.json()}
export async function stewardshipAssetTypes(token:string):Promise<any>{const r=await fetch(`${API}/stewardship/asset-types`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Types de biens indisponibles'));return r.json()}
export async function stewardshipAssetCreate(token:string,input:any):Promise<any>{const r=await fetch(`${API}/stewardship/assets`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Bien impossible à enregistrer'));return r.json()}
// History of a durable asset (inventory.assets.history.read): status, location and reason of every change.
export async function stewardshipAssetHistory(token:string,id:string):Promise<{items:any[]}>{const r=await fetch(`${API}/stewardship/assets/${id}/history`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Historique du bien indisponible'));return r.json()}
export async function stewardshipAssetStatus(token:string,id:string,input:any):Promise<any>{const r=await fetch(`${API}/stewardship/assets/${id}/status`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'État du bien impossible à modifier'));return r.json()}
export async function stewardshipCountDetail(token:string,id:string):Promise<any>{const r=await fetch(`${API}/stewardship/counts/${id}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Inventaire indisponible'));return r.json();}
export async function stewardshipCounts(token:string):Promise<any>{const r=await fetch(`${API}/stewardship/counts`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Inventaires indisponibles'));return r.json()}
export async function stewardshipCountCreate(token:string,notes?:string):Promise<any>{const r=await fetch(`${API}/stewardship/counts`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({notes:notes||null})});if(!r.ok)throw new Error(await errorDetail(r,'Inventaire impossible à créer'));return r.json()}
export async function stewardshipCountLine(token:string,id:string,input:any):Promise<any>{const r=await fetch(`${API}/stewardship/counts/${id}/lines`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Comptage impossible à enregistrer'));return r.json()}
export async function stewardshipCountValidate(token:string,id:string):Promise<any>{const r=await fetch(`${API}/stewardship/counts/${id}/validate`,{method:'POST',headers:mutationHeaders(token),body:'{}'});if(!r.ok)throw new Error(await errorDetail(r,'Inventaire impossible à valider'));return r.json()}
// Administration offline/synchronisation
export async function syncStatus(token:string):Promise<any>{const r=await fetch(`${API}/sync/status`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'État de synchronisation indisponible'));return r.json()}
export async function syncDevices(token:string):Promise<any>{const r=await fetch(`${API}/sync/devices`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Appareils indisponibles'));return r.json()}
export async function syncDeviceRegister(token:string,input:{label:string;platform?:string}):Promise<any>{const r=await fetch(`${API}/sync/devices`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Appareil impossible à enregistrer'));return r.json()}
export async function syncDeviceRevoke(token:string,id:string):Promise<void>{const r=await fetch(`${API}/sync/devices/${id}/revoke`,{method:'POST',headers:mutationHeaders(token),body:'{}'});if(!r.ok)throw new Error(await errorDetail(r,'Appareil impossible à révoquer'))}
export type SyncCursor={at:string;id:string};
export async function syncConflicts(token:string,cursor?:SyncCursor,limit=50):Promise<any>{const r=await fetch(`${API}/sync/conflicts${qp({limit,cursor_at:cursor?.at,cursor_id:cursor?.id})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Conflits de synchronisation indisponibles'));return r.json()}
export async function syncPendingOutbox(token:string,cursor?:SyncCursor,limit=50):Promise<any>{const r=await fetch(`${API}/sync/outbox/pending${qp({limit,cursor_at:cursor?.at,cursor_id:cursor?.id})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'File de synchronisation indisponible'));return r.json()}
// What each copy of the app keeps without network (31/12/2026, robot hors connexion).
export type SyncInstallation={installation_id:string;user_id:string;member:string|null;device_id:string|null;label:string;pending:number;oldest_pending_at:string|null;last_sync_at:string|null;reported_at:string;open_refusals:number;state:'REFUSED'|'SILENT'|'WAITING'|'SYNCED'};
export type SyncRefusal={installation_id:string;user_id:string;member:string|null;device:string;operation_key:string;label:string;reason:string;made_at:string|null;first_seen_at:string};
export async function syncInstallations(token:string):Promise<{items:SyncInstallation[]}>{const r=await fetch(`${API}/sync/installations`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Appareils indisponibles'));return r.json()}
export async function syncRefusals(token:string):Promise<{items:SyncRefusal[]}>{const r=await fetch(`${API}/sync/refusals`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Opérations refusées indisponibles'));return r.json()}
/** From the member's own device: ask whoever may authorize devices (01/01/2027). told = people alerted (0: already asked today). */
export async function syncAskAuthorization(token:string,installationId:string,label:string):Promise<{authorized:boolean;told:number}>{const r=await fetch(`${API}/sync/installations/${installationId}/ask-authorization`,{method:'POST',headers:{...mutationHeaders(token),'Content-Type':'application/json'},body:JSON.stringify({label})});if(!r.ok)throw new Error(await errorDetail(r,'Demande impossible'));return r.json()}
export async function syncAuthorizeInstallation(token:string,installationId:string,userId:string):Promise<{device_id:string;status:string;already:boolean}>{const r=await fetch(`${API}/sync/installations/${installationId}/authorize`,{method:'POST',headers:{...mutationHeaders(token),'Content-Type':'application/json'},body:JSON.stringify({user_id:userId})});if(!r.ok)throw new Error(await errorDetail(r,'Autorisation impossible'));return r.json()}
export async function syncReviewConflicts(token:string):Promise<any>{const r=await fetch(`${API}/sync/review-conflicts`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Conflits à arbitrer indisponibles'));return r.json()}
export async function syncResolveConflict(token:string,id:string,input:{decision:'RESOLVED'|'DISMISSED';note:string}):Promise<any>{const r=await fetch(`${API}/sync/review-conflicts/${id}/resolve`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Résolution du conflit impossible'));return r.json()}
export async function platformSchoolDetail(token:string,schoolId:string):Promise<any>{const r=await fetch(`${API}/platform/schools/${schoolId}/detail`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Fiche école indisponible'));return r.json();}
export async function platformRbacRoles(token:string):Promise<any[]>{const r=await fetch(`${API}/platform/rbac/roles`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Rôles indisponibles'));return r.json();}
export async function platformMembershipState(token:string,id:string,active:boolean,reason:string):Promise<any>{const r=await fetch(`${API}/platform/memberships/${id}/${active?'activate':'deactivate'}`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Modification d’accès impossible'));return r.json();}
export async function platformAssignRole(token:string,id:string,role_code:string,reason:string):Promise<any>{const r=await fetch(`${API}/platform/memberships/${id}/roles`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({role_code,reason})});if(!r.ok)throw new Error(await errorDetail(r,'Attribution du rôle impossible'));return r.json();}

export async function platformRevokeRole(token:string,id:string,role_code:string,reason:string):Promise<any>{const r=await fetch(`${API}/platform/memberships/${id}/roles/${encodeURIComponent(role_code)}/revoke`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Retrait du rôle impossible'));return r.json();}

export type StudentImportAnalysis={batch_id:string;filename:string;total_rows:number;valid_rows:number;warning_rows:number;error_rows:number;can_execute:boolean;preview:Array<{row_number:number;status:'VALID'|'WARNING'|'ERROR';data:any;issues:Array<{level:string;code:string;field:string;message:string}>}>;preview_truncated:boolean};
export async function analyzeStudentImport(token:string,file:File,academicYearId:string):Promise<StudentImportAnalysis>{const q=new URLSearchParams({filename:file.name,academic_year_id:academicYearId});const r=await fetch(`${API}/import/students/analyze?${q}`,{method:'POST',headers:{...auth(token),'Content-Type':file.name.toLowerCase().endsWith('.csv')?'text/csv':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'},body:await file.arrayBuffer()});if(!r.ok)throw new Error(await errorDetail(r,'Analyse import impossible'));return r.json()}
export async function executeStudentImport(token:string,batchId:string,acceptWarnings:boolean){const r=await fetch(`${API}/import/students/batches/${batchId}/execute`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({accept_warnings:acceptWarnings,confirm_separate_households:true})});if(!r.ok)throw new Error(await errorDetail(r,'Import impossible'));return r.json()}
export type StaffImportAnalysis={batch_id:string;filename:string;total_rows:number;valid_rows:number;warning_rows:number;error_rows:number;can_execute:boolean;preview:Array<{row_number:number;status:'VALID'|'WARNING'|'ERROR';data:any;issues:Array<{level:string;code:string;field:string;message:string}>}>;preview_truncated:boolean};
export async function staffImportTemplate(token:string):Promise<Blob>{return fetchProtectedBlob(token,`${API}/import/staff/template.xlsx`,'Modèle import personnel indisponible')}
export async function analyzeStaffImport(token:string,file:File):Promise<StaffImportAnalysis>{const q=new URLSearchParams({filename:file.name});const r=await fetch(`${API}/import/staff/analyze?${q}`,{method:'POST',headers:{...auth(token),'Content-Type':file.name.toLowerCase().endsWith('.csv')?'text/csv':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'},body:await file.arrayBuffer()});if(!r.ok)throw new Error(await errorDetail(r,'Analyse import personnel impossible'));return r.json()}
export async function executeStaffImport(token:string,batchId:string,acceptWarnings:boolean){const r=await fetch(`${API}/import/staff/batches/${batchId}/execute`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({accept_warnings:acceptWarnings})});if(!r.ok)throw new Error(await errorDetail(r,'Import personnel impossible'));return r.json()}
export type FinanceHistoryImportAnalysis={batch_id:string;filename:string;total_rows:number;valid_rows:number;warning_rows:number;error_rows:number;can_execute:boolean;preview:Array<{row_number:number;status:'VALID'|'WARNING'|'ERROR';data:any;issues:Array<{level:string;code:string;field:string;message:string}>}>;preview_truncated:boolean};
export async function financeHistoryImportTemplate(token:string):Promise<Blob>{return fetchProtectedBlob(token,`${API}/import/finance-history/template.xlsx`,'Modèle de reprise financière indisponible')}
export async function analyzeFinanceHistoryImport(token:string,file:File):Promise<FinanceHistoryImportAnalysis>{const q=new URLSearchParams({filename:file.name});const r=await fetch(`${API}/import/finance-history/analyze?${q}`,{method:'POST',headers:{...auth(token),'Content-Type':file.name.toLowerCase().endsWith('.csv')?'text/csv':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'},body:await file.arrayBuffer()});if(!r.ok)throw new Error(await errorDetail(r,'Analyse de la reprise financière impossible'));return r.json()}
export async function executeFinanceHistoryImport(token:string,batchId:string,acceptWarnings:boolean){const r=await fetch(`${API}/import/finance-history/batches/${batchId}/execute`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({accept_warnings:acceptWarnings,confirm_outside_cash:true})});if(!r.ok)throw new Error(await errorDetail(r,'Reprise financière impossible'));return r.json()}

export type ImportBatchItem={id:string;filename:string;source_format:string;status:string;total_rows:number;valid_rows:number;warning_rows:number;error_rows:number;created_at:string;executed_at:string|null};
export async function importBatchHistory(token:string,kind:'students'|'staff'|'finance-history',offset=0,limit=20):Promise<{kind:string;label:string;total:number;limit:number;offset:number;items:ImportBatchItem[]}>{const q=new URLSearchParams({offset:String(offset),limit:String(limit)});const r=await fetch(`${API}/import/batches/${kind}?${q}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Historique des imports indisponible'));return r.json()}
export async function importControlReport(token:string,kind:'students'|'staff'|'finance-history',batchId:string):Promise<Blob>{return fetchProtectedBlob(token,`${API}/import/batches/${kind}/${batchId}/control-report.xlsx`,'Rapport de contrôle indisponible')}
export async function platformGrantCollaborator(token:string,userId:string,reason:string):Promise<any>{const r=await fetch(`${API}/platform/collaborators/${userId}/grant`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Attribution du rôle collaborateur impossible'));return r.json();}
export async function platformRevokeCollaborator(token:string,userId:string,reason:string):Promise<any>{const r=await fetch(`${API}/platform/collaborators/${userId}/revoke`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Retrait du rôle collaborateur impossible'));return r.json();}

// --- Local closure 2026-10: account, first-run setup, documents, receipts, family basket -------------
export type DeviceSession={id:string;label:string|null;created_at:string;last_seen_at:string;revoked_at:string|null;current?:boolean;context?:string};
export type InternalNotification={id:string;category:string;title:string;body:string;created_at:string;read_at:string|null};
export type SetupStatus={setup_required:boolean;setup_available:boolean;token_required:boolean};
export type ArchivedDocument={id:string;document_code:string;format:'PDF'|'XLSX'|'CSV';title:string;byte_size:number;updated_at:string;file_name:string|null;generated_by:string|null;generations:number};
export type ReceiptFormat='A4'|'A5'|'80MM'|'58MM';
export type PrintSettings={receipt_policy:'NONE'|'PROPOSE'|'AUTO_PREVIEW';receipt_format:ReceiptFormat;receipt_prefix:string;receipt_copies:number;report_prefix?:string;version:number};
export type BasketLineInput={enrollment_id:string;charge_ids:string[];amount:string;currency:'CDF'|'USD'};
export type BasketResult={basket_id:string;family_id:string;totals:Record<string,string>;replayed:boolean;lines:{line_no:number;payment_id:string;receipt_number:string;amount:string;currency:string;last_name:string;middle_name?:string|null;first_name:string;class_label:string;allocations:{label:string;amount:string}[]}[]};

async function json<T>(r:Response,fallback:string):Promise<T>{if(!r.ok)throw new UserFacingError(await serverDetail(r,fallback));return r.json() as Promise<T>}
/** Business refusals (409/422) carry a French, user-facing explanation from the server: show it. */
async function serverDetail(r:Response,fallback:string){try{const b=await r.clone().json();if((r.status===409||r.status===422||r.status===403)&&typeof b?.detail==='string'&&b.detail.length<240)return b.detail}catch{/* non JSON */}return friendlyHttpMessage(r.status)||fallback}

export async function listNotifications(token:string){return json<{items:InternalNotification[]}>(await fetch(`${API}/notifications`,{headers:auth(token)}),'Notifications indisponibles')}
export async function dismissNotification(token:string,id:string){return json<{id:string}>(await fetch(`${API}/notifications/${id}/dismiss`,{method:'POST',headers:mutationHeaders(token)}),'Action impossible')}
export async function listMySessions(token:string){return json<{items:DeviceSession[]}>(await fetch(`${API}/auth/sessions`,{headers:auth(token)}),'Sessions indisponibles')}
export async function listPlatformSessions(token:string){return json<{items:DeviceSession[]}>(await fetch(`${API}/auth/platform/sessions`,{headers:auth(token),credentials:'include'}),'Sessions indisponibles')}
export async function revokePlatformSession(token:string,id:string){const r=await fetch(`${API}/auth/platform/sessions/${id}/revoke`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new UserFacingError(await serverDetail(r,'Révocation impossible'))}
export async function changeOrganisationPassword(token:string,input:{current_password:string;new_password:string}){const r=await fetch(`${API}/auth/organisation/password`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new UserFacingError(await serverDetail(r,'Modification du mot de passe impossible'));return r.json()}
export async function changePlatformPassword(token:string,input:{current_password:string;new_password:string}){const r=await fetch(`${API}/auth/platform/password`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new UserFacingError(await serverDetail(r,'Modification du mot de passe impossible'));return r.json()}
/** Signs this account out of every device (cookie-authenticated on the server, audited). */
export async function logoutAllDevices(){const r=await fetch(`${API}/auth/logout-all`,{method:'POST',credentials:'include'});if(!r.ok&&r.status!==401)throw new UserFacingError(await serverDetail(r,'Déconnexion impossible'))}
export async function revokeMySession(token:string,id:string){const r=await fetch(`${API}/auth/sessions/${id}/revoke`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new UserFacingError(await serverDetail(r,'Révocation impossible'))}
export async function setupStatus(){return json<SetupStatus>(await fetch(`${API}/setup/status`,{cache:'no-store'}),'Statut indisponible')}
export async function createFirstManager(body:{full_name:string;email:string;password:string;setup_token?:string}){return json<{status:string;email:string}>(await fetch(`${API}/setup/first-manager`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),'Création impossible')}
export async function documentStorageStatus(token:string){return json<{available:boolean}>(await fetch(`${API}/documents/storage/status`,{headers:auth(token)}),'Stockage indisponible')}
export async function uploadSchoolLogo(token:string,file:File){return json<{sha256:string}>(await fetch(`${API}/documents/branding/logo`,{method:'PUT',headers:{'Authorization':`Bearer ${token}`,'Content-Type':file.type||'application/octet-stream'},body:file}),'Logo refusé')}
export async function schoolLogoBlob(token:string):Promise<Blob|null>{const r=await fetch(`${API}/documents/branding/logo`,{headers:{'Authorization':`Bearer ${token}`}});if(r.status===404)return null;if(!r.ok)throw new UserFacingError(friendlyHttpMessage(r.status));return namedBlob(r)}
export async function documentHistory(token:string,offset=0,scope:'mine'|'school'='school'){return json<{items:ArchivedDocument[];has_more:boolean;offset:number;limit:number;storage_available:boolean;restricted?:string}>(await fetch(`${API}/documents/history${qp({offset,limit:50,scope})}`,{headers:auth(token)}),'Historique indisponible')}
export async function documentLink(token:string,id:string){return json<{url:string;expires_at:number}>(await fetch(`${API}/documents/history/${id}/link`,{method:'POST',headers:mutationHeaders(token)}),'Lien indisponible')}
// Quand et comment chaque mois a été payé (propriétaire, 30/11/2026) : reçu de caisse, reprise, retenue, hors caisse.
export type AccountSettlement={date:string|null;proof:string|null;amount:string;kind:'CAISSE'|'REPRISE'|'HORS_CAISSE'|'RETENUE';payment_id:string|null;cancelled:boolean;ledger_id?:string};
export type StudentAccount={class_copy?:true;class_copy_currencies?:string[];student:{id:string;matricule:string;last_name:string;middle_name?:string|null;first_name:string;class_label:string;section_label?:string|null;year_label:string};summary:Array<{currency:string;net_expected:string;paid:string;balance:string;recovery_rate:number}>;charges:Array<{id:string;fee_name:string;label:string;currency:string;net_amount:string;paid:string;balance:string;due_date?:string|null;settlements?:AccountSettlement[]}>;payments:Array<{payment_id:string;receipt_no:string;paid_at:string;mode:string;amount:string;currency:string;status:'VALIDE'|'ANNULE'|'REMBOURSE'}>};
/** Desktop student_account (relevé du compte élève): fees of the current enrollment and every payment. */
export async function getStudentAccount(token:string,studentId:string):Promise<StudentAccount>{const r=await fetch(`${API}/finance/reports/students/${studentId}/account`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Situation financière indisponible'));return r.json()}
export async function studentAccountPdf(token:string,studentId:string):Promise<Blob>{const r=await fetch(`${API}/finance/reports/students/${studentId}/account.pdf`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Relevé indisponible'));return namedBlob(r)}
const localReceiptPdfs = new WeakSet<Blob>();
export const isLocalReceiptPdf = (pdf: Blob) => localReceiptPdfs.has(pdf);

export function receiptOfflinePath(paymentId: string, format?: ReceiptFormat): string {
  return `/finance/checkout/receipts/${paymentId}/offline-copy${format ? qp({format}) : ''}`;
}

async function receiptPdfWithLocalCopy(url: string, init: RequestInit, token: string, paymentId?: string, format?: ReceiptFormat): Promise<Blob> {
  let response: Response | undefined;
  try { response = await fetch(url, init); }
  catch (error) {
    if (!paymentId || (error instanceof UserFacingError && !['OFFLINE_READ_ONLY', 'SESSION_RESTORING'].includes(error.code))) throw error;
  }
  if (response?.ok) return namedBlob(response);
  if (response && (!paymentId || response.status < 500)) throw new UserFacingError(await serverDetail(response, 'Reçu indisponible'));
  if (!paymentId) throw new UserFacingError('Reçu indisponible');
  return localReceiptCopy(token, paymentId, format);
}
/** The device's own copy of one receipt (prepared in advance by school_sync), for printing without network. */
async function localReceiptCopy(token: string, paymentId: string, format?: ReceiptFormat): Promise<Blob> {
  const copy = await fetch(`${API}${receiptOfflinePath(paymentId, format)}`, {headers: auth(token)});
  if (!copy.ok) throw new UserFacingError(await serverDetail(copy, 'Copie locale du reçu indisponible'));
  const {pdf} = await copy.json() as {pdf?: string};
  if (!pdf) throw new UserFacingError('Copie locale du reçu indisponible');
  const blob = new Blob([Uint8Array.from(atob(pdf), value => value.charCodeAt(0))], {type: 'application/pdf'});
  localReceiptPdfs.add(blob);
  return blob;
}

export async function printReceipt(token: string, paymentId: string, format?: ReceiptFormat): Promise<Blob> {
  return receiptPdfWithLocalCopy(`${API}/finance/checkout/receipts/${paymentId}/print${format ? qp({format}) : ''}`,
    {method: 'POST', headers: mutationHeaders(token)}, token, paymentId, format);
}
export async function printBasketReceipts(token:string,basketId:string,format?:ReceiptFormat):Promise<Blob>{const r=await fetch(`${API}/finance/checkout/family-baskets/${basketId}/receipts/print${format?qp({format}):''}`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new UserFacingError(await serverDetail(r,'Impression impossible'));return namedBlob(r)}
export type ReceiptQueueStatus='PENDING'|'SUBMITTED'|'PRINTED'|'FAILED';
export type ReceiptQueueItem={payment_id:string;status:ReceiptQueueStatus;queued_at:string;printed_at:string|null;failed_at:string|null;failure_reason:string|null;attempts:number;receipt_number:string;amount:string;currency:string;actor_user_id:string;student:string};
export type ReceiptQueueData={counts:Record<ReceiptQueueStatus,number>;items:ReceiptQueueItem[];has_more:boolean;older_pending?:number};
/** Owner 2026-12-01: the receipts of previous days still « À imprimer » move to « Envoyés » in one tap (audited). */
export async function receiptQueueClearOlder(token:string){return json<{moved:number}>(await fetch(`${API}/finance/checkout/receipt-queue/clear-older`,{method:'POST',headers:mutationHeaders(token)}),'Classement des reçus impossible')}
export async function receiptQueue(token:string,status:ReceiptQueueStatus|'ALL'='PENDING',q='',offset=0):Promise<ReceiptQueueData>{return json<ReceiptQueueData>(await fetch(`${API}/finance/checkout/receipt-queue${qp({status,limit:50,q,offset})}`,{headers:auth(token)}),'File des reçus indisponible')}
export async function receiptQueueStatus(token:string,id:string,status:'PENDING'|'PRINTED'|'FAILED',reason?:string){return json<{payment_id:string;status:string}>(await fetch(`${API}/finance/checkout/receipt-queue/${id}/status`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({status,reason})}),'Mise à jour du reçu impossible')}
export async function receiptQueueBatchStatus(token:string,ids:string[],status:'SUBMITTED'|'PRINTED'){
 const response=await fetch(`${API}/finance/checkout/receipt-queue/status`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({payment_ids:ids,status})});
 return json<{items:{payment_id:string;status:ReceiptQueueStatus}[]}>(response,'Mise à jour des reçus impossible');
}
export async function receiptQueuePdf(token: string, ids: string[], format?: ReceiptFormat): Promise<Blob> {
  const url = `${API}/finance/checkout/receipt-queue/pdf${format ? qp({format}) : ''}`;
  const init = () => ({method: 'POST', headers: mutationHeaders(token), body: JSON.stringify({payment_ids: ids})});
  if (ids.length === 1) return receiptPdfWithLocalCopy(url, init(), token, ids[0], format);
  // Owner, 11/12/2026 (screenshot: « Hors connexion : cette action demande le réseau » in « File des reçus »): several
  // receipts printed without network — the device's own copy of each receipt, put together into one document.
  try { const r = await fetch(url, init()); if (r.ok) return namedBlob(r); if (r.status < 500) throw new UserFacingError(await serverDetail(r, 'Reçus indisponibles')); }
  catch (error) { if (error instanceof UserFacingError && !['OFFLINE_READ_ONLY', 'SESSION_RESTORING'].includes(error.code)) throw error; }
  const {PDFDocument} = await import('pdf-lib');
  const out = await PDFDocument.create(); let missing = 0;
  for (const id of ids) {
    try {
      const one = await localReceiptCopy(token, id, format);
      const doc = await PDFDocument.load(await one.arrayBuffer());
      for (const page of await out.copyPages(doc, doc.getPageIndices())) out.addPage(page);
    } catch { missing++; }
  }
  if (!out.getPageCount()) throw new UserFacingError('Aucun de ces reçus n’est encore copié sur cet appareil : ouvrez-les une fois avec le réseau.');
  const blob = new Blob([new Uint8Array(await out.save())], {type: 'application/pdf'});
  localReceiptPdfs.add(blob);
  if (missing) reportTechnical(new Error(`${missing} reçu(s) sans copie locale`), 'receipt-queue-offline');
  return blob;
}
export async function getPrintSettings(token:string){return json<PrintSettings>(await fetch(`${API}/finance/checkout/print-settings`,{headers:auth(token)}),'Réglages indisponibles')}
export async function putPrintSettings(token:string,body:{receipt_policy:PrintSettings['receipt_policy'];receipt_format:PrintSettings['receipt_format'];receipt_prefix:string;receipt_copies:number;report_prefix?:string}){return json<PrintSettings>(await fetch(`${API}/finance/checkout/print-settings`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Enregistrement impossible')}
export async function familyCollect(token:string,body:{family_id:string;lines:BasketLineInput[];mode:string;reference:string|null},key:string){return json<BasketResult>(await fetch(`${API}/finance/checkout/family-collect`,{method:'POST',headers:{...auth(token),'Idempotency-Key':key},body:JSON.stringify(body)}),'Encaissement du panier refusé')}

// ---- Atelier Pro: platform team governance (N1) ----
export type PlatformMe={user:{id:string;email:string;full_name:string};roles:{code:string;label:string;kind:string}[];permissions:string[];menu:{key:string;label:string;capability:string}[];active_managers?:number|null;recommended_managers?:number;avatar_version?:string|null};
export type PlatformCapability={code:string;label:string;group_name:string;risk:string;reserved:boolean;reserved_reason:string|null;held:boolean;delegable:boolean};
export type PlatformRole={id:string;code:string;label:string;description:string;kind:'PLATFORM_STANDARD'|'PLATFORM_CUSTOM';status:'DRAFT'|'OWNER_APPROVED'|'ACTIVE'|'ARCHIVED';version:number;updated_at:string;archived_at:string|null;capabilities:string[];active_users:number};
export type PlatformTeamUser={id:string;email:string;full_name:string;account_active:boolean;platform_status:'ACTIVE'|'SUSPENDED';roles:string[];last_activity:string|null;open_sessions:number;created_at:string;is_me:boolean;mfa_enrolled?:boolean};
export type PlatformTeamUserDetail=Omit<PlatformTeamUser,'roles'|'last_activity'|'open_sessions'>&{status_reason:string|null;status_changed_at:string|null;roles:{code:string;label:string;kind:string;status:string;active:boolean;created_at:string;reason:string|null}[];effective_permissions:string[];sessions:{id:string;label:string|null;created_at:string;last_seen_at:string}[];audit:{occurred_at:string;action:string;reason:string|null;actor:string|null}[];mfa?:{enrolled:boolean;confirmed_at:string|null;recovery_codes_remaining:number}};
const T=`${API}/platform/team`;
async function teamPost<R=any>(token:string,path:string,body:unknown,fallback:string):Promise<R>{return json<R>(await fetch(`${T}${path}`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),fallback)}
export async function platformMe(token:string){return json<PlatformMe>(await fetch(`${T}/me`,{headers:auth(token)}),'Profil plateforme indisponible')}
export async function teamCapabilities(token:string){return json<{items:PlatformCapability[]}>(await fetch(`${T}/capabilities`,{headers:auth(token)}),'Capacités indisponibles')}
export async function teamRoles(token:string){return json<{items:PlatformRole[]}>(await fetch(`${T}/roles`,{headers:auth(token)}),'Rôles indisponibles')}
export async function teamUsers(token:string,q=''){return json<{items:PlatformTeamUser[]}>(await fetch(`${T}/users${qp({q:q||undefined})}`,{headers:auth(token)}),'Équipe indisponible')}
export async function teamUser(token:string,id:string){return json<PlatformTeamUserDetail>(await fetch(`${T}/users/${id}`,{headers:auth(token)}),'Compte indisponible')}
export async function teamCreateRole(token:string,input:{code:string;label:string;description:string;capabilities:string[]}){return teamPost(token,'/roles',input,'Création du rôle impossible')}
export async function teamUpdateRole(token:string,id:string,input:{label:string;description:string;capabilities:string[];version:number}){return json<any>(await fetch(`${T}/roles/${id}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)}),'Modification du rôle impossible')}
export async function teamRoleStatus(token:string,id:string,action:'activate'|'archive',reason:string){return teamPost(token,`/roles/${id}/${action}`,{reason},'Changement de statut impossible')}
export async function teamCloneRole(token:string,id:string,input:{code:string;label:string}){return teamPost(token,`/roles/${id}/clone`,input,'Clonage impossible')}
export async function teamCreateUser(token:string,input:{email:string;full_name:string;password:string;role_codes:string[];reason:string}){return teamPost(token,'/users',input,'Création du compte impossible')}
export async function teamAssignRole(token:string,id:string,role_code:string,reason:string){return teamPost(token,`/users/${id}/roles`,{role_code,reason},'Attribution impossible')}
export async function teamRevokeRole(token:string,id:string,role_code:string,reason:string){return teamPost(token,`/users/${id}/roles/${encodeURIComponent(role_code)}/revoke`,{reason},'Retrait impossible')}
export async function teamUserStatus(token:string,id:string,action:'suspend'|'reactivate',reason:string){return teamPost(token,`/users/${id}/${action}`,{reason},'Changement de statut impossible')}
export async function teamRevokeSessions(token:string,id:string,reason:string,sessionId?:string){return teamPost(token,sessionId?`/users/${id}/sessions/${sessionId}/revoke`:`/users/${id}/sessions/revoke-all`,{reason},'Déconnexion impossible')}
export async function teamResetPassword(token:string,id:string,new_password:string,reason:string){return teamPost(token,`/users/${id}/password-reset`,{new_password,reason},'Réinitialisation impossible')}
export async function teamResetMfa(token:string,id:string,reason:string,new_password?:string){return teamPost(token,`/users/${id}/mfa-reset`,{reason,...(new_password?{new_password}:{})},'Réinitialisation de la validation en deux étapes impossible')}

export type HealthComponent={key:string;label:string;state:'OK'|'DEGRADED'|'DOWN'|'NOT_CONFIGURED';detail:string;measured_ms?:number|null;age_seconds?:number|null;value?:number|null};
export type SystemHealth={checked_at:string;overall:'OK'|'DEGRADED'|'DOWN';components:HealthComponent[];figures:{schools_active?:number;sessions_open?:number}};
export async function systemHealth(token:string){return json<SystemHealth>(await fetch(`${API}/platform/system/health`,{headers:auth(token),cache:'no-store'}),'Santé du système indisponible')}

export type AuditFilters={q:string;action:string;scope:string;school:string;actor:string;result:string;date_from:string;date_to:string};
export type AuditRow={id:string;occurred_at:string;school_id:string|null;school_code:string|null;school_name:string|null;actor_user_id:string|null;actor:string|null;action:string;entity_type:string;entity_id:string|null;source:string;result:string;reason:string|null;correlation_id:string|null;has_changes:boolean};
function auditQuery(f:AuditFilters,extra:Record<string,string|undefined>={}){return qp({...Object.fromEntries(Object.entries(f).map(([k,v])=>[k,v||undefined])),...extra})}
// School journal (audit_events of the school): read only, keyset pagination; filters need audit.school.filter.
export type SchoolJournalRow={id:string;occurred_at:string;actor_user_id?:string|null;actor_name?:string|null;action:string;entity_type:string;entity_id?:string|null;source?:string|null;result?:string|null;reason?:string|null};
export async function schoolJournal(token:string,f:{entity_types?:string[];date_from?:string},cursor:{occurred_at:string;id:string}|null):Promise<{items:SchoolJournalRow[];has_more:boolean;next_cursor:{occurred_at:string;id:string}|null}>{
  const q=new URLSearchParams({limit:'50'});(f.entity_types??[]).forEach(t=>q.append('entity_types',t));if(f.date_from)q.set('date_from',f.date_from);
  if(cursor){q.set('cursor_at',cursor.occurred_at);q.set('cursor_id',cursor.id)}
  const r=await fetch(`${API}/audit/events?${q}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Journal indisponible'));return r.json()}
export async function schoolJournalEntity(token:string,type:string,id:string):Promise<{items:any[]}>{const r=await fetch(`${API}/audit/entities/${encodeURIComponent(type)}/${id}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Historique indisponible'));return r.json()}
export async function auditLog(token:string,f:AuditFilters,cursor:{at:string;id:string}|null){return json<{items:AuditRow[];has_more:boolean;actions:string[];next_cursor:{at:string;id:string}|null}>(await fetch(`${API}/platform/audit-log${auditQuery(f,{limit:'50',cursor_at:cursor?.at,cursor_id:cursor?.id})}`,{headers:auth(token)}),'Audit indisponible')}
export async function auditEvent(token:string,id:string){return json<any>(await fetch(`${API}/platform/audit-log/${id}`,{headers:auth(token)}),'Événement indisponible')}
export async function auditExport(token:string,f:AuditFilters){const r=await fetch(`${API}/platform/audit-log/export.csv${auditQuery(f)}`,{headers:auth(token)});if(!r.ok)throw new UserFacingError(await serverDetail(r,'Export impossible'));return namedBlob(r)}

// ---- Notification center & campaigns (N1) ----
export type InboxScope='school'|'platform';
export type InboxItem={id:string;category:string;severity:'INFO'|'WARNING'|'CRITICAL';title:string;body:string;link_path:string|null;created_at:string;read_at:string|null;expires_at:string|null};
function inboxBase(scope:InboxScope){return scope==='platform'?`${API}/platform/inbox`:`${API}/notifications/inbox`}
export async function inboxList(token:string,scope:InboxScope,o:{status:string;severity:string;cursor:{at:string;id:string}|null;limit?:number}){return json<{items:InboxItem[];unread:number;next_cursor:{at:string;id:string}|null}>(await fetch(`${inboxBase(scope)}${qp({status:o.status==='all'?undefined:o.status,severity:o.severity||undefined,limit:o.limit??30,cursor_at:o.cursor?.at,cursor_id:o.cursor?.id})}`,{headers:auth(token),cache:'no-store'}),'Notifications indisponibles')}
export async function inboxRead(token:string,scope:InboxScope,id:string){if(scope==='platform')return json<any>(await fetch(`${API}/platform/inbox/${id}/read`,{method:'POST',headers:mutationHeaders(token)}),'Action impossible');return dismissNotification(token,id)}
export async function inboxReadAll(token:string,scope:InboxScope){return json<{marked_read:number}>(await fetch(`${inboxBase(scope)}/read-all`,{method:'POST',headers:mutationHeaders(token)}),'Action impossible')}
export type CampaignTarget={type:'ALL_ACTIVE_SCHOOLS'|'SCHOOLS'|'SCHOOL_ROLE'|'SCHOOL_USER'|'PLATFORM_ALL'|'PLATFORM_ROLE'|'PLATFORM_USER';school_ids:string[];role_code:string|null;user_id:string|null};
export type Campaign={id:string;title:string;severity:string;target_scope:string;target_json:any;link_path:string|null;expires_at:string|null;created_at:string;recipient_count:number;read_count:number;author:string|null;target_school_code:string|null};
export async function campaignList(token:string,offset=0){return json<{items:Campaign[];has_more:boolean}>(await fetch(`${API}/platform/notification-campaigns${qp({offset,limit:30})}`,{headers:auth(token)}),'Notifications indisponibles')}
export async function campaignSend(token:string,key:string,input:{title:string;body:string;severity:string;target:CampaignTarget;link_path:string|null;expires_at:string|null}){return json<{id:string;recipient_count:number;push?:{provider:string;devices:number;accepted:number}}>(await fetch(`${API}/platform/notification-campaigns`,{method:'POST',headers:{...auth(token),'Idempotency-Key':key},body:JSON.stringify(input)}),'Envoi impossible')}

export async function createSchoolFull(token:string,key:string,input:{name:string;code:string;email:string|null;phone:string|null;address:string|null;city:string|null;province:string|null}){return json<School&{address?:string|null;city?:string|null;province?:string|null}>(await fetch(`${API}/platform/schools`,{method:'POST',headers:{...auth(token),'Idempotency-Key':key},body:JSON.stringify(input)}),'Création de l’école impossible')}
// Parity lot L6 — plans de paiement anticipé (Desktop app/db/anticipation.py). Plan anticipé ≠ fonds anticipé.
export type AnticipationPlan={id:string;academic_year_id:string;name:string;scope_type:'SCHOOL'|'SECTION'|'OPTION_GROUP'|'ACADEMIC_CLASS'|'CLASS';scope_ref:string;scope_refs?:string[]|null;fee_type_id:string;fee_code?:string;fee_label?:string;target_months:string[];contribution_months:string[];participation_mode:'OPTIONAL'|'MANDATORY';allocation_strategy:string;effective_from:string;active:boolean;version:number;memberships?:number};
export async function getAnticipationPlans(token:string,yearId:string):Promise<AnticipationPlan[]>{const r=await fetch(`${API}/settings/anticipation-plans?year_id=${encodeURIComponent(yearId)}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Plans anticipés indisponibles'));return r.json()}
export async function putAnticipationPlan(token:string,input:{academic_year_id:string;plan_id?:string|null;name:string;fee_type_id:string;target_months:string[];contribution_months:string[];participation_mode:string;scope_type:string;scope_ref:string|null;scope_refs?:string[]|null;effective_from:string;active:boolean}):Promise<AnticipationPlan>{const r=await fetch(`${API}/settings/anticipation-plans`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Plan anticipé impossible à enregistrer'));return r.json()}
export async function setAnticipationPlanActive(token:string,id:string,active:boolean):Promise<AnticipationPlan>{const r=await fetch(`${API}/settings/anticipation-plans/${id}/active`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({active})});if(!r.ok)throw new Error(await errorDetail(r,'Plan anticipé impossible à modifier'));return r.json()}
export type PlanTargetRow={charge_id:string;month:string;label:string;currency:string;balance:string};
export type PlanMembership={id:string;status:'ENROLLED'|'DECLINED'|'PAUSED'|'COMPLETED';snapshot_target_amount:string;currency:string};
export type ApplicablePlan=AnticipationPlan&{membership:PlanMembership|null;installments:{contribution_month:string;planned_amount:string}[];target_rows:PlanTargetRow[];remaining_target:string};
export type PlanPreview=ApplicablePlan&{plan:AnticipationPlan;current_month:string;current_due:string;currency:string;participation_required:boolean;suggested_extra:string;suggested_extra_if_joined:string;suggested_total:string;contribution_month_allowed:boolean};
export async function checkoutPlans(token:string,enrollmentId:string):Promise<{items:ApplicablePlan[]}>{const r=await fetch(`${API}/finance/checkout/anticipation-plans/${enrollmentId}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Plans anticipés indisponibles'));return r.json()}
export async function checkoutPlanMembership(token:string,planId:string,body:{enrollment_id:string;status:'ENROLLED'|'DECLINED'|'PAUSED';notes?:string|null}):Promise<PlanMembership>{const r=await fetch(`${API}/finance/checkout/anticipation-plans/${planId}/membership`,{method:'POST',headers:mutationHeaders(token,{'Content-Type':'application/json'}),body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Décision de participation refusée'));return r.json()}
export async function checkoutPlanPreview(token:string,planId:string,enrollmentId:string,month:string):Promise<PlanPreview>{const r=await fetch(`${API}/finance/checkout/anticipation-plans/${planId}/preview?enrollment_id=${enrollmentId}&month=${month}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Aperçu du plan indisponible'));return r.json()}
export async function checkoutCollectPlan(token:string,body:{enrollment_id:string;plan_id:string;contribution_month:string;amount:string;currency:string;mode?:string;reference?:string|null},key:string):Promise<{id:string;receipt_number:string;amount:string;currency:string;allocations:{label:string;month:string;amount:string;target:boolean}[]}>{const r=await fetch(`${API}/finance/checkout/collect-plan`,{method:'POST',headers:{...auth(token),'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Encaissement selon le plan refusé'));return r.json()}
// N3-B — payment / cash-desk integrity (Desktop reverse_payment, record_expense, close / reopen_cash_day, daily report).
export type FeeLine={currency:string;fee:string;entries:string;outflows:string;balance:string};
export type SchoolCashDay={by_fee?:FeeLine[];day:string;status:'OPEN'|'CLOSED';closed:boolean;closed_at?:string|null;reopened_at?:string|null;reopen_reason?:string|null;open_sessions:number;sessions:number;totals:{currency:string;entries:string;outflows:string;net:string}[];details:{source:string;label:string;direction:string;currency:string;amount:string}[];operations?:{created_at:string;direction:string;source:string;amount:string;currency:string;reference:string;reason?:string|null;user_name?:string|null;payment_id?:string|null;reversed?:boolean}[];closure_snapshots:{currency:string;entries:string;outflows:string;net:string;closed_at:string;closed_by_name?:string|null}[]};
export async function cashExpense(token:string,body:{category:string;amount:string;currency:string;reason:string;reference?:string|null;fee_type_id?:string|null}){const r=await fetch(`${API}/finance/cash/expenses`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Dépense refusée'));return r.json()}
/** 12/12/2026 — « Corriger l'élève d'un paiement »: same date, same cash session, same amount (the day's totals do not move). Online only. */
export async function reassignPayment(token:string,paymentId:string,body:{to_enrollment_id:string;charge_ids:string[];reason:string}){
  return json<{old_receipt:string;new_receipt:string;new_payment_id:string;amount:string;currency:string;business_date:string}>(await fetch(`${API}/finance/cash/payments/${encodeURIComponent(paymentId)}/reassign`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Correction refusée')}
export async function reversePayment(token:string,paymentId:string,body:{reversal_type:'ANNULATION'|'REMBOURSEMENT';reason:string}){const r=await fetch(`${API}/finance/cash/payments/${paymentId}/reverse`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Contre-opération refusée'));return r.json()}
export async function schoolCashDay(token:string,day?:string):Promise<SchoolCashDay>{const r=await fetch(`${API}/finance/cash/day${qp({day})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Journée de caisse indisponible'));return r.json()}
export async function closeSchoolCashDay(token:string):Promise<SchoolCashDay>{const r=await fetch(`${API}/finance/cash/day/close`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new Error(await errorDetail(r,'Clôture de la journée refusée'));return r.json()}
export async function reopenSchoolCashDay(token:string,reason:string):Promise<SchoolCashDay>{const r=await fetch(`${API}/finance/cash/day/reopen`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Réouverture refusée'));return r.json()}
export type GeneratedReport={id:string;report_no:number;report_label:string;profile_code:string;period_type:string;start_date:string;end_date:string;generated_at:string};
export async function generatedReports(token:string):Promise<GeneratedReport[]>{const r=await fetch(`${API}/finance/reports/generated`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Registre des rapports indisponible'));return (await r.json()).items}
export async function cashDayPdf(token:string,kind:'journal'|'report',day?:string,preview=false):Promise<Blob>{const r=await fetch(`${API}/finance/cash/day/${kind}.pdf${qp({day,preview:kind==='report'&&preview?'true':undefined})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Document indisponible'));return namedBlob(r)}
// N3-C — financial decisions (Desktop financial_decisions.py).
export type DecisionInput={enrollment_id:string;decision_type:string;scope_type:string;scope_ref?:string|null;value_type:'PERCENT'|'FIXED';amount:string;currency:'CDF'|'USD';priority:number;cumulative:boolean;period_start?:string|null;period_end?:string|null;effective_date?:string|null;effective_to?:string|null;reason:string;reference?:string|null};
export type GroupDecisionResult={effective_date:string;children:number;created:number;items:{enrollment_id:string;student:string;class_label:string;fee_code:string;fee_label:string;status:'NEW'|'ALREADY'}[]};
export async function groupDecision(token:string,body:{fee_codes:string[];value_type:'PERCENT';amount:string;effective_date:string|null;reason:string;decision_type:string;execute:boolean}):Promise<GroupDecisionResult>{const r=await fetch(`${API}/finance/controls/decisions/group`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Décision groupée impossible'));return r.json()}
export async function createDecision(token:string,body:DecisionInput){const r=await fetch(`${API}/finance/controls/decisions`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Décision refusée'));return r.json()}
export async function cancelDecision(token:string,id:string,reason:string){const r=await fetch(`${API}/finance/controls/decisions/${id}/cancel`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Annulation refusée'));return r.json()}
export type OperatorCharge={id:string;label:string;fee_code?:string|null;fee_label?:string|null;period_label?:string|null;currency:string;due_date?:string|null;gross:string;net:string;settled:string;remaining:string;status:'NEUTRALISEE'|'EXONEREE'|'SOLDEE'|'PARTIELLE'|'A_REGLER';decisions:{decision_kind:string;value_type:string;value_amount:string;applied_amount:string;priority:number;reason:string}[];responsibility?:{responsibility_type:string;planned_amount:string;responsible_name?:string|null}|null};
export async function studentFinanceView(token:string,studentId:string):Promise<{student:any;charges:OperatorCharge[];events:any[];summary:Record<string,{net:string;settled:string;remaining:string}>}>{const r=await fetch(`${API}/finance/controls/students/${studentId}/view`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Situation financière indisponible'));return r.json()}
export async function setChargeResponsibility(token:string,chargeId:string,body:{responsibility_type:string;planned_amount:string;responsible_name?:string|null;reference?:string|null;reason:string}){const r=await fetch(`${API}/finance/controls/charges/${chargeId}/responsibility`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Responsabilité refusée'));return r.json()}
// N3-D — fonds anticipés (Desktop operations.py:290-470). Distinct from the payment plans.
export type AdvanceFund={id:string;enrollment_id:string;amount:string;currency:'CDF'|'USD';mode:string;reference?:string|null;origin_type:'PAYMENT_ADVANCE'|'DECISION_CREDIT';receipt_number?:string|null;received_at:string;allocated_amount:string;available_amount:string;status:'ACTIF'|'EPUISE'|'ANNULE'|'REMBOURSE';last_name?:string;first_name?:string;class_label?:string};
export async function advanceFunds(token:string,enrollmentId:string):Promise<{items:AdvanceFund[]}>{const r=await fetch(`${API}/finance/checkout/advance-funds${qp({enrollment_id:enrollmentId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Fonds anticipés indisponibles'));return r.json()}
export async function receiveAdvanceFund(token:string,body:{enrollment_id:string;amount:string;currency:string;mode:string;reference?:string|null}):Promise<AdvanceFund>{const r=await fetch(`${API}/finance/checkout/advance-funds`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Fonds anticipé refusé'));return r.json()}
export async function allocateAdvanceFund(token:string,id:string,amount?:string|null){const r=await fetch(`${API}/finance/checkout/advance-funds/${id}/allocate`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({amount:amount||null})});if(!r.ok)throw new Error(await errorDetail(r,'Imputation refusée'));return r.json()}
export async function closeAdvanceFund(token:string,id:string,body:{reversal_type:'ANNULATION'|'REMBOURSEMENT';reason:string}){const r=await fetch(`${API}/finance/checkout/advance-funds/${id}/close`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)});if(!r.ok)throw new Error(await errorDetail(r,'Contre-opération refusée'));return r.json()}
export async function advanceFundReceipt(token:string,id:string):Promise<Blob>{const r=await fetch(`${API}/finance/checkout/advance-funds/${id}/receipt.pdf`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Reçu indisponible'));return namedBlob(r)}
// N3-E — guidance (Desktop recommended_checkout, fee bundles).
export async function checkoutRecommended(token:string,enrollmentId:string):Promise<{ready:boolean;kind?:string;label?:string;currency?:string;reason?:string;allocations:{charge_id:string;amount:string}[];total:string}>{const r=await fetch(`${API}/finance/checkout/recommended/${enrollmentId}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Action conseillée indisponible'));return r.json()}
export async function checkoutFeeBundle(token:string,enrollmentId:string,codes='JOURNAL_CLASSE,ECUSSON'):Promise<{items:{id:string;label:string;currency:string;balance:string}[];totals:Record<string,string>;ready:boolean;fee_codes:string[]}>{const r=await fetch(`${API}/finance/checkout/fee-bundle/${enrollmentId}${qp({codes})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Lot indisponible'));return r.json()}

// ---------------------------------------------------------------- profile photo (platform account, lot UX 2026-10)
// School accounts have their photo too (owner request 2026-11-06): same storage, the account's own photo only.
export async function schoolAvatarVersion(token:string):Promise<string|null>{const r=await fetch(`${API}/auth/school/avatar/version`,{headers:{'Authorization':`Bearer ${token}`}});if(!r.ok)return null;return (await r.json()).avatar_version??null}
export async function schoolAvatarBlob(token:string):Promise<Blob|null>{const r=await fetch(`${API}/auth/school/avatar`,{headers:{'Authorization':`Bearer ${token}`}});if(!r.ok)return null;return namedBlob(r)}
export async function uploadSchoolAvatar(token:string,file:Blob):Promise<{version:string}>{const r=await fetch(`${API}/auth/school/avatar`,{method:'PUT',headers:{'Authorization':`Bearer ${token}`,'Content-Type':file.type||'application/octet-stream'},body:file});if(!r.ok)throw new Error(await errorDetail(r,'Photo non enregistrée'));return r.json()}
export async function deleteSchoolAvatar(token:string):Promise<void>{const r=await fetch(`${API}/auth/school/avatar`,{method:'DELETE',headers:{'Authorization':`Bearer ${token}`}});if(!r.ok)throw new Error(await errorDetail(r,'Photo non retirée'))}
export async function platformAvatarBlob(token:string):Promise<Blob|null>{const r=await fetch(`${API}/auth/platform/avatar`,{headers:{'Authorization':`Bearer ${token}`}});if(r.status===404)return null;if(!r.ok)throw new Error(await errorDetail(r,'Photo indisponible'));return namedBlob(r)}
export async function uploadPlatformAvatar(token:string,file:Blob):Promise<{version:string}>{const r=await fetch(`${API}/auth/platform/avatar`,{method:'PUT',headers:{'Authorization':`Bearer ${token}`,'Content-Type':file.type||'application/octet-stream'},body:file});if(r.status===413||r.status===422){let d='';try{d=(await r.json()).detail}catch{/* non JSON */}throw new UserFacingError(typeof d==='string'&&d.length<200?d:'Photo refusée : choisissez une image JPEG, PNG ou WebP de moins de 5 Mo.')}if(!r.ok)throw new Error(await errorDetail(r,'Photo non enregistrée'));return r.json()}
export async function deletePlatformAvatar(token:string):Promise<void>{const r=await fetch(`${API}/auth/platform/avatar`,{method:'DELETE',headers:{'Authorization':`Bearer ${token}`}});if(!r.ok)throw new Error(await errorDetail(r,'Photo non retirée'))}
// Authoritative projection of the school space (owner decision 8, 2026-10-23): navigation, widgets and shortcuts are
// computed by the server from the effective capabilities; the browser never guesses from a role name.
export type AccessNav={key:string;label:string;icon:string};
export type AccessWidget={id:string;title:string;module:string;priority:number;breakdowns?:('section'|'class'|'option')[]};
export type AccessAction={id:string;label:string;module:string};
export type AccessMe={membership_id:string;school_id:string;role_label:string;permissions:string[];scoped:{capability:string;type:string;value:string}[];
  roles:{id:string;code:string;label:string;kind:string;standard:boolean;adjusted:boolean;scopes:{type:string;value:string|null}[]}[];
  navigation:AccessNav[];widgets:AccessWidget[];actions:AccessAction[];
  /** V2 lot 0: modules of the school (« ACADEMIC » = pédagogie, sold apart). Older servers do not send it. */
  modules?:string[];
  /** 2026-12-25: the work of the day, in the phone's bottom bar first, the rest in the menu. Older servers do not send it. */
  daily_tasks?:import('./pedagogy_nav').DailyTask[];
  /** 2026-12-23: false = the school does not have the finance module. */
  finance_module?:boolean};
export async function getAccessMe(token:string):Promise<AccessMe>{const r=await fetch(`${API}/access/me`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Espace indisponible'));return r.json()}
export async function getAccessDashboard(token:string):Promise<Record<string,any>>{const r=await fetch(`${API}/access/dashboard`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Tableau de bord indisponible'));return r.json()}

// Settings parity pass 3 (2026-10-24): document signatory, numbering, school data copy, diagnostic.
export type DocumentSettings={signatory_name:string|null;signatory_title:string|null;show_school_logo:boolean;version:number};
export async function getDocumentSettings(token:string){return json<DocumentSettings>(await fetch(`${API}/settings/document-settings`,{headers:auth(token)}),'Réglages des documents indisponibles')}
export async function putDocumentSettings(token:string,body:{signatory_name:string|null;signatory_title:string|null;show_school_logo:boolean}){return json<DocumentSettings>(await fetch(`${API}/settings/document-settings`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Réglages des documents impossibles à enregistrer')}
export type Numbering={student:string;family:string;receipt:string};
export async function getNumbering(token:string){return json<Numbering>(await fetch(`${API}/settings/numbering`,{headers:auth(token)}),'Numérotation indisponible')}
export type PlatformBackup={state:string;detail:string;finished_at?:string|null;restore_verified:boolean;offsite:boolean};
export type BackupStatus={platform:PlatformBackup;last_school_copy:{created_at:string;new_json:{total_rows?:number;tables?:number;sha256?:string;ok?:boolean}}|null;restore:string};
export async function getBackupStatus(token:string){return json<BackupStatus>(await fetch(`${API}/settings/backups/status`,{headers:auth(token)}),'État des sauvegardes indisponible')}
export async function exportSchoolData(token:string):Promise<{blob:Blob;filename:string;sha256:string}>{const r=await fetch(`${API}/settings/backups/export`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new Error(await errorDetail(r,'Copie des données impossible'));
  const name=/filename="([^"]+)"/.exec(r.headers.get('Content-Disposition')??'')?.[1]??'sauvegarde_ecole.zip';return {blob:await r.blob(),filename:name,sha256:r.headers.get('X-Export-Sha256')??''}}
export type BackupTest={ok:boolean;problems:string[];tables:number;total_rows:number;skipped_tables:string[];size_bytes:number;sha256:string};
export async function testSchoolData(token:string){return json<BackupTest>(await fetch(`${API}/settings/backups/test`,{method:'POST',headers:mutationHeaders(token)}),'Test de la copie impossible')}
export type Diagnostic={generated_at:string;app_version:string;schema_version:string|null;database:string;school_code:string|null;academic_year:{label:string;status:string}|null;
  volumes:{key:string;label:string;count:number|null}[];readiness:{percent:number;items:{code:string;label:string;state:string}[]}|null;backup:PlatformBackup|null};
export async function getDiagnostic(token:string){return json<Diagnostic>(await fetch(`${API}/settings/diagnostics`,{headers:auth(token)}),'Diagnostic indisponible')}
export async function diagnosticReport(token:string):Promise<Blob>{const r=await fetch(`${API}/settings/diagnostics/report.txt`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Rapport de diagnostic indisponible'));return namedBlob(r)}

// School articles: price / threshold edit and traced stock movements (administrator finishing pass 2026-10-24).
export async function updateSettingsProduct(token:string,p:SettingsProduct,input:{label:string;currency:'CDF'|'USD';unit_price:string;stock_tracking:boolean;enabled:boolean;low_threshold?:string|null}):Promise<SettingsProduct>{const r=await fetch(`${API}/settings/products/${p.id}`,{method:'PUT',headers:mutationHeaders(token,{'If-Match':String(p.version)}),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Article impossible à modifier'));return r.json()}
export async function moveProductStock(token:string,productId:string,input:{movement_type:'RECEIPT'|'ADJUSTMENT';quantity:string;adjustment_direction?:'INCREASE'|'DECREASE'|null;reason:string;reference?:string|null}):Promise<{quantity:string;low_threshold:string}>{const r=await fetch(`${API}/settings/products/${productId}/stock`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Mouvement de stock refusé'));return r.json()}
export async function putEnrollmentWindow(token:string,yearId:string,input:{enrollment_start:string|null;enrollment_end:string|null}):Promise<{enrollment_start:string|null;enrollment_end:string|null}>{const r=await fetch(`${API}/settings/academic-years/${yearId}/enrollment-window`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Période d’inscription impossible à enregistrer'));return r.json()}


export async function getStructureSelector(token:string,capability:string,yearId?:string):Promise<{school_wide:boolean;sections:SchoolSection[];classes:SchoolClass[];options:SchoolOption[]}>{const r=await fetch(`${API}/settings/structure/selector${qp({capability,year_id:yearId})}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Périmètre indisponible'));return r.json();}

// Regrouper les frères et sœurs (owner, 2026-11-21): families with the same responsible and phone are proposed; the
// school confirms; children and guardians join the main family. No amount is changed.
export type MergeChild={id:string;full_name:string;matricule:string|null;class_label:string|null};
export type MergeFamily={id:string;code:string;display_name:string;phone:string|null;contact_status:string;children:MergeChild[]};
export type MergeGroup={guardian:string;phone:string;families:MergeFamily[];children:number};
export async function familyMergeSuggestions(token:string){return json<{groups:MergeGroup[];families:number;children:number}>(await fetch(`${API}/schooling/families/merge/suggestions`,{headers:auth(token)}),'Propositions de regroupement indisponibles')}
export async function mergeFamilies(token:string,body:{target_family_id:string;source_family_ids:string[];reason:string}){return json<{family_id:string;family_code:string;children_moved:{id:string}[];guardians_added:number}>(await fetch(`${API}/schooling/families/merge`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Regroupement refusé')}

// « Pris dans les frais de l'État… » (owner, 2026-11-22): the fees an expense may be taken from (cashier's own right).
export type ExpenseSource={id:string;code:string;label:string};
export async function cashExpenseSources(token:string):Promise<ExpenseSource[]>{return json<ExpenseSource[]>(await fetch(`${API}/finance/cash/expense-sources`,{headers:auth(token)}),'Types de frais indisponibles')}

// ---------------------------------------------------------------- V2 lot 1 — Pédagogie (module vendu à part, 2026-11-22)
export type RefOption={code:number;sigle:string;label:string;option_group:'GENERAL'|'GROUPE_1'|'GROUPE_2'};
export type RefClass={code:string;label:string;section_code:'MAT'|'PRI'|'SEC';option_code:number|null;cycle:'MATERNELLE'|'PRIMAIRE'|'EB'|'HUMANITE';
  structure:'TRIMESTRIEL'|'SEMESTRIEL';level_order:number;courses:number;has_programme:boolean};
export type Referential={version:{code:string;reference_year:string;published_on:string};sections:{code:string;label:string}[];
  groups:{code:string;label:string;options:RefOption[]}[];classes:RefClass[]};
export type MaxKey='max_p1'|'max_p2'|'max_ex1'|'max_p3'|'max_p4'|'max_ex2'|'max_p5'|'max_p6'|'max_ex3';
export type ProgrammeLine={sort_order:number;course_code:string;label:string;domain:string|null;subdomain:string|null;mandatory:boolean;
  has_exam:boolean;calculable:boolean}&Record<MaxKey,number>;
export type RefProgramme={version:string;class:{code:string;label:string;section_code:string;cycle:string;structure:string;option_code:number|null;
  sigle:string|null;option_label:string|null;option_group:string|null};lines:ProgrammeLine[];totals:Record<MaxKey,number>;columns:MaxKey[]};
export type ClassLink={class_id:string;code:string;label:string;level:string|null;section_code:string;section_label:string;option_code:string|null;
  option_label:string|null;link:{ref_class_code:string;label:string;linked_at:string;has_programme:boolean;version:number}|null;
  suggestion:{ref_class_code:string;label:string;has_programme:boolean}|null};
export type ClassLinks={version:string;can_manage:boolean;items:ClassLink[];
  summary:{classes:number;linked:number;to_confirm:number;without_suggestion:number;without_programme:number}};
export async function getReferential(token:string):Promise<Referential>{return json<Referential>(await fetch(`${API}/pedagogy/referential`,{headers:auth(token)}),'Référentiel indisponible')}
export async function getRefProgramme(token:string,code:string):Promise<RefProgramme>{return json<RefProgramme>(await fetch(`${API}/pedagogy/referential/classes/${encodeURIComponent(code)}`,{headers:auth(token)}),'Programme indisponible')}
export async function getClassLinks(token:string):Promise<ClassLinks>{return json<ClassLinks>(await fetch(`${API}/pedagogy/class-links`,{headers:auth(token)}),'Correspondances indisponibles')}
export async function linkClass(token:string,classId:string,refClassCode:string){return json<{changed:boolean}>(await fetch(`${API}/pedagogy/class-links/${classId}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify({ref_class_code:refClassCode})}),'Correspondance non enregistrée')}
export async function unlinkClass(token:string,classId:string){return json<{changed:boolean}>(await fetch(`${API}/pedagogy/class-links/${classId}`,{method:'DELETE',headers:mutationHeaders(token)}),'Correspondance non retirée')}
export async function acceptClassSuggestions(token:string){return json<{linked:number}>(await fetch(`${API}/pedagogy/class-links/accept-suggestions`,{method:'POST',headers:mutationHeaders(token)}),'Propositions non confirmées')}

// ---------------------------------------------------------------- V2 lot 2 — calendrier et programmes (2026-11-22)
export type Structure='TRIMESTRIEL'|'SEMESTRIEL';
export type CalPeriod={code:string;label:string;term:number;is_exam:boolean;starts_on:string;ends_on:string;days:number;
  entry_state:'DRAFT'|'UPCOMING'|'ONGOING'|'OPEN'|'CLOSED';entry_allowed:boolean;entry_closed_at:string|null};
export type CalGap={after:string;before:string;from:string;to:string;days:number};
export type PedCalendar={structure:Structure;label:string;saved:boolean;status:'DRAFT'|'VALIDATED';version:number;validated_at:string|null;periods:CalPeriod[];gaps:CalGap[];can_manage?:boolean};
export type PedCalendars={year:{id:string;label:string;start_date:string;end_date:string};can_manage:boolean;calendars:PedCalendar[]};
export async function getCalendars(token:string):Promise<PedCalendars>{return json<PedCalendars>(await fetch(`${API}/pedagogy/calendars`,{headers:auth(token)}),'Calendrier indisponible')}
export async function saveCalendar(token:string,structure:Structure,periods:{code:string;starts_on:string;ends_on:string}[],reason?:string){return json<PedCalendar>(await fetch(`${API}/pedagogy/calendars/${structure}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify({periods,reason:reason||null})}),'Calendrier non enregistré')}
export async function validateCalendar(token:string,structure:Structure){return json<PedCalendar>(await fetch(`${API}/pedagogy/calendars/${structure}/validate`,{method:'POST',headers:mutationHeaders(token)}),'Calendrier non validé')}
export async function setEntry(token:string,structure:Structure,code:string,close:boolean,reason?:string){return json<PedCalendar>(await fetch(`${API}/pedagogy/calendars/${structure}/periods/${code}/${close?'close':'reopen'}`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason:reason||null})}),close?'Saisie non clôturée':'Saisie non rouverte')}
export type ProgrammeRef={id:string;status:'DRAFT'|'VALIDATED';lines:number;validated_at:string|null};
export type ProgrammeItem={ref_class_code:string;label:string;structure:Structure;section_code:string;has_official:boolean;classes:string[];
  in_use:ProgrammeRef|null;draft:ProgrammeRef|null;can_manage:boolean};
export type ProgrammeList={year:{id:string;label:string};items:ProgrammeItem[];summary:{classes:number;in_use:number;drafts:number;adoptable:number;without_official:number}};
export type ProgLine=ProgrammeLine&{source:'OFFICIEL'|'ECOLE';term_points:number[];modified:boolean};
export type ProgrammeView={id:string;ref_class_code:string;label:string;structure:Structure;status:'DRAFT'|'VALIDATED'|'ARCHIVED';validated_at:string|null;national_model?:boolean;
  has_official:boolean;can_manage:boolean;lines:ProgLine[];totals:Record<MaxKey,number>;removed_official:{course_code:string;label:string}[];terms:number};
export async function getProgrammes(token:string):Promise<ProgrammeList>{return json<ProgrammeList>(await fetch(`${API}/pedagogy/programmes`,{headers:auth(token)}),'Programmes indisponibles')}
export async function adoptOfficialProgrammes(token:string,codes?:string[]){return json<{adopted:number}>(await fetch(`${API}/pedagogy/programmes/adopt-official`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({ref_class_codes:codes??null})}),'Programmes non adoptés')}
export async function openProgrammeDraft(token:string,refClassCode:string){return json<ProgrammeView>(await fetch(`${API}/pedagogy/programmes`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({ref_class_code:refClassCode})}),'Brouillon non ouvert')}
export async function getProgramme(token:string,id:string){return json<ProgrammeView>(await fetch(`${API}/pedagogy/programmes/${id}`,{headers:auth(token)}),'Programme indisponible')}
export async function saveProgrammeLine(token:string,id:string,course:string,body:{term_points:number[];has_exam:boolean;mandatory:boolean}){return json<ProgrammeView>(await fetch(`${API}/pedagogy/programmes/${id}/lines/${encodeURIComponent(course)}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Cours non enregistré')}
export async function removeProgrammeLine(token:string,id:string,course:string){return json<ProgrammeView>(await fetch(`${API}/pedagogy/programmes/${id}/lines/${encodeURIComponent(course)}`,{method:'DELETE',headers:mutationHeaders(token)}),'Cours non retiré')}
export async function moveProgrammeLine(token:string,id:string,course:string,direction:'up'|'down'){return json<ProgrammeView>(await fetch(`${API}/pedagogy/programmes/${id}/move`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({course_code:course,direction})}),'Ordre non modifié')}
export async function validateProgramme(token:string,id:string){return json<ProgrammeView>(await fetch(`${API}/pedagogy/programmes/${id}/validate`,{method:'POST',headers:mutationHeaders(token)}),'Programme non validé')}
export async function discardProgrammeDraft(token:string,id:string){return json<{discarded:boolean}>(await fetch(`${API}/pedagogy/programmes/${id}`,{method:'DELETE',headers:mutationHeaders(token)}),'Brouillon non abandonné')}
export async function searchCourses(token:string,q:string){return json<{code:string;label:string}[]>(await fetch(`${API}/pedagogy/courses?q=${encodeURIComponent(q)}`,{headers:auth(token)}),'Recherche impossible')}

// ---------------------------------------------------------------- V2 lot 3a — enseignants, titulaires, conduite (2026-11-22)
export type Teacher={membership_id:string;full_name:string;email:string;courses:number;titular_of:number};
export type TeachingCourse={course_code:string;label:string;teacher:{membership_id:string;full_name:string}|null};
export type TeachingClass={class_id:string;label:string;section_code:string;section_label:string;ref_class_code:string|null;ref_label:string|null;
  has_programme:boolean;titular:{membership_id:string;full_name:string}|null;titular_effective:boolean;courses:TeachingCourse[];assigned:number};
export type Teaching={year:{id:string;label:string};teachers:Teacher[];items:TeachingClass[];
  summary:{classes:number;with_titular:number;courses:number;assigned:number;without_programme:number;teachers:number}};
export async function getTeaching(token:string){return json<Teaching>(await fetch(`${API}/pedagogy/teaching`,{headers:auth(token)}),'Attributions indisponibles')}
export async function assignCourse(token:string,classId:string,course:string,membershipId:string|null){return json<TeachingClass>(await fetch(`${API}/pedagogy/teaching/${classId}/courses/${encodeURIComponent(course)}`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify({membership_id:membershipId})}),'Attribution non enregistrée')}
export async function assignAllCourses(token:string,classId:string,membershipId:string){return json<TeachingClass&{newly_assigned:number}>(await fetch(`${API}/pedagogy/teaching/${classId}/assign-all`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({membership_id:membershipId})}),'Attribution non enregistrée')}
export async function setTitular(token:string,classId:string,membershipId:string|null){return json<TeachingClass>(await fetch(`${API}/pedagogy/teaching/${classId}/titular`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify({membership_id:membershipId})}),'Titulaire non enregistré')}
export type MyTeaching={year:{id:string;label:string};classes:{class_id:string;label:string;section_label:string;courses:{course_code:string;label:string}[]}[];
  titular_of:{class_id:string;label:string;effective:boolean}[]};
export async function getMyTeaching(token:string){return json<MyTeaching>(await fetch(`${API}/pedagogy/my-teaching`,{headers:auth(token)}),'Vos classes sont indisponibles')}
// Devoirs (28/12/2026)
export const HOMEWORK_PATH='/api/v1/pedagogy/homework';
export type HomeworkInput={class_id:string;course_code:string;body:string;due_on:string};
export type MyHomework={today:string;parents:boolean;items:(HomeworkInput&{id:string;course_label:string;given_on:string})[]};
export async function getMyHomework(token:string){return json<MyHomework>(await fetch(`${API}/pedagogy/homework/mine`,{headers:auth(token)}),'Devoirs indisponibles')}
export async function giveHomework(token:string,input:HomeworkInput,key:string){return json<{id?:string;offline_queued?:boolean}>(await fetch(`${API}/pedagogy/homework`,{method:'POST',headers:mutationHeaders(token,{'Idempotency-Key':key}),body:JSON.stringify(input)}),'Devoir non enregistré')}
export async function withdrawHomework(token:string,id:string){return json<{offline_queued?:boolean}>(await fetch(`${API}/pedagogy/homework/${id}/withdraw`,{method:'POST',headers:mutationHeaders(token),body:'{}'}),'Devoir non retiré')}
export type ConductRule={code:string;label:string;points:number;grave:boolean;active:boolean};
export type ConductScale={saved:boolean;start:number;rules:ConductRule[];settings:{late_rule_code:string;late_threshold:number;late_penalty:number;alert_below:number};
  mentions:{code:string;from:number;label:string}[];can_configure:boolean};
export async function getConductScale(token:string){return json<ConductScale>(await fetch(`${API}/pedagogy/conduct/scale`,{headers:auth(token)}),'Barème indisponible')}
export async function saveConductScale(token:string,rules:ConductRule[],settings:{late_threshold:number;late_penalty:number;alert_below:number}){return json<ConductScale>(await fetch(`${API}/pedagogy/conduct/scale`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify({rules,settings})}),'Barème non enregistré')}

// ---------------------------------------------------------------- V2 lot 3b — cotes et faits de conduite (2026-11-22)
export type GradePupil={student_id:string;name:string;status:'NOTE'|'ABSENT'|'DISPENSE'|null;value:number|null;version:number|null;failing:boolean;catch_up?:boolean;late?:boolean;
  pupil_status:string;departed:boolean;left_on:string|null};
export type GradeColumn={code:string;label:string;max:number;state:string;allowed:boolean};
export type GradeSheet={class:{id:string;label:string};course:{code:string;label:string;has_exam:boolean};
  period:{code:string;label:string;max:number;state:string;allowed:boolean};periods:GradeColumn[];can_enter:boolean;catch_up?:boolean;pupils:GradePupil[];progress:{filled:number;total:number}};
/* V2 lot 4f — what keeps pupils « non classés », why, what it blocks and who gives the mark (rules, a few milliseconds). */
export type MissingGap={period:string;reason:'ARRIVE_APRES'|'ABSENT'|'NON_DONNEE';reason_label:string;closed:boolean;can_enter:boolean};
export type MissingPupil={student_id:string;name:string;arrived_on:string|null;missing:number;blocks:string[];sentence:string;
  courses:{course_code:string;label:string;teacher:string|null;gaps:MissingGap[]}[]};
export type MissingMarks={class:{id:string;label:string};periods_done:string[];summary:string;pupils:MissingPupil[]};
export async function getMissingMarks(token:string,classId:string){
  return json<MissingMarks>(await fetch(`${API}/pedagogy/results/missing?class_id=${encodeURIComponent(classId)}`,{headers:auth(token)}),'Analyse indisponible')}
/* V2 lot 4g — « Proclamer »: the titular (or the direction) archives the list as read; the assistant says what to do now. */
export type ProclamationColumn={code:string;label:string;over:boolean;classified:number;non_classified:number;ready:boolean;
  proclaimed:{id:string;at:string;by:string;non_classified:number}|null};
export type ProclamationState={class:{id:string;label:string};can_proclaim:boolean;can_cancel?:boolean;columns:ProclamationColumn[];
  next:{column:string;kind:'READY'|'WAITING';message:string}|null};
export async function getProclamationState(token:string,classId:string){
  return json<ProclamationState>(await fetch(`${API}/pedagogy/proclamations/state?class_id=${encodeURIComponent(classId)}`,{headers:auth(token)}),'Proclamation indisponible')}
/** 409 NON_CLASSES comes back as data: the screen asks « proclamer quand même ? » with the names. */
export async function proclaimColumn(token:string,body:{class_id:string;column:string;accept_non_classes?:boolean}):Promise<{id:string;by:string;classified:number;non_classified:number}|{confirm:true;message:string;names:string[]}>{
  const r=await fetch(`${API}/pedagogy/proclamations/proclaim`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)});
  if(r.status===409){try{const b=await r.clone().json();if(b?.detail?.code==='NON_CLASSES')return {confirm:true,message:b.detail.message,names:b.detail.names??[]}}catch{/* non JSON */}}
  return json(r,'Proclamation impossible')}
export async function getGradeSheet(token:string,classId:string,course:string,period?:string){
  const q=new URLSearchParams({class_id:classId,course_code:course,...(period?{period}:{})});
  return json<GradeSheet>(await fetch(`${API}/pedagogy/grades/sheet?${q}`,{headers:auth(token)}),'Fiche de cotes indisponible')}
export type CellResult={student_id:string;status:GradePupil['status'];value:number|null;version:number|null;failing:boolean;offline_queued?:boolean};
export type CellConflict={conflict:true;current:{status:GradePupil['status'];value:number|null;version:number}};
/** One mark. 409 GRADE_CONFLICT comes back as data (the screen offers « garder la vôtre / prendre celle-ci »). */
export async function putGradeCell(token:string,body:{class_id:string;course_code:string;period:string;student_id:string;input:string;expected_version:number|null}):Promise<CellResult|CellConflict>{
  const r=await fetch(`${API}/pedagogy/grades/cell`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(body)});
  if(r.status===409){const b=await r.clone().json().catch(()=>null);if(b?.detail?.code==='GRADE_CONFLICT')return {conflict:true,current:b.detail.current}}
  return json<CellResult>(r,'Cote non enregistrée')}
export async function pasteGrades(token:string,body:{class_id:string;course_code:string;period:string;text:string}){return json<GradeSheet&{pasted:{filled:number;kept:number;lines:number}}>(await fetch(`${API}/pedagogy/grades/paste`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Liste non collée')}
export type GradeProgress={year:{id:string;label:string};current:Record<string,string|null>;items:{class_id:string;label:string;section_label:string;section_code?:string;structure?:string|null;period:string|null;pupils:number;courses:number;complete:number;started:number}[]};
export async function getGradeProgress(token:string){return json<GradeProgress>(await fetch(`${API}/pedagogy/grades/progress`,{headers:auth(token)}),'Suivi indisponible')}
export type ConductFact={id:string;label:string;points:number;grave:boolean;note:string|null;occurred_on:string;can_cancel:boolean;from_call?:boolean};
export type ConductPupil={student_id:string;name:string;suspended?:boolean;points:number;mention:string;mention_label:string;facts:number;lates:number;repeated_late_penalties:number;to_follow:boolean;adjustment:number;recent:ConductFact[]};
export type ConductClass={class:{id:string;label:string};period:{code:string;label:string;current:boolean;closed:boolean};periods:{code:string;label:string}[];
  rules:{code:string;label:string;points:number;grave:boolean}[];settings:{late_threshold:number;late_penalty:number;alert_below:number};can_manage:boolean;pupils:ConductPupil[];
  summary:{pupils:number;to_follow:number;facts:number}};
export async function getConductClasses(token:string){return json<{items:{class_id:string;label:string;section_label:string;titular:boolean;teaches:boolean}[]}>(await fetch(`${API}/pedagogy/conduct/classes`,{headers:auth(token)}),'Classes indisponibles')}
export async function getConductClass(token:string,classId:string,period?:string){return json<ConductClass>(await fetch(`${API}/pedagogy/conduct/class/${classId}${period?`?period=${period}`:''}`,{headers:auth(token)}),'Conduite indisponible')}
export async function reportFact(token:string,body:{class_id:string;student_id:string;rule_code:string;note?:string}){return json<ConductPupil&{fact_id:string;offline_queued?:boolean}>(await fetch(`${API}/pedagogy/conduct/facts`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Fait non enregistré')}
export async function cancelFact(token:string,factId:string,reason:string){return json<ConductPupil>(await fetch(`${API}/pedagogy/conduct/facts/${factId}/cancel`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})}),'Fait non annulé')}

// ---------------------------------------------------------------- V2 lot 3c — confort (2026-11-22)
/** Printable grade sheet (empty, or with the marks): downloaded as a file (works on every phone). */
export async function downloadGradeSheetPdf(token:string,classId:string,course:string,period:string,withMarks:boolean,fileName:string){
  const q=new URLSearchParams({class_id:classId,course_code:course,period,with_marks:String(withMarks)});
  return pedagogyPdf(token,`/pedagogy/grades/sheet.pdf?${q}`,{kind:'points',class_id:classId,course_code:course,period,with_marks:String(withMarks)},fileName,'Fiche imprimable indisponible')}
export type MissingTeacher={membership_id:string;full_name:string;items:{class_id:string;class_label:string;course_code:string;course_label:string;period:string;missing:number}[]};
export async function getGradesMissing(token:string){return json<{teachers:MissingTeacher[]}>(await fetch(`${API}/pedagogy/grades/missing`,{headers:auth(token)}),'Suivi indisponible')}
export async function remindTeachers(token:string,membershipIds?:string[]){return json<{teachers:number;sent:number}>(await fetch(`${API}/pedagogy/grades/remind`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({membership_ids:membershipIds??null})}),'Relance impossible')}
export async function reportFactBatch(token:string,body:{class_id:string;student_ids:string[];rule_code:string}){return json<{count:number;rule:string;pupils:ConductPupil[];offline_queued?:boolean}>(await fetch(`${API}/pedagogy/conduct/facts/batch`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Signalement groupé impossible')}

// ---------------------------------------------------------------- V2 lot 4 — résultats et bulletins officiels (2026-11-23)
export type ClassResult={student_id:string;name:string;sex:'M'|'F'|null;status:'CLASSE'|'NON_CLASSE'|'ABANDON'|'DECEASED';place:number|null;total:number|null;
  maximum:number;percent:string;success:boolean|null;missing:string[];motive:string;application:string};
export type StatRow={F:number;G:number;T:number;percent:string};
export type ClassResults={class:{id:string;label:string;structure:string};year:{id:string;label:string};column:{code:string;label:string};
  columns:{code:string;label:string}[];results:ClassResult[];statistics:{inscrits:StatRow;abandons:StatRow;participants:StatRow;non_classes:StatRow;
  reussite:StatRow;echec:StatRow;sexe_manquant:string[]}};
export async function getClassResults(token:string,classId:string,column:string){const q=new URLSearchParams({class_id:classId,column});
  return json<ClassResults>(await fetch(`${API}/pedagogy/results/class?${q}`,{headers:auth(token)}),'Résultats indisponibles')}
export type BulletinAvailability={class_id:string;ref_class_code:string|null;official_model:boolean;ready:boolean;rebuilt?:boolean;
  source:{file:string;page:number}|null;courses_not_on_official_page:string[];maxima_changed:string[];message:string|null};
export async function getBulletinAvailability(token:string,classId:string){
  return json<BulletinAvailability>(await fetch(`${API}/pedagogy/bulletins/availability?class_id=${encodeURIComponent(classId)}`,{headers:auth(token)}),'Bulletins indisponibles')}
/** The official MINEDUC bulletins of a class (or one pupil), filled: downloaded as a file (works on every phone). */
/* V2 lot 4e — the class's « liste de proclamation » and the section's « synthèse des résultats » of one column. */
async function downloadPdf(token:string,path:string,query:Record<string,string>,fileName:string,fallback:string,copy?:Record<string,string>){
  return pedagogyPdf(token,`${path}?${new URLSearchParams(query)}`,copy,fileName,fallback)}
/* Étape 3, partie 3 (11/12/2026, option A): a Pédagogie document printed WITHOUT network comes from the copy the phone
   prepared with the network (offline/pedagogy_sync.ts), identical to the server's; the screen says when it was made. */
export const PEDAGOGY_COPY_EVENT='edusync:pedagogy-copy';
/** The ONE address of a document copy, its parameters always in the same order: the device keeps and finds it by this
 *  exact address (11/12/2026, robot: kept as « class, kind » and looked for as « kind, class », it was never found). */
export function pedagogyCopyPath(copy:Record<string,string>){
  return `/pedagogy/documents/offline-copy?${new URLSearchParams(Object.keys(copy).sort().map(k=>[k,copy[k]]))}`}
async function pedagogyPdf(token:string,livePath:string,copy:Record<string,string>|undefined,fileName:string,fallback:string){
  let blob:Blob|null=null;let failure:unknown=null;
  try{const r=await fetch(`${API}${livePath}`,{headers:auth(token)});
    if(r.ok)blob=await r.blob();else if(r.status<500||!copy)throw new UserFacingError(await serverDetail(r,fallback));}
  catch(e){if(!copy||(e instanceof UserFacingError&&!['OFFLINE_NOT_CACHED','OFFLINE_READ_ONLY','SESSION_RESTORING'].includes(e.code)))throw e;failure=e}
  if(!blob&&copy){
    const c=await fetch(`${API}${pedagogyCopyPath(copy)}`,{headers:auth(token)}).catch(()=>null);
    if(!c||!c.ok){if(failure)throw new UserFacingError('Ce document n’est pas encore copié sur cet appareil : ouvrez-le une fois avec le réseau.','OFFLINE_NOT_CACHED');throw new UserFacingError(c?await serverDetail(c,fallback):fallback)}
    const {data,made_at}=await c.json() as {data:string;made_at?:string};
    blob=new Blob([Uint8Array.from(atob(data),ch=>ch.charCodeAt(0))],{type:'application/pdf'});
    window.dispatchEvent(new CustomEvent(PEDAGOGY_COPY_EVENT,{detail:{made_at}}));
  }
  const url=URL.createObjectURL(blob!);const a=document.createElement('a');a.href=url;a.download=fileName;a.click();
  window.setTimeout(()=>URL.revokeObjectURL(url),2000)}
/* V2 — E13, the « points scolaires » of the 4e (owner 2026-11-27): the titular fixes each pupil's percentage of the year. */
export type E13View={class:{id:string;label:string};maximum:number;can_apply:boolean;centre_code?:string;
  pupils:{student_id:string;name:string;status:string|null;percent:string|null}[];
  active:{id:string;applied_at:string;by:string;items:{student_id:string;name:string;percent:number;total:number}[]}|null};
/** null when the class is not a 4e (the card is not shown). */
export async function getE13(token:string,classId:string):Promise<E13View|null>{
  const r=await fetch(`${API}/pedagogy/e13?class_id=${encodeURIComponent(classId)}`,{headers:auth(token)});
  if(r.status===409)return null;return json<E13View>(r,'Points E13 indisponibles')}
export async function applyE13(token:string,classId:string,items:{student_id:string;percent:number}[]){
  return json<{id:string;items:{name:string;percent:number;total:number}[]}>(await fetch(`${API}/pedagogy/e13/apply`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({class_id:classId,items})}),'Points E13 refusés')}
export async function cancelE13(token:string,id:string){
  return json<{status:string}>(await fetch(`${API}/pedagogy/e13/${encodeURIComponent(id)}/cancel`,{method:'POST',headers:mutationHeaders(token)}),'Annulation impossible')}
/** The « Code du Centre » of the Examen d'État, typed once for the class (owner 2026-12-14): printed on every bulletin. */
export async function saveE13Centre(token:string,classId:string,code:string){
  return json<{centre_code:string}>(await fetch(`${API}/pedagogy/e13/centre`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify({class_id:classId,code})}),'Code du centre refusé')}
export function downloadE13Sheet(token:string,classId:string,fileName:string){
  return downloadPdf(token,'/pedagogy/e13/sheet.pdf',{class_id:classId},fileName,'Fiche E13 indisponible',{kind:'e13',class_id:classId})}
/* V2 — deliberations of the end of the year (owner 2026-11-27). */
export type DeliberationCriteria={deliberate_from:number;success:number;light_margin:number;max_light:number|null;financial_courses:number;repechage:boolean;
  source:'DEFAULT'|'SCHOOL'|'LEVEL'|'CLASS';level:string;level_label:string;can_edit_class?:boolean;can_edit_school?:boolean};
export type DeliberationMove={course_code:string;course_label:string;period:string;before:number;after:number;reason:'RELEVEMENT'|'PEREQUATION'};
export type DeliberationPupil={student_id:string;name:string;percent_before:number|null;percent_after:number|null;decision:string;decision_label:string;
  repechage:string[];rattrapage:string[];moves:DeliberationMove[];motive?:string;financial?:boolean};
export type DeliberationPreview={class:{id:string;label:string};criteria:DeliberationCriteria;can_apply:boolean;
  applied:{id:string;at:string;by:string;second_round:boolean}|null;
  summary:{pupils:number;reussite:number;repechage:number;rattrapage:number;echec:number;non_delibere:number;releves:number;perequations:number;financial?:number};
  pupils:DeliberationPupil[];courses?:string[]};
export async function getDeliberationCriteria(token:string,classId:string){
  return json<DeliberationCriteria>(await fetch(`${API}/pedagogy/deliberations/criteria?class_id=${encodeURIComponent(classId)}`,{headers:auth(token)}),'Critères indisponibles')}
export async function putDeliberationCriteria(token:string,body:{class_id:string;scope:'SCHOOL'|'LEVEL'|'CLASS';deliberate_from:number;success:number;light_margin:number;max_light:number|null;financial_courses:number}){
  return json<DeliberationCriteria>(await fetch(`${API}/pedagogy/deliberations/criteria`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Critères refusés')}
export async function getDeliberationPreview(token:string,classId:string){
  return json<DeliberationPreview>(await fetch(`${API}/pedagogy/deliberations/preview?class_id=${encodeURIComponent(classId)}`,{headers:auth(token)}),'Délibération indisponible')}
export async function applyDeliberation(token:string,body:{class_id:string;exclude:string[];overrides:{student_id:string;decision:string;motive:string;repechage?:string[]}[]}){
  return json<{id:string}>(await fetch(`${API}/pedagogy/deliberations/apply`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Délibération refusée')}
export async function cancelDeliberation(token:string,id:string){
  return json<{status:string}>(await fetch(`${API}/pedagogy/deliberations/${encodeURIComponent(id)}/cancel`,{method:'POST',headers:mutationHeaders(token)}),'Annulation impossible')}
/* V2 — the repêchage in % and the second deliberation (owner 2026-11-28; law: under 50 % at a repêchage = échec). */
export type RepechageCourse={code:string;label:string;percent:number|null;can_enter:boolean};
export type SecondPupil={student_id:string;name:string;courses:RepechageCourse[];financial:boolean;decision:'A_REUSSI'|'A_ECHOUE'|'EN_ATTENTE';failed:string[];motive?:string};
export type SecondRound={class:{id:string;label:string};first:{id:string}|null;pupils:SecondPupil[];applied:{id:string;at:string;by:string}|null;can_apply:boolean;
  summary:{pupils:number;reussi:number;echoue:number;attente:number;missing:number}};
export type MyRepechage={class_id:string;class_label:string;course_code:string;course_label:string|null;pupils:number;missing:number};
export async function getRepechage(token:string,classId:string){
  return json<SecondRound>(await fetch(`${API}/pedagogy/deliberations/repechage?class_id=${encodeURIComponent(classId)}`,{headers:auth(token)}),'Repêchage indisponible')}
export async function putRepechage(token:string,body:{class_id:string;student_id:string;course_code:string;percent:number|null}){
  return json<SecondRound>(await fetch(`${API}/pedagogy/deliberations/repechage`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Pourcentage refusé')}
export async function getMyRepechages(token:string){
  return json<{items:MyRepechage[]}>(await fetch(`${API}/pedagogy/deliberations/repechage/mine`,{headers:auth(token)}),'Repêchages indisponibles')}
export async function applySecondDeliberation(token:string,body:{class_id:string;overrides:{student_id:string;decision:string;motive:string}[]}){
  return json<SecondRound>(await fetch(`${API}/pedagogy/deliberations/second/apply`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Deuxième délibération refusée')}
export function downloadProclamation(token:string,classId:string,column:string,fileName:string){
  return downloadPdf(token,'/pedagogy/proclamations/class.pdf',{class_id:classId,column},fileName,'Liste de proclamation indisponible',{kind:'proclamation',class_id:classId,column})}
/* 11/12/2026 — « Reprise en cours d'année »: the paper bulletins recopied pupil by pupil (titular / direction, past periods,
   empty cells only). The cell goes to the device outbox without network (Idempotency-Key, safe replay). */
export type RepriseCell={status:string|null;value:number|null;version:number|null}|null;
export type RepriseView={class:{id:string;label:string;structure:string};periods:{code:string;label:string;closed:boolean}[];
  courses:{code:string;label:string;max:Record<string,number>}[];pupils:{student_id:string;name:string;cells:Record<string,Record<string,RepriseCell>>;filled:number;total:number}[];empty:number};
export async function getReprise(token:string,classId:string){return json<RepriseView>(await fetch(`${API}/pedagogy/reprise?class_id=${encodeURIComponent(classId)}`,{headers:auth(token)}),'Reprise indisponible')}
export async function putRepriseCell(token:string,body:{class_id:string;student_id:string;course_code:string;period:string;input:string;expected_version?:number|null}){
  const r=await fetch(`${API}/pedagogy/reprise/cell`,{method:'PUT',headers:{...mutationHeaders(token),'Content-Type':'application/json'},body:JSON.stringify(body)});
  return json<{status:string|null;value:number|null;version:number|null;failing?:boolean;offline_queued?:boolean}>(r,'Cote non enregistrée')}
/** 11/12/2026: the list as it was read (archive, identical) and the direction's exceptional cancellation, with a reason. */
export function downloadProclamationArchive(token:string,proclamationId:string,fileName:string){
  return downloadPdf(token,`/pedagogy/proclamations/archives/${encodeURIComponent(proclamationId)}.pdf`,{},fileName,'Liste proclamée indisponible')}
export async function cancelProclamation(token:string,proclamationId:string,reason:string){
  return json<{id:string;status:string}>(await fetch(`${API}/pedagogy/proclamations/${encodeURIComponent(proclamationId)}/cancel`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})}),'Proclamation non annulée')}
/** 11/12/2026: the discipline director adjusts a pupil's conduct of a period (+/- points, with a reason). */
export async function adjustConduct(token:string,body:{class_id:string;student_id:string;period:string;points:number;reason:string}){
  return json<Partial<ConductPupil>&{student_id:string}>(await fetch(`${API}/pedagogy/conduct/adjust`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(body)}),'Conduite non ajustée')}
export function downloadSynthesis(token:string,sectionCode:string,column:string,fileName:string){
  return downloadPdf(token,'/pedagogy/proclamations/synthesis.pdf',{section_code:sectionCode,column},fileName,'Synthèse indisponible')}
/* Palmarès and best pupils, one section at a time (owner, 2026-12-27). */
export type HonoursSection={code:string;label:string;classes:number;marked:boolean;columns:{code:string;label:string}[]};
export type HonoursCounts=Record<'enrolled'|'left'|'deceased'|'taking_part'|'passed'|'passed_after'|'waiting'|'failed'|'unranked',{girls:number;boys:number;total:number;percent:string}>;
export type Laureate={student_id:string;place:number;name:string;sex:string|null;class:string;percent:string;mention:string};
export type Honours={section:{code:string;label:string;marked:boolean};year:string;column:{code:string;label:string};counts:HonoursCounts;best:Laureate[];
  groups:{label:string;best:Laureate[]}[];classes:{id:string;label:string;titular:string;ready:boolean;why:string|null;counts:HonoursCounts;best:Laureate[]}[]};
export async function getHonoursSections(token:string){
  return json<{items:HonoursSection[]}>(await fetch(`${API}/pedagogy/honours/sections`,{headers:auth(token)}),'Palmarès indisponible')}
export async function getHonours(token:string,sectionCode:string,column:string,signal?:AbortSignal){
  return json<Honours>(await fetch(`${API}/pedagogy/honours/section?${new URLSearchParams({section_code:sectionCode,column})}`,{headers:auth(token),signal}),'Palmarès indisponible')}
export function downloadHonours(token:string,paper:'palmares'|'best',sectionCode:string,column:string,fileName:string){
  // without network: the copy of the same document the server made while the network was there (identical to the pixel)
  return pedagogyPdf(token,`/pedagogy/honours/${paper}.pdf?${new URLSearchParams({section_code:sectionCode,column})}`,{kind:paper,section_code:sectionCode,column},fileName,'Document indisponible')}
export async function downloadBulletins(token:string,classId:string,fileName:string,studentId?:string){
  const q=new URLSearchParams({class_id:classId});if(studentId)q.set('student_id',studentId);
  // without network one pupil's bulletin comes with the copy of the whole class (the pupil's page is in it)
  return pedagogyPdf(token,`/pedagogy/bulletins/class.pdf?${q}`,{kind:'bulletins',class_id:classId},fileName,'Bulletins indisponibles')}

// ---------------------------------------------------------------- V2 lot 4c — le bulletin de cette année est arrivé (2026-11-26)
export type ModelLine={course_code:string;label:string;sort_order:number;source:'OFFICIEL'|'AJOUT_ETAT';mandatory:boolean;has_exam:boolean;
  calculable:boolean;taught:boolean;term_points:number[];max_p1:number;max_p3:number;max_p5:number};
export type ModelChange={id:string;ref_class_code:string;label:string;structure:'TRIMESTRIEL'|'SEMESTRIEL';status:'DRAFT'|'APPLIED'|'CANCELLED';
  origin:'SCHOOL'|'SHARED';year:string;lines:ModelLine[];
  differences:{type:string;course_code:string;label:string;kind:string;old?:unknown;new?:unknown}[];
  conversions:{marks:number;by_course:{course_code:string;label:string;marks:number;examples:{period:string;old:string;new:string}[]}[]};
  kept_marks:number;reports:{signature:string;schools:number;first_reported:string;same_as_mine:boolean;courses:number;differences:number}[];
  summary:{differences?:Record<string,number>;converted_marks?:number;kept_marks?:number}};
const mc=(token:string,path:string,init:RequestInit={})=>fetch(`${API}/pedagogy/model-changes${path}`,{...init,headers:init.method?mutationHeaders(token):auth(token)});
export async function openModelChange(token:string,refClassCode:string){return json<ModelChange>(await mc(token,'',{method:'POST',body:JSON.stringify({ref_class_code:refClassCode})}),'Ouverture impossible')}
export async function saveModelLine(token:string,id:string,course:string,body:{term_points:number[];has_exam:boolean;taught:boolean}){
  return json<ModelChange>(await mc(token,`/${id}/lines/${encodeURIComponent(course)}`,{method:'PUT',body:JSON.stringify(body)}),'Cours non enregistré')}
export async function removeModelLine(token:string,id:string,course:string){return json<ModelChange>(await mc(token,`/${id}/lines/${encodeURIComponent(course)}`,{method:'DELETE'}),'Cours non retiré')}
export async function moveModelLine(token:string,id:string,course:string,direction:'up'|'down'){
  return json<ModelChange>(await mc(token,`/${id}/move`,{method:'POST',body:JSON.stringify({course_code:course,direction})}),'Ordre non changé')}
export async function useModelReport(token:string,id:string,signature:string){
  return json<ModelChange>(await mc(token,`/${id}/use-report`,{method:'POST',body:JSON.stringify({signature})}),'Bulletin signalé indisponible')}
export async function applyModelChange(token:string,id:string){return json<ModelChange>(await mc(token,`/${id}/apply`,{method:'POST',body:'{}'}),'Application impossible')}
export async function cancelModelChange(token:string,id:string){return json<{cancelled:boolean}>(await mc(token,`/${id}/cancel`,{method:'POST',body:'{}'}),'Annulation impossible')}
// 13/12/2026 (propriétaire) : l'historique des changements de bulletin de l'année, pour la direction
export type ModelChangeItem={id:string;ref_class_code:string;label:string;section_code:string;status:'DRAFT'|'APPLIED'|'CANCELLED';origin:'SCHOOL'|'SHARED';opened_by_name?:string|null;decided_by_name?:string|null;
  opened_at:string;decided_at:string|null;summary:{differences?:Record<string,number>;converted_marks?:number;kept_marks?:number}|null};
export async function listModelChanges(token:string){return json<{items:ModelChangeItem[]}>(await mc(token,''),'Historique indisponible')}
export async function getModelChange(token:string,id:string){return json<ModelChange>(await mc(token,`/${encodeURIComponent(id)}`),'Changement indisponible')}
// Avantage pour un élève déjà inscrit (propriétaire, 29/11/2026, reprise Riziki).
export type StudentBenefitKind='LARGE_FAMILY'|'STAFF_CHILD';
export type StudentBenefitsView={items:{kind:StudentBenefitKind;configured_percent:string;notes:string|null;updated_at:string}[];enabled:StudentBenefitKind[]};
export type StudentBenefitResult={label:string;percent?:string;updated:number;paid_kept:number};
export async function studentBenefits(token:string,id:string):Promise<StudentBenefitsView>{const r=await fetch(`${API}/schooling/students/${id}/benefits`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Avantages indisponibles'));return r.json();}
export async function grantStudentBenefit(token:string,id:string,kind:StudentBenefitKind,reason:string):Promise<StudentBenefitResult>{const r=await fetch(`${API}/schooling/students/${id}/benefits`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({kind,reason})});if(!r.ok)throw new Error(await errorDetail(r,'Avantage impossible à attribuer'));return r.json();}
export async function endStudentBenefit(token:string,id:string,kind:StudentBenefitKind,reason:string):Promise<StudentBenefitResult>{const r=await fetch(`${API}/schooling/students/${id}/benefits/${kind}/end`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Avantage impossible à retirer'));return r.json();}
// Report d'un frais d'inscription (juin), décidé par la direction (propriétaire, 29/11/2026).
export type EnrollmentDeferral={id:string;charge_id:string;label:string;currency:string;until_date:string;reason:string;active:boolean;expired:boolean;ended_at:string|null;end_reason:string|null;balance:string;created_by_name?:string|null};
export type StudentDeferrals={enrollment_id:string|null;items:EnrollmentDeferral[];deferrable:{charge_id:string;label:string;currency:string;balance:string}[]};
export async function studentDeferrals(token:string,studentId:string):Promise<StudentDeferrals>{const r=await fetch(`${API}/finance/controls/students/${studentId}/deferrals`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Reports indisponibles'));return r.json();}
export async function createDeferral(token:string,enrollmentId:string,input:{charge_id:string;until_date:string;reason:string}){const r=await fetch(`${API}/finance/controls/enrollments/${enrollmentId}/deferrals`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Report impossible'));return r.json();}
/** Owner 2026-12-01: cancel ONE line taken over from the previous system (append-only counter-entry, reason required). */
export async function cancelHistoryLine(token:string,ledgerId:string,reason:string){const r=await fetch(`${API}/finance/controls/history-lines/${ledgerId}/cancel`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Annulation impossible'));return r.json()}
export async function endDeferral(token:string,id:string,reason:string){const r=await fetch(`${API}/finance/controls/deferrals/${id}/end`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Annulation impossible'));return r.json();}
// Plan de paiement d'un élève (propriétaire, 07/12/2026) : montant apporté à chaque passage, mois de fin facultatif.
export type PaymentRhythm={id:string;amount:string;currency:string;until_month:string|null;start_month?:string|null;reason:string;created_at?:string;created_by_name?:string|null};
export type RhythmPassage={date:string;amount:string;currency:string;kind:string};
export type RhythmSuggestion={amount:string;currency:string;start_month:string;dates:string[]};
export type StudentRhythm={enrollment_id:string|null;item:PaymentRhythm|null;owed?:Record<string,string>;year_start?:string|null;year_end?:string|null;passages?:RhythmPassage[];suggestion?:RhythmSuggestion|null};
export type DetectedRhythm=RhythmSuggestion&{enrollment_id:string;student_id:string;student:string;class_label:string};
export async function rhythmSuggestions(token:string):Promise<{items:DetectedRhythm[]}>{const r=await fetch(`${API}/finance/controls/payment-rhythm-suggestions`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Plans détectés indisponibles'));return r.json()}
export async function studentRhythm(token:string,studentId:string):Promise<StudentRhythm>{const r=await fetch(`${API}/finance/controls/students/${studentId}/payment-rhythm`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Plan indisponible'));return r.json();}
export async function setRhythm(token:string,studentId:string,input:{amount:string;currency:string;until_month:string|null;start_month?:string|null;reason:string}){const r=await fetch(`${API}/finance/controls/students/${studentId}/payment-rhythm`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Plan impossible'));return r.json();}
export async function endRhythm(token:string,id:string,reason:string){const r=await fetch(`${API}/finance/controls/payment-rhythms/${id}/end`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({reason})});if(!r.ok)throw new Error(await errorDetail(r,'Arrêt impossible'));return r.json();}
// Entrées de la caisse par type de frais (propriétaire, 29/11/2026).
export async function cashSessionByFee(token:string,id:string):Promise<{items:{currency:string;fee:string;amount:string}[]}>{const r=await fetch(`${API}/finance/cash/${id}/by-fee`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Répartition indisponible'));return r.json();}
// Badge « Impayés » (propriétaire, 30/11/2026) : le nombre d'élèves de la liste « Qui n'a pas payé ? » aujourd'hui.
export async function unpaidSummary(token:string,currency:'CDF'|'USD'='CDF'):Promise<{currency:string;not_in_order:number;remaining:string}>{const r=await fetch(`${API}/finance/recovery/unpaid-summary?currency=${currency}`,{headers:auth(token)});if(!r.ok)throw new Error(await errorDetail(r,'Impayés indisponibles'));return r.json();}
// « Je travaille comme… » (propriétaire, 30/11/2026) : la bascule est vérifiée et tracée par le serveur.
export async function switchActiveRole(token:string,roleId:string|null,previousRoleId:string|null):Promise<{active_role_id:string|null;role:string}>{const r=await fetch(`${API}/access/me/active-role`,{method:'POST',headers:auth(token),body:JSON.stringify({role_id:roleId,previous_role_id:previousRoleId})});if(!r.ok)throw new Error(await errorDetail(r,'Bascule de rôle impossible'));return r.json();}

// Agent finance (owner, 2026-12-23)
export async function askQuestion(token:string,question:string,before:string[]=[]):Promise<import('./questions').Answer>{return json(await fetch(`${API}/questions`,{method:'POST',headers:{...auth(token),'Content-Type':'application/json'},body:JSON.stringify({question,before})}),'Réponse indisponible')}
export async function answerPaper(token:string,question:string,before:string[]=[]):Promise<Blob>{const r=await fetch(`${API}/questions/print`,{method:'POST',headers:{...auth(token),'Content-Type':'application/json'},body:JSON.stringify({question,before})});if(!r.ok)throw new Error(await errorDetail(r,'Impression indisponible'));return r.blob()}
export async function answerNotRight(token:string,question:string):Promise<{done:boolean}>{return json(await fetch(`${API}/questions/not-right`,{method:'POST',headers:{...auth(token),'Content-Type':'application/json'},body:JSON.stringify({question})}),'Message non envoyé')}
export async function myLessons(token:string):Promise<import('./questions_pocket').Pocket>{const r=await fetch(`${API}/questions/lessons`,{headers:auth(token)}),at=Number(r.headers.get('X-EduSync-Cached-At'))||null;return {...await json<import('./questions_pocket').Pocket>(r,'Leçons indisponibles'),at}}
/** Brings the lessons up to date on the device. False: the answer was the device's own copy, or none — to ask again. */
export async function keepLessons(token:string):Promise<boolean>{const r=await fetch(`${API}/questions/lessons`,{headers:auth(token)});void r.body?.cancel().catch(()=>undefined);return r.ok&&!r.headers.has('X-EduSync-Cached-At')}
export async function questionExamples(token:string):Promise<{items:string[]}>{return json(await fetch(`${API}/questions/examples`,{headers:auth(token)}),'Exemples indisponibles')}
export async function agentToday(token:string):Promise<{as_of:string;tasks:AgentTask[]}>{return json(await fetch(`${API}/finance/agent/today`,{headers:auth(token)}),'Liste du jour indisponible')}
export async function agentFamilies(token:string):Promise<AgentFamilies>{return json(await fetch(`${API}/finance/agent/families`,{headers:auth(token)}),'Familles à contacter indisponibles')}
export async function recordFamilyAnswer(token:string,input:AnswerInput,key:string):Promise<{offline_queued?:boolean}>{return json(await fetch(`${API}/finance/agent/contacts`,{method:'POST',headers:{...mutationHeaders(token),'Idempotency-Key':key},body:JSON.stringify(input)}),'Réponse non enregistrée')}

// Présences (owner, 2026-12-24)
const ATT=`${API}/pedagogy/attendance`;
export async function attendanceDay(token:string,day?:string):Promise<DayCalls>{return json(await fetch(`${ATT}/day${day?`?day=${day}`:''}`,{headers:auth(token)}),'Appels indisponibles')}
export async function classCall(token:string,classId:string,day?:string):Promise<ClassCall>{return json(await fetch(`${ATT}/class/${classId}${day?`?day=${day}`:''}`,{headers:auth(token)}),'Liste de la classe indisponible')}
export async function attendanceReport(token:string,since:string,until:string):Promise<AttendanceReport>{return json(await fetch(`${ATT}/report?since=${since}&until=${until}`,{headers:auth(token)}),'Absences indisponibles')}
export async function attendanceRegister(token:string,classId:string,month:string):Promise<MonthRegister>{return json(await fetch(`${ATT}/register/${classId}?month=${month}`,{headers:auth(token)}),'Registre indisponible')}
export async function attendanceRegisterPdf(token:string,classId:string,month:string):Promise<Blob>{return fetchProtectedBlob(token,`${ATT}/register/${classId}/pdf?month=${month}`,'Registre impossible à imprimer')}
export async function attendanceWatch(token:string):Promise<WatchList>{return json(await fetch(`${ATT}/watch`,{headers:auth(token)}),'Élèves à suivre indisponibles')}
export async function noteFamilyContact(token:string,input:ContactInput,key:string):Promise<{offline_queued?:boolean}>{return json(await fetch(`${ATT}/contacts`,{method:'POST',headers:mutationHeaders(token,{'Idempotency-Key':key}),body:JSON.stringify(input)}),'Contact non enregistré')}
export async function attendanceSettings(token:string):Promise<SchoolDaysSettings>{return json(await fetch(`${ATT}/settings`,{headers:auth(token)}),'Jours d’école indisponibles')}
export async function makeCall(token:string,input:CallInput,key:string):Promise<{offline_queued?:boolean}>{return json(await fetch(`${ATT}/calls`,{method:'POST',headers:mutationHeaders(token,{'Idempotency-Key':key}),body:JSON.stringify(input)}),'Appel non enregistré')}
export async function correctCall(token:string,input:CorrectionInput):Promise<{offline_queued?:boolean}>{return json(await fetch(`${ATT}/corrections`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)}),'Correction non enregistrée')}
export async function saveSchoolDays(token:string,saturday:boolean,twice:string[]):Promise<SchoolDaysSettings>{return json(await fetch(`${ATT}/settings`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify({saturday,twice})}),'Réglage non enregistré')}
export async function addDayOff(token:string,label:string,starts_on:string,ends_on:string):Promise<SchoolDaysSettings>{return json(await fetch(`${ATT}/settings/days-off`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({label,starts_on,ends_on})}),'Congé non enregistré')}
export async function addLegalHolidays(token:string):Promise<SchoolDaysSettings>{return json(await fetch(`${ATT}/settings/holidays`,{method:'POST',headers:mutationHeaders(token)}),'Jours fériés non enregistrés')}
export async function withdrawDayOff(token:string,id:string):Promise<SchoolDaysSettings>{return json(await fetch(`${ATT}/settings/days-off/${id}/withdraw`,{method:'POST',headers:mutationHeaders(token)}),'Congé non retiré')}
export async function justifyAbsence(token:string,input:ExcuseInput):Promise<{offline_queued?:boolean}>{return json(await fetch(`${ATT}/excuses`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)}),'Justification non enregistrée')}
export async function withdrawExcuse(token:string,id:string,class_id:string,student_id:string):Promise<unknown>{return json(await fetch(`${ATT}/excuses/${id}/withdraw`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({class_id,student_id})}),'Justification non retirée')}
export async function attendanceCallers(token:string):Promise<{people:{membership_id:string;name:string}[]}>{return json(await fetch(`${ATT}/callers`,{headers:auth(token)}),'Liste des enseignants indisponible')}
export async function entrustCalls(token:string,input:{class_id:string;membership_id:string;starts_on:string;ends_on:string}):Promise<unknown>{return json(await fetch(`${ATT}/covers`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)}),'Remplacement non enregistré')}
export async function takeCallsBack(token:string,id:string,class_id:string):Promise<unknown>{return json(await fetch(`${ATT}/covers/${id}/withdraw`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({class_id})}),'Remplacement non retiré')}

// Portail parents, the school's side (owner, 2026-12-25): sold apart; codes are shown once, on the papers only.
export type ParentClass={id:string;label:string;section_code:string;section_label:string;pupils:number;entered:number};
export type ParentPupil={student_id:string;name:string;guardian_id:string|null;guardian:string|null;phone:string|null;state:'ACTIVE'|'WAITING'|'NONE'|'NO_PHONE'};
export type ParentOpening={payments:boolean;bulletins:boolean;attendance:boolean;conduct:boolean;homework:boolean;bulletin_rule:'FREE'|'PAID_MONTHS'};
export type ParentPapers={papers:{guardian:string;children:string[]}[];without_phone:{guardian:string;children:string[]}[];pdf:string};
export type ParentSending={title:string;id:string;kind:'MESSAGE'|'SUMMONS'|'FEES';body:string;sent_at:string;parents:number;read:number;sender:string|null;classes:string[];pupils:string[]};
export type ParentWriting={student_ids:string[];text:string;sending:string;meet_on?:string;meet_at?:string};
export async function writeToParents(token:string,classId:string,input:ParentWriting):Promise<{sent:number;not_reached:string[]}>{return json(await fetch(`${API}/parents/classes/${classId}/messages`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)}),'Le message n’est pas parti')}
export type ParentAudience={parents:number;pupils_without:number};
export async function announcementAudience(token:string,class_ids:string[]):Promise<ParentAudience>{return json(await fetch(`${API}/parents/announcements/audience`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({class_ids})}),'Parents indisponibles')}
export async function announceToParents(token:string,input:{class_ids:string[];text:string;sending:string}):Promise<ParentAudience>{return json(await fetch(`${API}/parents/announcements`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify(input)}),'Le communiqué n’est pas parti')}
export async function parentSendings(token:string):Promise<{items:ParentSending[]}>{return json(await fetch(`${API}/parents/messages`,{headers:auth(token)}),'Messages indisponibles')}
export type ParentAccess={items:ParentClass[];can_configure:boolean;can_give_codes:boolean;can_write:boolean};
export async function parentClasses(token:string):Promise<ParentAccess>{return json(await fetch(`${API}/parents/classes`,{headers:auth(token)}),'Classes indisponibles')}
export async function parentPupils(token:string,classId:string):Promise<{items:ParentPupil[]}>{return json(await fetch(`${API}/parents/classes/${classId}`,{headers:auth(token)}),'Élèves indisponibles')}
export async function issueParentCodes(token:string,classId:string,students:string[]):Promise<ParentPapers>{return json(await fetch(`${API}/parents/classes/${classId}/codes`,{method:'POST',headers:mutationHeaders(token),body:JSON.stringify({student_ids:students})}),'Codes non créés')}
export async function withdrawParent(token:string,classId:string,guardianId:string):Promise<void>{const r=await fetch(`${API}/parents/classes/${classId}/guardians/${guardianId}/withdraw`,{method:'POST',headers:mutationHeaders(token)});if(!r.ok)throw new Error(await errorDetail(r,'Accès non retiré'))}
export async function parentOpening(token:string):Promise<ParentOpening&{can_configure:boolean}>{return json(await fetch(`${API}/parents/settings`,{headers:auth(token)}),'Réglages indisponibles')}
export type ReminderChoice={on:boolean;reminder_day:number;stop_day:number;turns_away:boolean};
export type ReminderPlan=ReminderChoice&{can_configure:boolean;next:{step:'MONTH'|'SOON'|'EVE';on:string;title:string;body:string}[]};
export async function parentReminders(token:string,tried?:ReminderChoice):Promise<ReminderPlan>{const q=tried?`?${new URLSearchParams(Object.entries(tried).map(([k,v])=>[k,String(v)]))}`:'';return json(await fetch(`${API}/parents/reminders${q}`,{headers:auth(token)}),'Rappels indisponibles')}
export async function saveParentReminders(token:string,input:ReminderChoice):Promise<ReminderPlan>{return json(await fetch(`${API}/parents/reminders`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)}),'Rappels non enregistrés')}
export async function saveParentOpening(token:string,input:ParentOpening):Promise<void>{const r=await fetch(`${API}/parents/settings`,{method:'PUT',headers:mutationHeaders(token),body:JSON.stringify(input)});if(!r.ok)throw new Error(await errorDetail(r,'Réglages non enregistrés'))}
