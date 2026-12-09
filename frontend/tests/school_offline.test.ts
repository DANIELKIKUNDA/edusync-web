// @vitest-environment jsdom
// School offline policy (product rule 2026-10-23): authenticated read-only cache valid 7 days for a school, 24 h for the
// platform — an explicit policy per context, never one shared TTL. Display context only (no token), survives a closed
// app, read-only offline, erased on sign-out / revocation.
import 'fake-indexeddb/auto';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';

const school={school:{id:'sch-1',code:'EXC',name:'École Excellence'},user:{id:'u-1',email:'secr@example.test',full_name:'Secrétariat'},permissions:['students.read','finance.read']};
const platformMe={user:{id:'p-1',email:'owner@example.test',full_name:'Owner'},roles:[],permissions:['platform.audit.read'],menu:[{key:'audit',label:'Journal',capability:'platform.audit.read'}]};
const DAY=24*3600_000;
const network=vi.fn();
async function fresh(){vi.resetModules();return import('../src/platform/offline_session');}  // a closed then reopened app
beforeEach(()=>{localStorage.clear();sessionStorage.clear();network.mockReset().mockRejectedValue(new TypeError('network'));vi.stubGlobal('fetch',network);});
afterEach(()=>{Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>true})});
afterEach(async()=>{(await import('../src/platform/offline_session')).clearPlatformContext();vi.useRealTimers();vi.unstubAllGlobals();localStorage.clear();});

it('explicit policy per context: platform 24 h, school 7 days', async()=>{
  const {OFFLINE_POLICY}=await fresh();
  expect(OFFLINE_POLICY.PLATFORM.ttlMs).toBe(DAY);
  expect(OFFLINE_POLICY.SCHOOL.ttlMs).toBe(7*DAY);
  expect(OFFLINE_POLICY.SCHOOL.storageKey).not.toBe(OFFLINE_POLICY.PLATFORM.storageKey);
});

it('a school session validated online is found again after the app is closed, without any token', async()=>{
  (await fresh()).rememberSchoolContext({...school,token:'secret-bearer'} as any);
  const stored=localStorage.getItem('edusync.school.readonly-context')||'';
  expect(stored).toContain('sch-1');
  expect(stored).not.toMatch(/secret-bearer|access_token|Bearer|refresh/);
  sessionStorage.clear();
  const reopened=await fresh();
  reopened.restoreOfflineContext();
  expect(reopened.knownSchool()?.session.school.code).toBe('EXC');
  expect(reopened.knownPlatform()).toBeNull();
});

it('school context still valid after 6 days, expired after 7; a platform context expires after 24 h', async()=>{
  vi.useFakeTimers({toFake:['Date']});
  const start=Date.now();
  (await fresh()).rememberSchoolContext(school);
  vi.setSystemTime(start+25*3600_000);
  expect((await fresh()).restoreOfflineContext()?.kind).toBe('SCHOOL');          // > 24 h: the school keeps its own policy
  vi.setSystemTime(start+6*DAY);
  expect((await fresh()).restoreOfflineContext()?.kind).toBe('SCHOOL');
  vi.setSystemTime(start+7*DAY+1);
  expect((await fresh()).restoreOfflineContext()).toBeNull();
  expect(localStorage.getItem('edusync.school.readonly-context')).toBeNull();    // expired context removed
  vi.setSystemTime(start);
  (await fresh()).rememberPlatformContext(platformMe as any);
  vi.setSystemTime(start+25*3600_000);
  expect((await fresh()).restoreOfflineContext()).toBeNull();
});

it('only one space is kept: opening the platform forgets the school context and vice versa', async()=>{
  const m=await fresh();
  m.rememberSchoolContext(school);m.rememberPlatformContext(platformMe as any);
  expect(localStorage.getItem('edusync.school.readonly-context')).toBeNull();
  m.rememberSchoolContext(school);
  expect(localStorage.getItem('edusync.platform.readonly-context')).toBeNull();
});

