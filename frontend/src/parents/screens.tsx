import React, {lazy, Suspense, useEffect, useRef, useState} from 'react';
import {installApp, useInstallPrompt} from '../platform/install_prompt';
import {act, changePassword, type Child, type Column, type Conduct, count, day, type Fee, type Homework, type HomeworkDay, isoToday, kept, type Letter, money, type News, paper, type Payment, type Payments, type Presence, read, type Read, Refused, type Results, said, signOut, sums} from './api';
import {firstName, type Tab} from './app';
import {type BellConfig, canRing, quiet, ring, rings} from './bell';

type Page = {child: Child; stamp: number; onOut: () => void};

/** One part of one child: the copy of this phone at once, then the school's answer. */
function Part<T>({child, part, stamp, onOut, children}: Page & {part: string; children: (data: T) => React.ReactNode}) {
  const path = `/children/${child.id}/${part}`;
  const [got, setGot] = useState<Read<T> | null>(() => kept<T>(path)), [error, setError] = useState(''), [again, setAgain] = useState(0);
  useEffect(() => {
    let live = true; setError('');
    read<T>(path).then(r => { if (live) setGot(r); }).catch(e => {
      if (!live) return;
      if (e instanceof Refused && e.status === 401) onOut(); else { if (e instanceof Refused) setGot(null); setError(said(e)); }
    });
    return () => { live = false; };
  }, [path, stamp, again, onOut]);
  if (got) return <>{children(got.data)}</>;
  return error ? <section className="pp-card" role="alert"><p>{error}</p><button type="button" className="pp-btn pp-soft" onClick={() => setAgain(n => n + 1)}>Réessayer</button></section>
    : <div className="pp-wait" aria-label="Chargement"><i/><i/><i/></div>;
}

export function HomeTab({go, ...page}: Page & {go: (t: Tab) => void}) {
  const name = firstName(page.child.full_name);
  return <><h1>Comment va {name} ?</h1>
    <Bell/>
    <Letters stamp={page.stamp}/>
    {page.child.opened.homework && <Part<Homework> {...page} part="homework">{d => <Tasks {...d}/>}</Part>}
    <Part<{items: News[]}> {...page} part="news">{({items}) => items.length === 0
      ? <section className="pp-card"><h2>Rien de nouveau</h2><p>Les nouvelles de l’école s’afficheront ici.</p></section>
      : <div className="pp-news">{items.map((n, i) => n.kind === 'LATE' ? <Line key={i} tone="bad" title={`À payer : ${sums(n.amounts)}`} text={n.labels.join(', ')} onOpen={() => go('payments')}/>
        : n.kind === 'PAID' ? <Line key={i} tone="good" title={`Reçu par l’école : ${money(n.payment)}`} text={`${day(n.payment.paid_at)} · ${n.payment.for.join(', ')}`} onOpen={() => go('payments')}/>
        : n.kind === 'RESULTS' ? <Line key={i} tone="info" title={`Résultats : ${n.label}`} text="Voir les points et les conseils" onOpen={() => go('results')}/>
        : <Line key={i} tone={n.justified ? 'info' : 'warn'} title={n.kind === 'ABSENT' ? `${name} était absent(e) ${day(n.day)}` : `${name} est arrivé(e) en retard ${day(n.day)}`}
            text={n.justified ? 'Motif connu de l’école' : n.kind === 'ABSENT' ? 'L’école ne connaît pas le motif. Dites-le au secrétariat.' : 'Aidez votre enfant à partir plus tôt.'} onOpen={() => go('presence')}/>)}</div>}</Part></>;
}
/** What is to be done at home, the nearest day first. Nothing given: nothing shown. */
function Tasks({tomorrow, to_do, over}: Homework) {
  const now = isoToday(), next = to_do.filter(d => d.due_on > now), past = [...to_do.filter(d => d.due_on <= now), ...over];     // an old copy, without Internet
  if (!next.length && !past.length) return null;
  const list = (days: HomeworkDay[]) => days.map(d => <div key={d.due_on} className="pp-task"><h3>Pour {d.due_on === tomorrow && tomorrow > now ? 'demain' : day(d.due_on)}</h3>
    <ul className="pp-list">{d.tasks.map((t, i) => <li key={i}><span><b>{t.course}</b><p>{t.body}</p></span></li>)}</ul></div>);
  return <section className={`pp-card ${next.length ? 'pp-warn' : ''}`}><h2>Devoirs à la maison</h2>{next.length ? list(next) : <p>Aucun devoir à faire pour le moment.</p>}
    {past.length > 0 && <details><summary>Devoirs passés</summary>{list(past)}</details>}</section>;
}
/** What a person of the school wrote: shown whole, whichever child is chosen, until the parent says he read it. */
function Letters({stamp}: {stamp: number}) {
  const [items, setItems] = useState<Letter[]>(() => kept<{items: Letter[]}>('/letters')?.data.items ?? []), [error, setError] = useState('');
  useEffect(() => { let live = true; read<{items: Letter[]}>('/letters').then(r => { if (live) setItems(r.data.items); }).catch(() => undefined); return () => { live = false; }; }, [stamp]);
  const done = async (id: string) => { setError(''); try { await act(`/letters/${id}/read`, 'POST'); setItems(l => l.map(x => x.id === id ? {...x, read: true} : x)); } catch (e) { setError(said(e)); } };
  const unread = items.filter(l => !l.read), old = items.filter(l => l.read);
  return <>
    {unread.map(l => <section key={l.id} className={`pp-card pp-letter ${l.kind !== 'MESSAGE' ? 'pp-warn' : ''}`}><h2>{l.title}</h2><small>{l.school} · {day(l.sent_at)}</small><p>{l.body}</p>
      <button type="button" className="pp-btn" onClick={() => void done(l.id)}>J’ai lu</button></section>)}
    {error && <p className="pp-error" role="alert">{error}</p>}
    {old.length > 0 && <section className="pp-card"><details><summary>Messages déjà lus ({old.length})</summary><ul className="pp-list">{old.map(l => <li key={l.id}><span className="pp-letter"><b>{l.title}</b>
      <small>{l.school} · {day(l.sent_at)}</small><p>{l.body}</p></span></li>)}</ul></details></section>}</>;
}

