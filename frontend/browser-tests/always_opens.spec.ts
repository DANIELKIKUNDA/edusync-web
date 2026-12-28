import {test as base,expect,type BrowserContext,type Page} from '@playwright/test';
import {EduSyncServer,refused,school,user} from './server';
/* « EduSync doit toujours s'ouvrir » (propriétaire, 28/12/2026): the 14 situations, on the compiled app with its service worker,
   on a phone and on a computer. The device knows the app: it opens at once on what it knows, never on an error of start, never
   on words about a « session », and sends to the sign-in only when the server CONFIRMED that the access was withdrawn. */
base.skip(process.env.EDUSYNC_TEST_BUILD!=='1','needs the compiled app and its service worker');
const KEY='edusync.school.readonly-context';const OUT=`${process.env.EDUSYNC_TEST_OUTPUT||'test-results'}/toujours-ouvert`;
const DAY=24*3600_000;const FAST_MS=Number(process.env.EDUSYNC_FAST_MS||2000);
const FRIGHTENING=/session|révoqu|expiré|ne parvient pas/i;

const test=base.extend<{server:EduSyncServer}>({server:async({},use)=>{const s=await new EduSyncServer().start();await use(s);await s.stop()}});

/** Notes, as a person would read them, every sentence shown and the moment the start screen leaves. */
async function watched(context:BrowserContext){
  await context.addInitScript(()=>{
    const seen:string[]=[];const at=performance.now.bind(performance);const w=window as any;w.__seen=seen;w.__opened=0;
    const look=()=>{const b=document.getElementById('edusync-boot');if(!w.__opened&&document.getElementById('root')&&(!b||b.classList.contains('out')))w.__opened=at();
      const t=document.body?.innerText||'';for(const line of t.split('\n'))if(line.trim()&&!seen.includes(line.trim()))seen.push(line.trim())};
    new MutationObserver(look).observe(document,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['class']});
  });
}
const frightening=(p:Page)=>p.evaluate(src=>((window as any).__seen as string[]).filter(t=>new RegExp(src,'i').test(t)),FRIGHTENING.source);
const opened=(p:Page)=>p.evaluate(()=>(window as any).__opened as number);
const shell=(p:Page)=>p.locator('.es-shell');
const signIn=(p:Page)=>p.getByRole('heading',{name:'Connexion',exact:true});
const complete=(p:Page)=>expect.poll(()=>p.evaluate(async()=>{await navigator.serviceWorker.ready;if(!navigator.serviceWorker.controller)return 0;
  let n=0;for(const name of await caches.keys())n+=(await (await caches.open(name)).keys()).length;return n;}),{timeout:30_000}).toBeGreaterThan(90);

/** First visit, network and server fine: the device now knows the person, the school and the whole application. */
async function known(context:BrowserContext,server:EduSyncServer){
  await watched(context);
  const page=await context.newPage();await page.goto(server.url);
  await expect(shell(page)).toBeVisible();await expect.poll(()=>page.evaluate(k=>localStorage.getItem(k),KEY)).toContain(school.id);
  await complete(page);await page.close();
}
async function reopen(context:BrowserContext,server:EduSyncServer,later=0){
  await context.clock.install({time:new Date(Date.now()+later)});
  const page=await context.newPage();
  await page.goto(server.url);return page;
}
/** Open on the copy, quickly, and still calm long after (the former error came at 15 s, the session check gave up at 30 s). */
async function calm(page:Page,name:string){
  await expect(shell(page)).toBeVisible({timeout:5000});
  await expect(shell(page)).toContainText(school.name);
  expect(await opened(page)).toBeLessThan(FAST_MS);
  await page.clock.runFor(5000);await page.waitForTimeout(300);
  await page.screenshot({path:`${OUT}/${name}.png`});
  await page.clock.runFor(40_000);await page.waitForTimeout(500);
  expect(await frightening(page)).toEqual([]);
  await expect(shell(page)).toBeVisible();await expect(signIn(page)).toHaveCount(0);
}
/** An enrolment kept on the device while the server cannot be reached: nobody may ever erase it. */
async function kept(page:Page){
  return page.evaluate(async()=>{const r=await fetch('/api/v1/schooling/enrollment-dossiers',{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID(),Authorization:'Bearer offline-display-only'},body:'{"full_name":"Élève en attente"}'});return (await r.json()).offline_queued===true});
}
const waiting=(page:Page)=>page.evaluate(async()=>{let n=0;for(const d of await indexedDB.databases()){if(!d.name||!/outbox/i.test(d.name))continue;
  n+=await new Promise<number>(ok=>{const o=indexedDB.open(d.name!);o.onsuccess=()=>{const db=o.result;const names=[...db.objectStoreNames].filter(s=>/request/i.test(s));if(!names.length){db.close();return ok(0)}
    const c=db.transaction(names[0]).objectStore(names[0]).count();c.onsuccess=()=>{db.close();ok(c.result)}}})}return n});

