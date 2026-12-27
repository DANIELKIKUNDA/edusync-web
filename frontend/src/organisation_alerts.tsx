import React, {useCallback, useEffect, useState} from 'react';
import {Card, some, Waiting} from './organisation_figures';
import {friendlyError, shownMessage} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {alertsSeen, keepPhone, organisationAlerts, phoneConfig, silencePhone, type Alert, type Alerts} from './platform/organisations_api';
import {canRing, phoneBell, type BellConfig} from './platform/phone_bell';
import './organisation_figures.css';

/* The alerts of an organisation (owner, 2026-12-27): EduSync compares the schools every morning. Each line says the school, the
   figure, the comparison, and opens the school where the figure is. */
const phone = phoneBell('edusync.organisation.bell', 'EduSync');
const day = (iso: string) => new Date(iso.length === 10 ? `${iso}T12:00:00` : iso).toLocaleDateString('fr-FR', {day: 'numeric', month: 'long'});
const EVERY = 10 * 60_000;

/** True once when EduSync was opened by touching the notification. */
export function wantsAlerts(): boolean {
  let kept = ''; try { kept = sessionStorage.getItem('edusync.pending.push') ?? ''; } catch { /* private mode */ }
  const here = location.search.includes('page=alertes');
  if (here) history.replaceState(null, '', location.pathname);
  if (kept.includes('page=alertes')) { try { sessionStorage.removeItem('edusync.pending.push'); } catch { /* private mode */ } return true; }
  return here;
}

export function useAlerts(token: string) {
  const [data, setData] = useState<Alerts | null>(null); const [error, setError] = useState(''); const [turn, setTurn] = useState(0);
  const again = useCallback(() => setTurn(t => t + 1), []);
  useEffect(() => {
    const ctl = new AbortController();
    organisationAlerts(token, ctl.signal).then(d => { setData(d); setError(''); }).catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); });
    return () => ctl.abort();
  }, [token, turn]);
  useEffect(() => {
    const back = () => { if (document.visibilityState === 'visible') again(); };
    const timer = window.setInterval(back, EVERY); document.addEventListener('visibilitychange', back);
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', back); };
  }, [again]);
  useEffect(() => { if (phone.isOld()) void phoneConfig(token).then(c => phone.ring(c, t => keepPhone(token, t))).catch(() => undefined); }, [token]);
  const seen = useCallback(async () => { try { await alertsSeen(token); setData(d => d && {...d, unseen: 0}); } catch { /* said again next time */ } }, [token]);
  return {data, error, again, seen};
}

export function AlertsBell({count, onOpen}: {count: number; onOpen: () => void}) {
  return <span className="es-account"><button type="button" className="es-icon-btn" aria-label={count ? `Alertes, ${some(count, 'nouvelle')}` : 'Alertes'} onClick={onOpen}><NavGlyph g="bell" size={18}/>
    {count > 0 && <span className="es-badge" aria-hidden="true">{count > 9 ? '9+' : count}</span>}</button></span>;
}

export function AlertsGlance({alerts, onOpen}: {alerts: Alerts | null; onOpen: () => void}) {
  if (!alerts?.open.length) return null;
  const urgent = alerts.open.filter(a => a.urgent).length; const rest = alerts.open.length - urgent;
  return <button type="button" className={`of-alerts${urgent ? ' is-urgent' : ''}`} onClick={onOpen}><NavGlyph g="bell" size={20}/>
    <span><b>{[urgent ? some(urgent, 'alerte urgente', 'alertes urgentes') : '', rest ? `${rest} à surveiller` : ''].filter(Boolean).join(' · ')}</b><small>{[...new Set(alerts.open.map(a => a.school.name))].slice(0, 3).join(', ')}</small></span><NavGlyph g="eye" size={16}/></button>;
}

export function AlertsPage({token, alerts, onSchool}: {token: string; alerts: ReturnType<typeof useAlerts>; onSchool: (id: string, part: 'counts' | 'money') => void}) {
  const {data, error, again, seen} = alerts; const ready = !!data;
  useEffect(() => { if (ready) void seen(); }, [ready, seen]);
  if (!data) return <Waiting error={error} again={again}/>;
  const urgent = data.open.filter(a => a.urgent), rest = data.open.filter(a => !a.urgent);
  const rows = (list: Alert[]) => <ul className="of-watch">{list.map(a => <li key={a.id} className={a.urgent ? '' : 'is-soft'}><button type="button" onClick={() => onSchool(a.school.id, a.opens)}><NavGlyph g={a.urgent ? 'alert' : 'info'} size={18}/>
    <span><b>{a.title}{a.new && <em className="of-new">Nouveau</em>}</b><small className="of-where">{a.school.name}</small><small>{a.body}</small><small>Depuis le {day(a.since)}</small><i className="of-go">Voir l’école</i></span></button></li>)}</ul>;
  return <div className="of-page">
    <p className="sc-hint">{data.checked_at ? `EduSync compare vos écoles chaque matin. Dernière comparaison : le ${day(data.checked_at)}.` : 'EduSync compare vos écoles chaque matin. La première comparaison n’est pas encore faite.'}</p>
    {data.checked_at && !data.open.length && <p className="of-calm"><NavGlyph g="check" size={16}/>Rien à signaler dans vos écoles.</p>}
    {urgent.length > 0 && <Card title="Urgent">{rows(urgent)}</Card>}
    {rest.length > 0 && <Card title="À surveiller">{rows(rest)}</Card>}
    <PhoneCard token={token}/>
    {data.settled.length > 0 && <Card title="Réglé ces derniers jours"><ul className="of-lines">{data.settled.map(a => <li key={a.id} className="of-line"><div><span><b>{a.title}</b><small>{a.school.name} · réglé le {day(a.settled_on!)}</small></span><NavGlyph g="check" size={16}/></div></li>)}</ul></Card>}
  </div>;
}

function PhoneCard({token}: {token: string}) {
  const [cfg, setCfg] = useState<BellConfig | null>(null), [on, setOn] = useState(phone.rings), [busy, setBusy] = useState(false), [error, setError] = useState('');
  useEffect(() => { if (!canRing()) return; const ctl = new AbortController(); phoneConfig(token, ctl.signal).then(setCfg).catch(() => undefined); return () => ctl.abort(); }, [token]);
  if (!cfg || !cfg.provider || cfg.provider === 'disabled') return null;
  const run = async (work: () => Promise<void>, next: boolean) => { setBusy(true); setError(''); try { await work(); setOn(next); } catch (e) { setError(shownMessage(e)); } finally { setBusy(false); } };
  return <Card title={on ? 'Cet appareil vous avertit' : 'Soyez averti sur cet appareil'} hint="Tout de suite quand c’est urgent. Le reste, une fois par semaine, le lundi matin.">
    {on ? <button type="button" className="sc-btn of-wide" disabled={busy} onClick={() => void run(async () => { await silencePhone(token); phone.quiet(); }, false)}>Ne plus m’avertir ici</button>
      : <button type="button" className="sc-btn sc-btn-primary of-wide" disabled={busy} onClick={() => void run(() => phone.ring(cfg, t => keepPhone(token, t)), true)}>{busy ? 'Un instant…' : 'M’avertir ici'}</button>}
    {error && <p className="es-alert es-alert-bad" role="alert">{error}</p>}</Card>;
}