const LATER = 'edusync.parents.bell.later', WEEK = 7 * 86_400_000;
const postponed = () => { try { return Date.now() - Number(localStorage.getItem(LATER) || 0) < WEEK; } catch { return false; } };
const isApple = () => /iPhone|iPad/.test(navigator.userAgent);
/** The first thing on the home page until this phone rings: a parent does not open the application every day (owner, 2026-12-29). */
function Bell({always}: {always?: boolean}) {
  const [cfg, setCfg] = useState<BellConfig | null>(null), [on, setOn] = useState(rings), [busy, setBusy] = useState(false), [error, setError] = useState(''), [later, setLater] = useState(() => !always && postponed());
  useEffect(() => { if (canRing()) read<BellConfig>('/push').then(r => setCfg(r.data)).catch(() => undefined); }, []);
  if (later) return null;
  if (!canRing()) return !always ? null : 'Notification' in window && Notification.permission === 'denied'
    ? <section className="pp-card pp-warn"><h2>Ce téléphone ne vous avertit pas</h2><p>Les notifications d’EduSync Parents sont bloquées. Ouvrez les réglages du téléphone, puis autorisez-les.</p></section>
    : isApple() ? <section className="pp-card pp-warn"><h2>Être averti sur iPhone</h2><p>Dans Safari, touchez « Partager », puis « Sur l’écran d’accueil ». Ouvrez ensuite EduSync Parents depuis cet écran et revenez ici.</p></section> : null;
  if (!cfg || cfg.provider === 'disabled' || (on && !always)) return null;
  const putOff = () => { try { localStorage.setItem(LATER, String(Date.now())); } catch { /* private mode */ } setLater(true); };
  const run = async (work: () => Promise<void>, next: boolean) => { setBusy(true); setError(''); try { await work(); setOn(next); } catch (e) { setError(said(e)); } finally { setBusy(false); } };
  return <section className={`pp-card ${on ? '' : 'pp-ring'}`}><h2>{on ? 'Ce téléphone vous avertit' : 'Soyez averti tout de suite'}</h2><p>Votre téléphone sonne, même si EduSync est fermé : paiement reçu, communiqué, invitation, absence ou retard.</p>
    {on ? <button type="button" className="pp-btn pp-soft" disabled={busy} onClick={() => void run(async () => { await act('/push', 'DELETE'); quiet(); }, false)}>Ne plus m’avertir ici</button>
      : <button type="button" className="pp-btn" disabled={busy} onClick={() => void run(() => ring(cfg, token => act('/push', 'PUT', {token})), true)}>{busy ? 'Un instant…' : 'M’avertir sur ce téléphone'}</button>}
    {!on && !always && <button type="button" className="pp-btn pp-soft" disabled={busy} onClick={putOff}>Plus tard</button>}
    {error && <p className="pp-error" role="alert">{error}</p>}</section>;
}