for(const [device,use] of Object.entries({telephone:{viewport:{width:360,height:740},isMobile:true,hasTouch:true,userAgent:'Mozilla/5.0 (Linux; Android 14; SM-A155F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36'},ordinateur:{viewport:{width:1280,height:800}}}))test.describe(device,()=>{
  test.use(use);const n=(x:string)=>`${device}-${x}`;

  test('01 réseau coupé : ouverture immédiate sur la copie',async({context,server})=>{
    await known(context,server);await context.setOffline(true);
    const page=await reopen(context,server);await calm(page,n('01-reseau-coupe'));
    await expect(page.locator('.es-status').first()).toContainText('Hors ligne');
    await expect(page.getByText('Vos inscriptions sont gardées et partiront seules.')).toBeVisible();                 // the words of this person
    expect((await page.locator('.sp-offline').boundingBox())!.height).toBeLessThan(60);                               // two lines, never a block
  });
  test('02 réseau très lent : 20 s de latence',async({context,server})=>{
    await known(context,server);server.api={delay:20_000,body:{}};
    await calm(await reopen(context,server),n('02-tres-lent'));
  });
  test('03 le serveur ne répond jamais',async({context,server})=>{
    await known(context,server);server.refresh=()=>({silent:true});
    await calm(await reopen(context,server),n('03-serveur-muet'));
  });
  for(const status of [502,503,504])test(`04 serveur en panne (${status})`,async({context,server})=>{
    await known(context,server);server.api={status,body:{detail:'panne'}};
    await calm(await reopen(context,server),n(`04-panne-${status}`));
  });
  test('05 renouvellement repris après la veille (409 puis 200)',async({context,server})=>{
    await known(context,server);const from=server.refreshes;
    server.refresh=k=>k===from+1?{status:409,headers:{'X-EduSync-Session':'STALE_REFRESH'},body:{detail:{code:'STALE_REFRESH'}}}:{body:{access_token:'t2',scope:'SCHOOL',school,user,permissions:['settings.read','personnel.read','enrollments.create']}};
    await calm(await reopen(context,server),n('05-repris'));expect(server.refreshes).toBeGreaterThan(from+1);
  });
  for(const code of ['COOKIE_MISSING','SESSION_NOT_FOUND'])test(`06 ${code} : la copie reste, reconnexion proposée discrètement`,async({context,server})=>{
    await known(context,server);server.refresh=()=>refused(code);
    const page=await reopen(context,server);await calm(page,n(`06-${code.toLowerCase()}`));
    expect(await kept(page)).toBe(true);expect(await waiting(page)).toBe(1);
    await page.getByRole('button',{name:'Se reconnecter'}).click();
    await expect(page.getByRole('heading',{name:'Connexion'})).toBeVisible();
    expect(await page.evaluate(k=>localStorage.getItem(k),KEY)).toContain(school.id);expect(await waiting(page)).toBe(1);
    await page.getByRole('button',{name:'Continuer sans me reconnecter'}).click();await expect(shell(page)).toBeVisible();
    expect(await frightening(page)).toEqual([]);
  });
  for(const [who,id,same] of [['la même personne retrouve son écran',user.id,true],['une autre personne reçoit des écrans neufs','33333333-3333-4333-8333-333333333333',false]] as const)
    test(`06 reconnexion : ${who}`,async({context,server})=>{
      await known(context,server);server.refresh=()=>refused('COOKIE_MISSING');
      const page=await reopen(context,server);await expect(page.getByRole('button',{name:'Se reconnecter'})).toBeVisible();
      await shell(page).evaluate(e=>e.setAttribute('data-left-open','1'));
      const answer={body:{access_token:'t4',scope:'SCHOOL',school,user:{...user,id},permissions:['settings.read','personnel.read','enrollments.create']}};
      server.login=()=>{server.refresh=()=>answer;return answer};      // the server knows the browser from here on, not before
      await page.getByRole('button',{name:'Se reconnecter'}).click();
      await page.getByPlaceholder('nom@ecole.cd').fill('recette@example.test');await page.locator('input[type=password]').fill('valeur-de-test');
      await page.getByRole('button',{name:'Se connecter',exact:true}).click();
      await expect(signIn(page)).toHaveCount(0);await expect(shell(page)).toBeVisible();
      await expect(page.locator('[data-left-open]')).toHaveCount(same?1:0);
      await expect(page.getByRole('button',{name:'Se reconnecter'})).toHaveCount(0);
    });
  for(const [code,sentence] of [['PASSWORD_CHANGED',/mot de passe a été changé/i],['ACCOUNT_DISABLED',/compte a été désactivé/i],['ACCESS_CHANGED',/accès a été modifié par l’administrateur/i],['SCHOOL_SUSPENDED',/accès de votre école est suspendu/i],['SESSION_REVOKED',/déconnecté/i]] as const)
    test(`07 ${code} : retour à la connexion avec une phrase humaine`,async({context,server})=>{
      await known(context,server);server.refresh=()=>refused(code);
      const page=await reopen(context,server);
      await expect(signIn(page)).toBeVisible();await expect(page.getByText(sentence)).toBeVisible();
      expect(await page.evaluate(k=>localStorage.getItem(k),KEY)).toBeNull();
      await page.waitForTimeout(500);await page.screenshot({path:`${OUT}/${n(`07-${code.toLowerCase()}`)}.png`});
    });
  for(const days of [3,8,29])test(`08 ${days} jours sans réseau : ouverture sur la copie`,async({context,server})=>{
    await known(context,server);await context.setOffline(true);
    await calm(await reopen(context,server,days*DAY),n(`08-${days}-jours`));
  });
  test('09 trois jours plus tard, le réseau revient : reprise silencieuse',async({context,server})=>{
    await known(context,server);const from=server.refreshes;await context.setOffline(true);
    const page=await reopen(context,server,3*DAY);await calm(page,n('09-trois-jours-coupe'));
    await context.setOffline(false);await page.clock.runFor(10_000);
    await expect.poll(async()=>{await page.clock.runFor(2000);return server.refreshes}).toBeGreaterThan(from);
    await calm(page,n('09-trois-jours-retour'));
  });
  test('10 mise à jour incomplète : l’ancienne version reste, puis la nouvelle s’active complète',async({context,server})=>{
    await known(context,server);server.second=true;server.missing=true;
    const page=await context.newPage();await page.goto(server.url);await expect(shell(page)).toBeVisible();
    const version=()=>page.evaluate(()=>document.querySelector('meta[name=edusync-version]')?.getAttribute('content')??'first');
    await page.evaluate(async()=>{await (await navigator.serviceWorker.getRegistration())?.update().catch(()=>undefined)});await page.waitForTimeout(3000);
    expect(await page.evaluate(async()=>!!(await navigator.serviceWorker.getRegistration())?.waiting)).toBe(false);   // nothing incomplete is offered
    await expect(page.getByText('Nouvelle version disponible')).toHaveCount(0);
    await page.reload();await expect(shell(page)).toBeVisible();expect(await version()).toBe('first');
    await context.setOffline(true);await page.reload();await expect(shell(page)).toBeVisible();await context.setOffline(false);
    server.missing=false;await page.evaluate(async()=>{await (await navigator.serviceWorker.getRegistration())?.update()});
    await expect.poll(()=>page.evaluate(async()=>!!(await navigator.serviceWorker.getRegistration())?.waiting),{timeout:20_000}).toBe(true);
    await page.evaluate(async()=>{const r=await navigator.serviceWorker.getRegistration();const done=new Promise(ok=>navigator.serviceWorker.addEventListener('controllerchange',ok,{once:true}));r!.waiting!.postMessage({type:'EDUSYNC_SKIP_WAITING'});await done});
    await context.setOffline(true);await page.reload();await expect(shell(page)).toBeVisible();expect(await version()).toBe('second');
    expect(await frightening(page)).toEqual([]);
  });
  test('11 stockage vidé, réseau lent : connexion ou reprise silencieuse, jamais l’erreur de démarrage',async({context,server})=>{
    await known(context,server);server.refresh=()=>({delay:9000,body:{access_token:'t3',scope:'SCHOOL',school,user,permissions:['settings.read','personnel.read']}});
    const page=await context.newPage();await page.addInitScript(()=>{localStorage.clear();sessionStorage.clear()});await page.goto(server.url);
    await expect(signIn(page)).toBeVisible({timeout:6000});await page.screenshot({path:`${OUT}/${n('11-connexion-en-attendant')}.png`});
    await expect(shell(page)).toBeVisible({timeout:12_000});expect(await frightening(page)).toEqual([]);
  });
  test('12 toute première ouverture sans le code : texte calme, nouvelle tentative automatique',async({context,server})=>{
    await watched(context);server.assets=false;
    const page=await context.newPage();await page.goto(server.url);
    await expect(page.getByText('Encore un instant…')).toBeVisible({timeout:5000});await page.waitForTimeout(900);await page.screenshot({path:`${OUT}/${n('12-premiere-fois')}.png`});
    expect(await frightening(page)).toEqual([]);
    server.assets=true;await expect(shell(page)).toBeVisible({timeout:25_000});            // nobody touched the screen
  });
  test('13 deux fenêtres ouvertes en même temps',async({context,server})=>{
    await known(context,server);const ok=server.refresh;const from=server.refreshes;server.refresh=k=>({...ok(k),delay:400});
    await context.clock.install({time:new Date()});
    const [a,b]=[await context.newPage(),await context.newPage()];await Promise.all([a,b].map(p=>p.goto(server.url)));
    await Promise.all([a,b].map(p=>expect(shell(p)).toBeVisible()));
    for(const p of [a,b])await p.evaluate(()=>window.dispatchEvent(new Event('edusync:session-retry')));
    await expect.poll(()=>server.refreshes).toBeGreaterThanOrEqual(from+2);await a.waitForTimeout(1500);
    expect(server.together).toBe(1);                                    // one renewal at a time for the whole browser
    await calm(a,n('13-fenetre-a'));await calm(b,n('13-fenetre-b'));
  });
  test('14 téléphone en veille une heure, puis réveil',async({context,server})=>{
    await known(context,server);const page=await reopen(context,server);await expect(shell(page)).toBeVisible();
    const cdp=await context.newCDPSession(page);await cdp.send('Page.setWebLifecycleState',{state:'frozen'});await cdp.send('Page.setWebLifecycleState',{state:'active'});
    await page.clock.fastForward(3600_000);await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
    await calm(page,n('14-reveil'));
  });
});