it('school screens already consulted are cached; accounts, MFA, exports, imports, files and streams never', async()=>{
  const {cacheableSchoolPath}=await fresh();
  for(const p of ['/api/v1/schooling/students','/api/v1/finance/reports/daily','/api/v1/settings/academic-years','/api/v1/personnel/summary'])expect(cacheableSchoolPath(p)).toBe(true);
  for(const p of ['/api/v1/auth/contexts','/api/v1/access','/api/v1/schooling/exports/students','/api/v1/import/students','/api/v1/notifications/stream','/api/v1/finance/receipts/1.pdf','/api/v1/platform/schools'])expect(cacheableSchoolPath(p)).toBe(false);
});

it('offline in a school: consulted pages come from the cache, writes are refused before the network', async()=>{
  const m=await fresh();
  m.rememberSchoolContext(school);
  const url=new URL('/api/v1/schooling/students',location.origin);
  await m.rememberPlatformRead(url,new Response(JSON.stringify({items:[{name:'Élève déjà consulté'}]}),{headers:{'Content-Type':'application/json'}}));
  m.setPlatformAuthState('OFFLINE_AUTHENTICATED_CACHED');Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>false}); /* vraie coupure : l'appareil n'a plus de réseau */
  const {resilientFetch}=await import('../src/platform/connectivity');
  expect(await (await resilientFetch('/api/v1/schooling/students')).json()).toEqual({items:[{name:'Élève déjà consulté'}]});
  await expect(resilientFetch('/api/v1/finance/cash/payments',{method:'POST',body:'{}'})).rejects.toMatchObject({code:'OFFLINE_READ_ONLY'});
  await expect(resilientFetch('/api/v1/schooling/families')).rejects.toMatchObject({code:'OFFLINE_NOT_CACHED'});
  expect(network).not.toHaveBeenCalled();
});

it('sign-out or a server revocation erases the school context and every cached read', async()=>{
  const m=await fresh();
  m.rememberSchoolContext(school);
  const url=new URL('/api/v1/schooling/students',location.origin);
  await m.rememberPlatformRead(url,new Response('{"items":[]}',{headers:{'Content-Type':'application/json'}}));
  m.clearPlatformContext();
  expect(localStorage.getItem('edusync.school.readonly-context')).toBeNull();
  m.rememberSchoolContext(school);                                                 // new namespace: the old read is gone
  expect(await m.cachedPlatformRead(url)).toBeNull();
  expect((await fresh()).restoreOfflineContext()?.kind).toBe('SCHOOL');
});


it('conserve FC et USD uniquement dans les classes autorisees', async()=>{
  const m=await fresh();
  m.rememberSchoolContext({...school,permissions:['students.read','students.account.read']});
  const {platformSnapshot}=await import('../src/offline/store');
  const {studentAccountScopePath}=await import('../src/offline/screen_copies');
  const scope=m.knownSchool()!.scope, year='annee-test', classId='classe-test';
  const id='11111111-1111-4111-8111-111111111111';
  const save=(path:string,body:unknown)=>platformSnapshot(scope,path,JSON.stringify(body),400);
  await save('/api/v1/schooling/students?limit=200&offset=0',
    {items:[{id,class_id:classId,academic_year_id:year}],has_more:false});
  for(const [currency,due,paid] of [['CDF',1500000,1000000],['USD',2500,1200]] as const){
    await save('/api/v1/finance/recovery/class-offline-pack?'+new URLSearchParams({class_id:classId,currency,year_id:year}),
      {currency,class_label:'Classe de recette',fees:[{label:'Minerval',periods:[{key:'mois',label:'Mois de recette'}]}],
        students:[{student_id:id,matricule:'M-1',student_name:'Eleve de recette',cells:{mois:[due,paid]}}]});
  }
  const account=new URL(`/api/v1/finance/reports/students/${id}/account`,location.origin);
  await save(studentAccountScopePath(year),{school_wide:false,classes:[{id:'autre-classe'}]});
  expect(await m.cachedPlatformRead(account)).toBeNull();
  await save(studentAccountScopePath(year),{school_wide:false,classes:[{id:classId}]});
  const response=await m.cachedPlatformRead(account);
  const data=await response?.json();
  expect(data?.class_copy_currencies).toEqual(['CDF','USD']);
  expect(data.summary.map((row:{currency:string;paid:string})=>[row.currency,row.paid])).toEqual([['CDF','10000.00'],['USD','12.00']]);
  expect(new Set(data.charges.map((row:{id:string})=>row.id)).size).toBe(2);
});