const Line = ({tone, title, text, onOpen}: {tone: string; title: string; text: string; onOpen: () => void}) =>
  <button type="button" className={`pp-line pp-${tone}`} onClick={onOpen}><b>{title}</b><span>{text}</span><em>Voir</em></button>;

export function PaymentsTab({open = '', ...page}: Page & {open?: string}) {
  return <><h1>Paiements</h1><Part<Payments> {...page} part="payments">{d => {
    const of = (...s: Fee['state'][]) => d.fees.filter(f => s.includes(f.state));
    return <>
      <section className={`pp-card pp-sum ${d.late.length ? 'pp-bad' : 'pp-good'}`}>{d.late.length ? <><span>En retard</span><strong>{sums(d.late)}</strong><p>{d.late_labels.join(', ')}</p></>
        : <><strong>Aucun retard</strong><p>Tous les mois passés sont payés. Merci.</p></>}
        {d.now.length > 0 && <p className="pp-now">À payer ce mois-ci : <b>{sums(d.now)}</b></p>}</section>
      <Fees title="À payer" list={of('LATE', 'NOW')}/>
      <section className="pp-card"><h2>Reçus de l’école</h2>{d.payments.length === 0 ? <p>Aucun paiement enregistré cette année.</p> : <ul className="pp-list">{d.payments.map((p, i) => <Receipt key={p.id ?? i} p={p} page={page} open={!!p.id && p.id === open}/>)}</ul>}
        <p className="pp-note">Un paiement qui n’est pas ici n’est pas arrivé à la caisse. Demandez toujours le reçu.</p></section>
      <Fees title="Plus tard" list={of('LATER')} folded/><Fees title="Déjà payé" list={of('PAID')} folded/>
    </>;
  }}</Part></>;
}
const Receipt = ({p, page, open}: {p: Payment; page: Page; open: boolean}) => <li className={`pp-receipt ${p.cancelled ? 'pp-off' : ''}`}><div><span><b>{money(p)}</b><small>{p.for.join(', ') || 'Paiement'}</small></span>
  <span className="pp-end"><small>{day(p.paid_at)}</small><small>{p.cancelled ? 'Reçu annulé' : `Reçu ${p.receipt}`}</small></span></div>
  {p.id && !p.cancelled && <Paper path={`/children/${page.child.id}/receipts/${p.id}.pdf`} onOut={page.onOut} open={open} slip words={{see: 'Voir le reçu', close: 'Fermer le reçu', old: 'Pas d’Internet : voici le reçu gardé sur ce téléphone.', file: `recu-${p.receipt}.pdf`}}/>}</li>;
function Fees({title, list, folded}: {title: string; list: Fee[]; folded?: boolean}) {
  if (!list.length) return null;
  const rows = <ul className="pp-list">{list.map((f, i) => <li key={i}><span><b>{f.label}</b><small>{f.state === 'LATE' ? 'En retard' : f.state === 'NOW' ? 'Ce mois-ci' : f.state === 'PAID' ? 'Payé' : f.due_date ? `Pour le ${day(f.due_date)}` : ''}</small></span>
    <span className="pp-end"><b>{money({currency: f.currency, amount: f.state === 'PAID' ? f.settled : f.left})}</b>{f.partial && <small>déjà payé {money({currency: f.currency, amount: f.settled})}</small>}</span></li>)}</ul>;
  return <section className="pp-card">{folded ? <details><summary>{title} ({list.length})</summary>{rows}</details> : <><h2>{title}</h2>{rows}</>}</section>;
}

export function ResultsTab({onPay, ...page}: Page & {onPay?: () => void}) {
  return <><h1>Résultats</h1><Part<Results> {...page} part="results">{d => d.kept_back
    ? <section className="pp-card pp-warn"><h2>Les résultats sont prêts</h2><p>{d.kept_back.periods.join(', ')}. L’école les montre quand les mois passés sont payés.</p>
      <p>Il reste à payer : <b>{d.kept_back.labels.join(', ')}</b>.</p><p>Après le paiement, ils s’ouvrent tout seuls.</p>
      {onPay && <button type="button" className="pp-btn" onClick={onPay}>Voir ce qui reste à payer</button>}</section>
    : d.columns.length === 0 ? <section className="pp-card"><h2>Pas encore de résultats</h2><p>Ils s’afficheront ici le jour de la proclamation.</p></section>
    : <Periods columns={d.columns}>{d.bulletin && <Bulletin {...page}/>}</Periods>}</Part></>;
}

