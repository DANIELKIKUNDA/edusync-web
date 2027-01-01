import React, {useCallback, useEffect, useState} from 'react';
import {dismissBoot} from '../platform/boot';
import {NavGlyph} from '../platform/nav_icons';
import {act, type Child, day, forget, type Home, kept, prepare, read, type Read, Refused, said, takeWish, type Wish, wishOf} from './api';
import {type BellConfig, isOld, ring} from './bell';
import {Gate} from './gate';
import {HomeTab, MeTab, PaymentsTab, PresenceTab, ResultsTab} from './screens';

export type Tab = 'home' | 'payments' | 'results' | 'presence' | 'me';
const CHOSEN = 'edusync.parents.child';

/** Only what the school opened: a closed part has no button at all. */
export function tabsOf(child: Child | undefined): {key: Tab; label: string; icon: string}[] {
  const o = child?.opened;
  return [{key: 'home', label: 'Accueil', icon: 'home'}, ...(o?.payments ? [{key: 'payments' as Tab, label: 'Paiements', icon: 'receipt'}] : []),
    ...(o?.bulletins ? [{key: 'results' as Tab, label: 'Résultats', icon: 'star'}] : []),
    ...(o?.attendance || o?.conduct ? [{key: 'presence' as Tab, label: o.attendance ? 'Présences' : 'Conduite', icon: 'calendar'}] : []), {key: 'me', label: 'Moi', icon: 'user'}];
}

export function ParentApp({paper}: {paper: {phone: string; code: string} | null}) {
  const [home, setHome] = useState<Read<Home> | null>(() => {        // opens at once, then is refreshed: « Pas d’Internet » is said only when that reading failed
    const copy = paper ? null : kept<Home>('/home'); return copy && {...copy, old: false}; });
  const [out, setOut] = useState(!!paper), [error, setError] = useState('');
  const [childId, setChildId] = useState(() => { try { return localStorage.getItem(CHOSEN) ?? ''; } catch { return ''; } });
  const [tab, setTab] = useState<Tab>('home'), [wish, setWish] = useState<Wish | null>(takeWish);
  const leave = useCallback(() => { forget(); setHome(null); setTab('home'); setOut(true); }, []);
  const load = useCallback(async () => {
    setError('');
    try { const got = await read<Home>('/home'); setHome(got); setOut(false); if (!got.old) void prepare(got.data); }
    catch (e) { if (e instanceof Refused && e.status === 401) leave(); else setError(said(e)); }
  }, [leave]);
  useEffect(() => { if (!paper) void load(); }, [load, paper]);
  useEffect(() => { if (home || out || error) dismissBoot(); }, [home, out, error]);
  useEffect(() => {        // back on the screen, or the network is back: the news of the school
    const again = () => { if (document.visibilityState === 'visible' && !out) void load(); };
    const rung = (e: MessageEvent) => { if (!String(e.data?.type).startsWith('edusync-push')) return; if (e.data.type === 'edusync-push-open') setWish(wishOf(String(e.data.link))); again(); };
    document.addEventListener('visibilitychange', again); window.addEventListener('online', again); navigator.serviceWorker?.addEventListener('message', rung);
    return () => { document.removeEventListener('visibilitychange', again); window.removeEventListener('online', again); navigator.serviceWorker?.removeEventListener('message', rung); };
  }, [load, out]);
  useEffect(() => { if (isOld()) void read<BellConfig>('/push').then(c => ring(c.data, token => act('/push', 'PUT', {token}))).catch(() => undefined); }, []);
  useEffect(() => {        // the notification he touched: the right child, the right page
    if (!wish || out || !home?.data.children.some(c => c.id === wish.child)) return;
    setChildId(wish.child); setTab(t => { if (t === 'home' && wish.page !== 'home') history.pushState(null, ''); return wish.page as Tab; }); window.scrollTo(0, 0);
  }, [wish, out, home?.data.children.length]);
  // Android's back button returns to « Accueil » first, instead of leaving the application
  useEffect(() => { const back = () => setTab('home'); window.addEventListener('popstate', back); return () => window.removeEventListener('popstate', back); }, []);

  if (out) return <Gate paper={paper} onIn={() => { setOut(false); void load(); }}/>;
  if (!home) return error ? <main className="pp-gate"><div className="pp-box" role="alert"><h1>Impossible d’ouvrir</h1><p>{error}</p>
    <button type="button" className="pp-btn" onClick={() => void load()}>Réessayer</button></div></main> : <main className="pp-gate" aria-busy="true"/>;

  const children = home.data.children, child = children.find(c => c.id === childId) ?? children[0], tabs = tabsOf(child);
  const shown = tabs.some(t => t.key === tab) ? tab : 'home';
  const go = (t: Tab) => { if (t !== 'home' && shown === 'home') history.pushState(null, ''); setTab(t); setWish(null); window.scrollTo(0, 0); };
  const choose = (id: string) => { setChildId(id); try { localStorage.setItem(CHOSEN, id); } catch { /* private mode */ } };
  const page = {child, stamp: home.at, onOut: leave};
  return <div className="pp-app">
    <header className="pp-top">
      {children.length > 1 ? <div className="pp-children" role="group" aria-label="Choisir l’enfant">{children.map(c =>
        <button key={c.id} type="button" aria-pressed={c.id === child.id} onClick={() => choose(c.id)}><b>{firstName(c.full_name)}</b><small>{c.class_label}</small></button>)}</div>
        : child ? <div className="pp-one"><b>{child.full_name}</b><small>{child.class_label} · {child.school.name}</small></div> : <div className="pp-one"><b>EduSync Parents</b></div>}
    </header>
    {home.old && <p className="pp-old" role="status">Pas d’Internet. Informations du {day(new Date(home.at).toISOString())}.</p>}
    <main className="pp-main" key={`${child?.id}-${shown}-${wish?.receipt ?? ''}`}>
      {shown === 'me' ? <MeTab parent={home.data.parent} schools={[...new Set(children.map(c => c.school.name))]} onOut={leave}/>
        : !child ? <section className="pp-card"><h2>Aucun enfant à afficher</h2><p>L’école n’a plus d’élève inscrit cette année sous votre nom, ou elle n’utilise plus ce service. Parlez-en au secrétariat.</p></section>
        : shown === 'payments' ? <PaymentsTab {...page} open={wish?.child === child.id ? wish.receipt : ''}/> : shown === 'results' ? <ResultsTab {...page} onPay={child.opened.payments ? () => go('payments') : undefined}/>
        : shown === 'presence' ? <PresenceTab {...page}/> : <HomeTab {...page} go={go}/>}
    </main>
    <nav className="pp-bar" aria-label="Menu">{tabs.map(t => <button key={t.key} type="button" aria-current={shown === t.key ? 'page' : undefined} onClick={() => go(t.key)}>
      <span><NavGlyph g={t.icon} size={22}/></span><small>{t.label}</small></button>)}</nav>
  </div>;
}

/** School names are written « NOM POSTNOM Prénom »: the last word is the one the family uses. */
export const firstName = (full: string) => full.trim().split(/\s+/).pop() ?? full;
