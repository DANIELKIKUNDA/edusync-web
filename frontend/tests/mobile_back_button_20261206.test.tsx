// @vitest-environment jsdom
// Owner, 2026-12-06: « sur mobile il n'y a rien pour retourner en dehors du retour du téléphone ». Every screen below the
// home shows « ‹ » at the top left (Material 3 / Apple HIG); it walks the SAME stack as the phone's back button and never
// leaves EduSync when the screen was opened directly (notification, link, reload).
import {afterEach,describe,expect,it,vi} from 'vitest';
import {act,cleanup,render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import React,{useState} from 'react';
import {appBack,canGoBackInApp,pushMobileScreen,replaceMobileRoot,useBackLayer} from '../src/platform/mobile_back';
import {AppShell} from '../src/platform/shell';
afterEach(()=>{cleanup();vi.restoreAllMocks()});
if(!window.matchMedia)(window as any).matchMedia=(q:string)=>({matches:false,media:q,addEventListener(){},removeEventListener(){},addListener(){},removeListener(){}});

const account={name:'Caissier',items:[]} as any;
const nav=[{key:'home',label:'Accueil',icon:'home',onSelect:()=>{},active:true}] as any;

describe('retour dans l’application',()=>{
  it('un écran ouvert par l’application revient à l’écran précédent (même pile que le téléphone)',()=>{
    replaceMobileRoot('school','home');
    expect(canGoBackInApp()).toBe(false);
    pushMobileScreen('school','students');
    expect(canGoBackInApp()).toBe(true);
    const back=vi.spyOn(history,'back').mockImplementation(()=>{});
    const parent=vi.fn();
    appBack(parent);
    expect(back).toHaveBeenCalledTimes(1);
    expect(parent).not.toHaveBeenCalled();
  });
  it('un écran ouvert directement (notification, lien) revient à l’accueil au lieu de quitter EduSync',()=>{
    replaceMobileRoot('school','finance');
    const back=vi.spyOn(history,'back').mockImplementation(()=>{});
    const parent=vi.fn();
    appBack(parent);
    expect(back).not.toHaveBeenCalled();
    expect(parent).toHaveBeenCalledTimes(1);
  });
});

describe('flèche « ‹ » de la barre du haut',()=>{
  it('présente sous l’accueil, absente sur l’accueil ; un toucher revient en arrière',async()=>{
    replaceMobileRoot('school','home');
    const parent=vi.fn();
    const {rerender}=render(<AppShell orgLabel="École" nav={nav} title="Accueil" account={account}><p>contenu</p></AppShell>);
    expect(screen.queryByRole('button',{name:'Retour'})).toBeNull();
    rerender(<AppShell orgLabel="École" nav={nav} title="Élèves" account={account} onBack={parent}><p>contenu</p></AppShell>);
    await userEvent.click(screen.getByRole('button',{name:'Retour'}));
    expect(parent).toHaveBeenCalledTimes(1);           // no app history here: the parent screen (the home)
  });
});

describe('écrans ouverts dans un module (visionneuse, aperçu du reçu, saisie des cotes)',()=>{
  function Viewer(){
    const [open,setOpen]=useState(false);
    useBackLayer(open,()=>setOpen(false));
    return open?<div><b>Aperçu ouvert</b><button onClick={()=>setOpen(false)}>Fermer l’aperçu</button></div>:<button onClick={()=>setOpen(true)}>Ouvrir</button>;
  }
  it('le retour du téléphone (ou la flèche) ferme l’écran au lieu de quitter le module',async()=>{
    replaceMobileRoot('school','finance');
    render(<Viewer/>);
    await userEvent.click(screen.getByRole('button',{name:'Ouvrir'}));
    expect(canGoBackInApp()).toBe(true);               // its own entry: the top-bar arrow goes back to the module
    act(()=>{history.replaceState({edusyncScope:'school',edusyncScreen:'finance'},'');window.dispatchEvent(new PopStateEvent('popstate'))});
    expect(screen.queryByText('Aperçu ouvert')).toBeNull();
    expect(screen.getByRole('button',{name:'Ouvrir'})).toBeTruthy();
  });
  it('fermé par son propre bouton : l’entrée ajoutée est consommée (pas de retour « vide » ensuite)',async()=>{
    replaceMobileRoot('school','finance');
    const back=vi.spyOn(history,'back').mockImplementation(()=>{});
    render(<Viewer/>);
    await userEvent.click(screen.getByRole('button',{name:'Ouvrir'}));
    await userEvent.click(screen.getByRole('button',{name:'Fermer l’aperçu'}));
    expect(back).toHaveBeenCalledTimes(1);
  });
});