const Sheet = lazy(() => import('../platform/pdf_viewer').then(m => ({default: m.MobilePdf})));
/** The school's own paper, drawn in the application: nothing to install, and it opens again without Internet. */
function Paper({path, onOut, open = false, slip = false, words}: {path: string; onOut: () => void; open?: boolean; slip?: boolean; words: {see: string; close: string; old: string; file: string}}) {
  const box = useRef<HTMLDivElement>(null);
  const [got, setGot] = useState<{url: string; file: Blob; old: boolean} | null>(null), [busy, setBusy] = useState(false), [error, setError] = useState('');
  useEffect(() => () => { if (got) URL.revokeObjectURL(got.url); }, [got]);
  useEffect(() => { if (open) void show().then(() => box.current?.scrollIntoView({block: 'start'})); }, [open, path]);
  async function show() {
    setBusy(true); setError('');
    try { const {file, old} = await paper(path); setGot({url: URL.createObjectURL(file), file, old}); }
    catch (e) { if (e instanceof Refused && e.status === 401) onOut(); else setError(said(e)); } finally { setBusy(false); }
  }
  return <div ref={box} className="pp-paper">
    {!got ? <button type="button" className={`pp-btn ${slip ? 'pp-soft' : ''}`} disabled={busy} onClick={() => void show()}>{busy ? 'Un instant…' : words.see}</button>
      : <>{got.old && <p className="pp-note" role="status">{words.old}</p>}
        <div className={`pp-sheet ${slip ? 'pp-slip' : ''}`}><Suspense fallback={<div className="pp-wait" aria-label="Chargement"><i/><i/><i/></div>}><Sheet url={got.url} blob={got.file}/></Suspense></div>
        <a className="pp-btn pp-as-link" href={got.url} download={words.file}>Enregistrer sur ce téléphone</a>
        <button type="button" className="pp-btn pp-soft" onClick={() => setGot(null)}>{words.close}</button></>}
    {error && <p className="pp-error" role="alert">{error}</p>}</div>;
}
const Bulletin = ({child, onOut}: Page) => <section className="pp-card"><h2>Bulletin de {firstName(child.full_name)}</h2><p>La page officielle, avec les points déjà proclamés.</p>
  <Paper path={`/children/${child.id}/bulletin.pdf`} onOut={onOut} words={{see: 'Voir le bulletin', close: 'Fermer le bulletin', old: 'Pas d’Internet : voici le dernier bulletin ouvert sur ce téléphone.', file: `bulletin-${firstName(child.full_name)}.pdf`}}/></section>;
function Periods({columns, children}: {columns: Column[]; children?: React.ReactNode}) {
  const [code, setCode] = useState(columns[0].code);
  const c = columns.find(x => x.code === code) ?? columns[0];
  return <>
    {columns.length > 1 && <div className="pp-chips" role="group" aria-label="Choisir la période">{columns.map(x => <button key={x.code} type="button" aria-pressed={x.code === c.code} onClick={() => setCode(x.code)}>{x.label}</button>)}</div>}
    <section className="pp-card pp-sum"><span>{c.label}</span>{c.status === 'CLASSE' ? <><strong>{c.percent} %</strong><p>{c.place === 1 ? '1re place' : `${c.place}e place`} sur {c.ranked} · {c.total} points sur {c.maximum}</p></>
      : <><strong>Non classé</strong><p>Il manque des points dans certains cours.</p></>}</section>
    <section className={`pp-card ${c.failures.length ? 'pp-bad' : 'pp-good'}`}><h2>{c.failures.length ? count(c.failures.length, 'échec') : 'Aucun échec'}</h2>
      {c.failures.length > 0 && <p>{c.failures.join(', ')}</p>}<h3>Comment aider</h3><ul className="pp-advice">{c.advice.map((a, i) => <li key={i}>{a}</li>)}</ul></section>
    {children}
    <section className="pp-card"><h2>Tous les cours</h2><ul className="pp-list">{c.courses.map((x, i) => <li key={i}><span><b>{x.label}</b>{x.failed && <small className="pp-red">Échec</small>}</span>
      <span className="pp-end"><b className={x.failed ? 'pp-red' : ''}>{x.points === null ? 'Pas de points' : `${x.points} / ${x.maximum}`}</b></span></li>)}</ul></section></>;
}