it('ouvre une fiche complète de la deuxième page dans la session qui a préparé la copie', async()=>{
  const m=await fresh();
  m.rememberSchoolContext({...school, permissions:['students.read']});
  const {studentDetailPageUrl,STUDENT_DETAIL_PAGE}=await import('../src/offline/directory');
  const id='22222222-2222-4222-8222-222222222222';
  const target=new URL('/api/v1/schooling/students/'+id,location.origin);
  const data={id,enrollments:[{id:'inscription-fictive'}],history:[{id:'mouvement-fictif'}]};
  const save=(offset:number, body:unknown)=>m.rememberPlatformRead(
    new URL(studentDetailPageUrl(offset),location.origin),
    new Response(JSON.stringify(body),{headers:{'Content-Type':'application/json'}}));
  await save(0,{items:[],offset:0,has_more:true});
  await save(STUDENT_DETAIL_PAGE,{items:[data],offset:STUDENT_DETAIL_PAGE,has_more:false});
  expect(await (await m.cachedPlatformRead(target))?.json()).toEqual(data);
  expect(await m.cachedPlatformRead(target,'autre-session')).toBeNull();
});


it('réserve le PDF local de la fiche au droit d’impression', async()=>{
  const m=await fresh();
  const {studentDocumentPageUrl,STUDENT_DOCUMENT_PAGE}=await import('../src/offline/directory');
  const id='33333333-3333-4333-8333-333333333333';
  const target=new URL('/api/v1/schooling/students/'+id+'/offline-copy',location.origin);
  const entry={id,data:'JVBERg=='};
  const save=(offset:number,body:unknown)=>m.rememberPlatformRead(
    new URL(studentDocumentPageUrl(offset),location.origin),
    new Response(JSON.stringify(body),{headers:{'Content-Type':'application/json'}}));
  m.rememberSchoolContext({...school,permissions:['students.read']});
  await save(0,{items:[entry],offset:0,has_more:false});
  expect(await m.cachedPlatformRead(target)).toBeNull();
  m.rememberSchoolContext({...school,permissions:['students.read','students.profile.print_pdf']});
  await save(0,{items:[],offset:0,has_more:true});
  await save(STUDENT_DOCUMENT_PAGE,{items:[entry],offset:STUDENT_DOCUMENT_PAGE,has_more:false});
  expect(await (await m.cachedPlatformRead(target))?.json()).toEqual(entry);
});


