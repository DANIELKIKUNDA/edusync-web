const CACHE='edusync-shell-2026-10-24-activation';
// The parents' portal has its own worker (/sw.js?parents, scope /parents): its own copy, its own files only, so that a phone
// used by a parent never downloads the staff's application, and neither worker erases the copy of the other.
const PARENTS=new URL(self.location.href).searchParams.has('parents');
const COPY=PARENTS?`parents-${CACHE}`:CACHE;
// « parents-files »: the bulletins a parent opened; no update erases them, only « Se déconnecter » (parents/api.ts).
const mine=key=>key!=='parents-files'&&key.startsWith('parents-')===PARENTS;
const SHELL=['/','/manifest.webmanifest','/boot-fallback.js','/icons/edusync-mark.svg','/icons/icon-192.png','/icons/badge-96.png'];
// Filled at build time (vite.config.ts, edusync-offline-precache): every hashed module of this build, so that the whole
// school app opens without network after one online visit. Empty in development.
const PRECACHE=[];
const PRECACHE_PARENTS=[];

// On a first visit, boot assets may finish loading before this worker takes
// control. The page supplies only the public, hashed asset URLs it has loaded.
self.addEventListener('message',event=>{
  if(event.data?.type==='PRECACHE_ALL'){event.waitUntil(precacheAll());return;}
  if(event.data?.type!=='CACHE_SHELL_ASSETS'||!Array.isArray(event.data.urls))return;
  const urls=event.data.urls.slice(0,100).filter(raw=>{
    try{const u=new URL(raw,self.location.origin);return u.origin===self.location.origin&&/^\/assets\/[^?#]+\.(m?js|css|woff2|svg|png)$/.test(u.pathname)&&!u.search;}catch{return false;}
  });
  event.waitUntil(caches.open(COPY).then(cache=>Promise.all(urls.map(async url=>{
    try{if(await cache.match(url))return;const r=await fetch(url,{credentials:'omit'});if(r.ok)await cache.put(url,r);}catch{/* retry on a future online load */}
  }))));
});

/* Update flow (audit 2026-11-01, standard « prompt for update » of installable apps — web.dev, Workbox):
   1. a new version installs IN THE BACKGROUND and downloads its whole app here, while the current version keeps working;
   2. it then WAITS: the open app is not swapped under the user's feet, the previous copy (and its offline modules) stays;
   3. the page shows « Nouvelle version disponible » only once this download is done; « Mettre à jour » sends
      EDUSYNC_SKIP_WAITING, the worker activates and the page reloads from this cache — instant, even on a weak network.
   First install (no previous worker): nothing to replace, it takes control at once as before. */
/* Complete or nothing (owner, 2026-12-28): a version REPLACES another only when every one of its files is on the device. A file
   that fails makes this installation fail; the files already received stay, the browser tries again later and only the
   missing ones are downloaded. Meanwhile the previous version keeps opening. DONE marks a complete copy. */
const DONE='/__edusync-complete';
self.addEventListener('install',event=>{
  event.waitUntil((async()=>{
    const cache=await caches.open(COPY);
    await cache.addAll(SHELL);
    const complete=await precacheInto(cache);
    const replacing=!PARENTS&&!!self.registration.active;             // parents: one single file, nothing can be half replaced
    if(!complete&&replacing)throw new Error('incomplete copy');
    if(!replacing)await self.skipWaiting();
  })());
});
// A server that answers a page instead of a module (deployment under way) must not be kept as that module.
// .mjs (the PDF reader): many servers do not know this ending; its type alone must never hold back a whole update.
const KIND={js:/javascript/,mjs:/javascript|octet-stream/,css:/css/,woff2:/font|octet-stream/,svg:/svg/,png:/png/};
function sound(url,r){const kind=KIND[url.split('.').pop()];return r.ok&&(!kind||kind.test(r.headers.get('Content-Type')||''));}
async function keep(cache,url){
  if(await cache.match(url,{ignoreVary:true}))return true;
  for(let i=0;i<2;i++)try{const r=await fetch(url,{credentials:'omit'});if(!sound(url,r))continue;await cache.put(url,r);return true}catch{/* second try, then the next installation */}
  return false;
}
/** Few downloads at a time: on a weak network they finish one after the other instead of all timing out together. */
async function precacheInto(cache){
  const todo=[...(PARENTS?PRECACHE_PARENTS:PRECACHE)];let complete=true;
  await Promise.all(Array.from({length:6},async()=>{for(let url=todo.shift();url;url=todo.shift())if(!await keep(cache,url))complete=false}));
  if(complete)await cache.put(DONE,new Response('1'));
  return complete;
}
async function precacheAll(){return precacheInto(await caches.open(COPY));}
const isComplete=async name=>!!await (await caches.open(name)).match(DONE);
/** The copies of this application on the device, this version first. */
async function copies(){const names=(await caches.keys()).filter(k=>k!==COPY&&/edusync-shell-/.test(k)&&mine(k));return [COPY,...names];}

self.addEventListener('activate',event=>{
  event.waitUntil(Promise.all([
    self.clients.claim(),
    // The previous copy goes only once this one can really replace it.
    isComplete(COPY).then(async ok=>{if(ok)await Promise.all((await caches.keys()).filter(k=>k!==COPY&&mine(k)).map(k=>caches.delete(k)))})
  ]));
});
/** The page of this version; the previous complete one if this copy has none. */
async function shell(request){
  for(const name of await copies()){
    if(name!==COPY&&!await isComplete(name))continue;
    const hit=await (await caches.open(name)).match('/');if(hit)return hit;
  }
  return fetch(request);
}
async function asset(request,path){
  const options={ignoreVary:path.startsWith('/assets/')};
  const own=await caches.open(COPY);const hit=await own.match(request,options);if(hit)return hit;
  try{
    const response=await fetch(request);
    if(response.type==='basic'&&sound(path,response)){void own.put(request,response.clone()).catch(()=>undefined)}
    if(response.ok)return response;
    return await fromOthers(request,options)||response;
  }catch(error){const other=await fromOthers(request,options);if(other)return other;throw error}
}
async function fromOthers(request,options){
  for(const name of (await copies()).slice(1)){const hit=await (await caches.open(name)).match(request,options);if(hit)return hit}
}

self.addEventListener('fetch',event=>{
  const request=event.request;
  if(request.method!=='GET') return;
  const url=new URL(request.url);

  // SECURITY / MULTI-TENANT: never cache API or authenticated responses in the shared
  // service-worker cache. Business offline data lives in the scoped IndexedDB layer.
  if(url.origin!==self.location.origin || url.pathname.startsWith('/api/') || ['/version.json','/health-api','/health'].includes(url.pathname) || request.cache==='no-store' || request.headers.has('Authorization')) return;

  if(request.mode==='navigate'){
    // App shell (audit 2026-11-01): the page opens from the device at once — no wait on a weak network, at start as after
    // « Mettre à jour ». Freshness comes from the update flow above. Network only if the device has no page yet.
    event.respondWith(shell(request).catch(()=>fetch(request)));
    return;
  }
  // Hashed public assets do not vary by identity or request Origin. Preview servers can add Vary: Origin; the copy uses
  // credential-free requests and must still serve these same immutable bytes offline.
  event.respondWith(asset(request,url.pathname));
});

// ---------------------------------------------------------------- Push (Firebase Cloud Messaging, data-only messages)
// EduSync displays push messages itself (no second service worker): title, short text and an internal link only.
// Firebase wraps data-only web push as {"data": {...}}; a plain payload is also accepted. Links are same-origin only.
self.addEventListener('push',event=>{
  let payload={};
  try{payload=event.data?event.data.json():{};}catch(_e){payload={};}
  const data=payload.data||payload;
  const title=String(data.title||'EduSync').slice(0,120);
  const body=String(data.body||'Ouvrez EduSync pour lire le message.').slice(0,240);
  const raw=String(data.link||(PARENTS?'/parents':'/'));
  const link=raw.startsWith('/')&&!raw.startsWith('//')?raw:PARENTS?'/parents':'/';
  event.waitUntil((async()=>{
    const windows=await self.clients.matchAll({type:'window',includeUncontrolled:true});
    windows.filter(c=>/^\/parents(\/|$)/.test(new URL(c.url).pathname)===PARENTS).forEach(c=>c.postMessage({type:'edusync-push',title,body,link}));   // foreground: in-app toast as well
    await self.registration.showNotification(title,{body,icon:'/icons/icon-192.png',badge:'/icons/badge-96.png',tag:data.message_id||undefined,data:{link},...(data.urgent?{requireInteraction:true,vibrate:[300,150,300,150,300]}:{})});
  })());
});

self.addEventListener('notificationclick',event=>{
  event.notification.close();
  const link=(event.notification.data&&event.notification.data.link)||(PARENTS?'/parents':'/');
  const target=new URL(link,self.location.origin);
  if(target.origin!==self.location.origin)return;
  event.waitUntil((async()=>{
    const windows=await self.clients.matchAll({type:'window',includeUncontrolled:true});
    for(const c of windows){const at=new URL(c.url);if(at.origin===self.location.origin&&/^\/parents(\/|$)/.test(at.pathname)===PARENTS&&'focus' in c){await c.focus();c.postMessage({type:'edusync-push-open',link:target.pathname+target.search});return;}}
    await self.clients.openWindow(target.href);
  })());
});

// Update notice (lot 2026-10): the page asks the waiting worker to take over before it reloads on the new version.
self.addEventListener('message',event=>{if(event.data?.type==='EDUSYNC_SKIP_WAITING')event.waitUntil(isComplete(COPY).then(ok=>ok&&self.skipWaiting()));});