export function PresenceTab(page: Page) {
  const o = page.child.opened;
  return <><h1>{o.attendance ? 'Présences' : 'Conduite'}</h1>
    {o.attendance && <Part<Presence> {...page} part="presence">{d => <>
      <div className="pp-three"><div><strong>{d.absent}</strong><span>{d.absent > 1 ? 'absences' : 'absence'}</span></div><div className={d.unjustified ? 'pp-red' : ''}><strong>{d.unjustified}</strong><span>sans motif</span></div>
        <div><strong>{d.late}</strong><span>{d.late > 1 ? 'retards' : 'retard'}</span></div></div>
      <section className="pp-card"><h2>Jour par jour</h2>{d.days.length === 0 ? <p>{d.days_called ? `Toujours présent(e) et à l’heure sur ${count(d.days_called, 'jour')}. Bravo !` : 'L’appel n’a pas encore été fait.'}</p>
        : <ul className="pp-list">{d.days.map(x => <li key={x.day}><span><b>{day(x.day)}</b><small>{x.kind === 'LATE' ? '' : x.reason ?? 'Motif inconnu : dites-le à l’école'}</small></span>
          <span className="pp-end"><b className={x.kind === 'ABSENT' && !x.reason ? 'pp-red' : ''}>{x.kind === 'ABSENT' ? 'Absent(e)' : 'En retard'}</b></span></li>)}</ul>}</section></>}</Part>}
    {o.conduct && <Part<Conduct> {...page} part="conduct">{d => <>{d.periods.map((p, i) => <section key={p.code} className="pp-card"><h2>Conduite · {p.label}</h2>
      <p className="pp-points"><strong>{p.points}</strong> sur 100 · {p.mention}</p>
      {p.facts.length > 0 ? <details open={i === 0}><summary>Pourquoi</summary><ul className="pp-list">{p.facts.map((f, k) => <li key={k}><span><b>{f.label}</b><small>{day(f.day)}</small></span>
        <span className="pp-end"><b className={f.points < 0 ? 'pp-red' : ''}>{f.points > 0 ? `+${f.points}` : f.points}</b></span></li>)}</ul></details> : <p>Aucun reproche.</p>}</section>)}
      {d.periods.length === 0 && <section className="pp-card"><p>La conduite s’affichera ici dès le début de la première période.</p></section>}</>}</Part>}</>;
}

export function MeTab({parent, schools, onOut}: {parent: {full_name: string; phone: string}; schools: string[]; onOut: () => void}) {
  const [editing, setEditing] = useState(false), [now, setNow] = useState(''), [next, setNext] = useState(''), [done, setDone] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const installable = useInstallPrompt();
  async function run(work: () => Promise<void>) { setBusy(true); setError(''); setDone(''); try { await work(); } catch (e) { setError(said(e)); } finally { setBusy(false); } }
  return <><h1>Moi</h1>
    <section className="pp-card"><h2>{parent.full_name}</h2><p>{parent.phone}</p>{schools.map(s => <p key={s}>{s}</p>)}</section>
    {installable && <button type="button" className="pp-btn" onClick={() => void installApp()}>Installer sur ce téléphone</button>}
    <Bell always/>
    <section className="pp-card"><h2>Mot de passe</h2>
      {editing ? <form onSubmit={e => { e.preventDefault(); void run(async () => { await changePassword(now, next); setEditing(false); setNow(''); setNext(''); setDone('Mot de passe changé.'); }); }}>
        <label>Mot de passe actuel<input type="password" autoComplete="current-password" value={now} onChange={e => setNow(e.target.value)}/></label>
        <label>Nouveau mot de passe<input type="password" autoComplete="new-password" value={next} onChange={e => setNext(e.target.value)}/></label>
        <button className="pp-btn" disabled={busy || !now || !next}>Enregistrer</button></form>
        : <button type="button" className="pp-btn pp-soft" onClick={() => setEditing(true)}>Changer mon mot de passe</button>}
      {done && <p role="status">{done}</p>}</section>
    {error && <p className="pp-error" role="alert">{error}</p>}
    <p className="pp-note">Un numéro ou un nom est faux ? Le secrétariat de l’école peut le corriger.</p>
    <button type="button" className="pp-btn pp-soft" disabled={busy} onClick={() => void run(async () => { await signOut(); onOut(); })}>Se déconnecter de ce téléphone</button></>;
}