it('sépare l’année active, une année choisie, tout l’historique et les copies interrompues', async()=>{
  const m=await fresh();
  m.rememberSchoolContext({...school,permissions:['students.read']});
  const {directoryPageUrl}=await import('../src/offline/directory');
  const save=(year:Parameters<typeof directoryPageUrl>[1],items:unknown[],has_more=false)=>m.rememberPlatformRead(
    new URL(directoryPageUrl(0,year),location.origin),
    new Response(JSON.stringify({items,has_more}),{headers:{'Content-Type':'application/json'}}));
  await save({},[{id:'active',primary_responsible:'Parent de recette'}]);
  await save({academicYearId:'ancienne'},[{id:'ancien',primary_responsible:'Parent de recette'}]);
  await save({academicYearId:'vide'},[]);
  await save({academicYearId:'inachevee'},[{id:'partiel'}],true);
  await save({allYears:true},[{id:'historique',primary_responsible:'Parent de recette'}]);
  const load=(query:string)=>m.cachedPlatformRead(new URL('/api/v1/schooling/students?'+query,location.origin));
  expect((await (await load('q=parent'))?.json()).items.map((r:{id:string})=>r.id)).toEqual(['active']);
  expect((await (await load('q=parent&academic_year_id=ancienne'))?.json()).items.map((r:{id:string})=>r.id)).toEqual(['ancien']);
  expect((await (await load('q=parent&all_years=true'))?.json()).items.map((r:{id:string})=>r.id)).toEqual(['historique']);
  expect((await (await load('q=parent&academic_year_id=vide'))?.json()).items).toEqual([]);
  expect(await load('q=parent&academic_year_id=inachevee')).toBeNull();
});


it('filtre le registre local des inscriptions dans le périmètre d’export', async()=>{
  const m=await fresh();
  const {enrollmentRegisterCopyPath}=await import('../src/offline/screen_copies');
  const target=new URL('/api/v1'+enrollmentRegisterCopyPath('annee','secondaire','classe-2'),location.origin);
  const source=new URL('/api/v1'+enrollmentRegisterCopyPath('annee'),location.origin);
  const first={section_id:'secondaire',class_id:'classe-1',cells:['A']};
  const second={section_id:'secondaire',class_id:'classe-2',cells:['B']};
  const third={section_id:'primaire',class_id:'classe-2',cells:['C']};
  const save=()=>m.rememberPlatformRead(source,new Response(JSON.stringify({items:[first,second,third]}),
    {headers:{'Content-Type':'application/json'}}));
  m.rememberSchoolContext({...school,permissions:['students.read']});
  await save();
  expect(await m.cachedPlatformRead(target)).toBeNull();
  m.rememberSchoolContext({...school,permissions:['enrollments.export']});
  await save();
  expect(await (await m.cachedPlatformRead(target))?.json()).toEqual({items:[second]});
});


it('filtre les familles à exporter dans une copie dédiée, y compris par responsable', async()=>{
  const m=await fresh();
  const {familyPageUrl,FAMILY_PAGE}=await import('../src/offline/directory');
  const target=new URL('/api/v1/schooling/families/offline-export-rows?q=secondaire',location.origin);
  const record={cells:['FICTIF'],guardians:[{full_name:'Contact secondaire'}]};
  const save=(offset:number,items:unknown[],has_more:boolean)=>m.rememberPlatformRead(
    new URL(familyPageUrl(offset,true),location.origin),
    new Response(JSON.stringify({items,offset,has_more}),{headers:{'Content-Type':'application/json'}}));
  m.rememberSchoolContext({...school,permissions:['families.read']});
  await save(0,[record],false);
  expect(await m.cachedPlatformRead(target)).toBeNull();
  m.rememberSchoolContext({...school,permissions:['families.directory.export']});
  await save(0,[],true);
  expect(await m.cachedPlatformRead(target)).toBeNull();
  await save(FAMILY_PAGE,[record],false);
  expect(await (await m.cachedPlatformRead(target))?.json()).toMatchObject({items:[record]});
  // Owner, 2026-12-08: the printed letterhead (address, phone, e-mail) kept with the first page reaches the offline PDF.
  const identity={name:'École fictive',phone:'+243 990 000 000',email:'ecole@exemple.test'};
  await m.rememberPlatformRead(new URL(familyPageUrl(0,true),location.origin),
    new Response(JSON.stringify({items:[],offset:0,has_more:true,school:identity}),{headers:{'Content-Type':'application/json'}}));
  expect(await (await m.cachedPlatformRead(target))?.json()).toMatchObject({school:identity});
});
