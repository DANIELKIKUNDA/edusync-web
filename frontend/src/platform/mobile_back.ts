import {useEffect, useRef} from 'react';
/** Android/PWA back coordinator.
 * Browser/Android back closes the top transient layer before leaving the current business screen.
 * It never stores business data or tokens in history.state.
 */
const OVERLAY_SELECTOR='.es-me-backdrop,.mobileSheetBackdrop,.wizardBackdrop,.drawerBackdrop,.eduDialogBackdrop,.nestedModal';
let suppressOverlayPush=false;
let overlaySerial=0;

function visibleOverlays():HTMLElement[]{
  return Array.from(document.querySelectorAll<HTMLElement>(OVERLAY_SELECTOR)).filter(x=>x.offsetParent!==null || getComputedStyle(x).position==='fixed');
}
function closeTopOverlay():boolean{
  const overlays=visibleOverlays(); const top=overlays[overlays.length-1]; if(!top)return false;
  const close=top.querySelector<HTMLElement>('[aria-label="Fermer"],.drawerClose,.modalHead button,.mobileSheetHead button,.eduDialogClose');
  if(close){suppressOverlayPush=true;close.click();queueMicrotask(()=>{suppressOverlayPush=false});return true}
  return false;
}
export function installMobileBackCoordinator():()=>void{
  const onPop=()=>{ if(closeTopOverlay()) return; window.dispatchEvent(new CustomEvent('edusync:android-back',{detail:history.state||{}})); };
  const observer=new MutationObserver(()=>{
    if(suppressOverlayPush)return;
    const overlays=visibleOverlays();
    const depth=overlays.length;
    const currentDepth=Number(history.state?.edusyncOverlayDepth||0);
    if(depth>currentDepth){overlaySerial+=1;history.pushState({...history.state,edusyncOverlayDepth:depth,edusyncOverlay:overlaySerial,edusyncPushed:true},'')}
  });
  observer.observe(document.body,{childList:true,subtree:true});
  window.addEventListener('popstate',onPop);
  return()=>{observer.disconnect();window.removeEventListener('popstate',onPop)};
}
export function pushMobileScreen(scope:'school'|'platform',screen:string):void{
  const s=history.state||{};
  if(s.edusyncScope===scope&&s.edusyncScreen===screen&&!s.edusyncOverlayDepth)return;
  history.pushState({edusyncScope:scope,edusyncScreen:screen,edusyncPushed:true},'');
}
export function replaceMobileRoot(scope:'school'|'platform',screen:string):void{
  history.replaceState({edusyncScope:scope,edusyncScreen:screen},'');
}
const dirty=new WeakSet<HTMLFormElement>();
/** A form of the page has been edited and not submitted (used by the update notice before reloading). */
export function hasUnsavedForms():boolean{return Array.from(document.forms).some(f=>dirty.has(f)&&f.isConnected)}
export function installUnsavedFormGuard():()=>void{
  const mark=(e:Event)=>{const form=(e.target as HTMLElement|null)?.closest?.('form');if(form)dirty.add(form)};
  const clear=(e:Event)=>{if(e.target instanceof HTMLFormElement)dirty.delete(e.target)};
  const before=(e:BeforeUnloadEvent)=>{const any=Array.from(document.forms).some(f=>dirty.has(f));if(any){e.preventDefault();e.returnValue=''}};
  document.addEventListener('input',mark,true);document.addEventListener('change',mark,true);document.addEventListener('submit',clear,true);document.addEventListener('reset',clear,true);window.addEventListener('beforeunload',before);
  return()=>{document.removeEventListener('input',mark,true);document.removeEventListener('change',mark,true);document.removeEventListener('submit',clear,true);document.removeEventListener('reset',clear,true);window.removeEventListener('beforeunload',before)};
}

/* In-app back (owner 2026-12-06: « sur mobile il n'y a rien pour retourner en dehors du retour du téléphone »).
   Material 3 top app bar / Apple HIG navigation bar: on every screen below the home, the top-left control is a back
   arrow that returns to the PREVIOUS screen. It walks the very same history stack as the phone's back button (one
   back stack, never two behaviours); an iPhone installed app has no back button nor reliable swipe-back at all.
   Every entry EduSync pushes is marked edusyncPushed: when the current entry was not pushed by the app (opened from
   a notification or a link, after a reload), the fallback goes to the parent screen instead of leaving EduSync. */
export function canGoBackInApp():boolean{return !!history.state?.edusyncPushed}
export function appBack(fallback:()=>void):void{if(canGoBackInApp())history.back();else fallback()}

let layerSerial=0;
/** A screen opened INSIDE a module (document viewer, receipt preview, marking a class): it gets its own history entry,
 * so the phone's back button and the top-bar arrow close it (before: back left the whole module). Closing it from the
 * screen's own button consumes that entry. */
export function useBackLayer(open:boolean,close:()=>void):void{
  const closeRef=useRef(close);closeRef.current=close;
  useEffect(()=>{
    if(!open)return;
    layerSerial+=1;const id=layerSerial;
    history.pushState({...history.state,edusyncPushed:true,edusyncLayer:id},'');
    let popped=false;
    const onPop=()=>{if(history.state?.edusyncLayer!==id){popped=true;closeRef.current()}};
    window.addEventListener('popstate',onPop);
    return()=>{window.removeEventListener('popstate',onPop);if(!popped&&history.state?.edusyncLayer===id)history.back()};
  },[open]);
}
