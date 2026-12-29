import React, {useCallback, useEffect, useState} from 'react';
import {toast} from 'sonner';
import {formula} from '../opening/request';
import {Modal} from './account';
import {shownMessage} from './errors';
import {NavGlyph} from './nav_icons';
import {OnlineActionButton} from './online_action';
import {acceptOpening, fetchOpenings, refuseOpening, type OpenedSchool, type OpeningsPage, type OpeningStatus, type SchoolOpening} from './school_openings_api';
import {RingMe} from './ring_me';
import {OneTimeSecret} from './school_sheet';
import './school_openings.css';

const TABS: [OpeningStatus, string][] = [['WAITING', 'À traiter'], ['ACCEPTED', 'Acceptées'], ['REFUSED', 'Refusées']];
const NOTHING: Record<OpeningStatus, string> = {WAITING: 'Aucune demande à traiter.', ACCEPTED: 'Aucune demande acceptée.', REFUSED: 'Aucune demande refusée.'};
const day = (iso: string) => new Date(iso).toLocaleString('fr-FR', {day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'});

/** Shown above the list of schools only when somebody waits. */
export function OpeningsNotice({waiting, onOpen}: {waiting: number; onOpen: () => void}) {
  if (!waiting) return null;
  return <button type="button" className="so-notice" onClick={onOpen}><b>{waiting} école{waiting > 1 ? 's demandent' : ' demande'} à ouvrir</b><span>Voir<NavGlyph g="chevronRight" size={18}/></span></button>;
}

/** The requests for a school: read, call the person, accept or refuse. */
export function SchoolOpenings({token, onBack, onOpened}: {token: string; onBack: () => void; onOpened: (schoolId: string) => void}) {
  const [status, setStatus] = useState<OpeningStatus>('WAITING'), [page, setPage] = useState<OpeningsPage | null>(null), [error, setError] = useState('');
  const [accepting, setAccepting] = useState<SchoolOpening | null>(null), [refusing, setRefusing] = useState<SchoolOpening | null>(null);
  const load = useCallback(() => {
    let live = true; setError('');
    fetchOpenings(token, status).then(p => { if (live) setPage(p); }).catch(e => { if (live) setError(shownMessage(e)); });
    return () => { live = false; };
  }, [token, status]);
  useEffect(load, [load]);
  return <div className="sc so">
    <button type="button" className="sc-btn sc-btn-ghost so-back" onClick={onBack}><NavGlyph g="chevronLeft" size={16}/>Écoles</button>
    <header className="so-head"><h2>Demandes d’écoles</h2><p>Ces écoles veulent ouvrir leur espace. Appelez la personne, puis acceptez ou refusez.</p></header>
    {page?.told && <RingMe token={token} text="Cet appareil peut sonner à chaque nouvelle demande, même EduSync fermé." done="Ce téléphone sonnera à chaque nouvelle demande."/>}
    <div className="sc-chips" role="group" aria-label="État des demandes">{TABS.map(([k, l]) => <button key={k} type="button" className="sc-chip so-chip" aria-pressed={status === k}
      onClick={() => { if (k !== status) { setPage(null); setStatus(k); } }}>{l}{k === 'WAITING' && page?.waiting ? ` (${page.waiting})` : ''}</button>)}</div>
    {error ? <div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/><div><b>{error}</b></div><button type="button" className="sc-btn sc-btn-ghost" onClick={load}>Réessayer</button></div>
      : !page ? <p role="status">Chargement…</p>
      : !page.items.length ? <p className="so-empty">{NOTHING[status]}</p>
      : <ul className="so-list">{page.items.map(o => <li key={o.id} className="so-card" aria-label={o.school_name}>
        <h3>{o.school_name}</h3><small>{o.city}, {o.province} · {o.reference} · {day(o.created_at)}</small>
        <p><b>{o.person_name}</b>{o.person_function ? `, ${o.person_function}` : ''}</p>
        <div className="so-reach"><a href={`tel:${o.phone}`}>Appeler {o.phone}</a><a href={`mailto:${o.email}`}>{o.email}</a></div>
        <p>Formule : <b>{formula(o)?.name}</b>, {formula(o)?.price} $ par mois</p>
        {o.known_name && <p className="so-warn">Une école porte déjà ce nom. Vérifiez que ce n’est pas la même.</p>}
        {o.status === 'WAITING' && o.known_account && <p className="so-warn">Cette adresse e-mail a déjà un compte EduSync. Vérifiez que c’est bien la même personne.</p>}
        {o.status === 'REFUSED' && <p>Refusée par {o.decided_by} : {o.refused_reason}</p>}
        {o.status === 'ACCEPTED' && <p>Acceptée par {o.decided_by}{o.school_code ? `. Code de l’école : ${o.school_code}` : ''}</p>}
        {o.status === 'WAITING' && page.can_decide && <div className="so-acts"><OnlineActionButton type="button" className="sc-btn sc-btn-primary" onClick={() => setAccepting(o)}>Accepter</OnlineActionButton>
          <OnlineActionButton type="button" className="sc-btn sc-btn-danger" onClick={() => setRefusing(o)}>Refuser</OnlineActionButton></div>}
        {o.status === 'ACCEPTED' && o.school_id && <div className="so-acts"><button type="button" className="sc-btn sc-btn-ghost" onClick={() => onOpened(o.school_id!)}>Ouvrir la fiche de l’école</button></div>}
      </li>)}</ul>}
    {accepting && <AcceptDialog token={token} opening={accepting} onClose={() => { setAccepting(null); load(); }} onOpened={onOpened}/>}
    {refusing && <RefuseDialog token={token} opening={refusing} onClose={() => setRefusing(null)} onDone={() => { setRefusing(null); load(); }}/>}
  </div>;
}

function AcceptDialog({token, opening, onClose, onOpened}: {token: string; opening: SchoolOpening; onClose: () => void; onOpened: (id: string) => void}) {
  const [key] = useState(() => crypto.randomUUID()), [busy, setBusy] = useState(false), [error, setError] = useState(''), [done, setDone] = useState<OpenedSchool | null>(null);
  async function go() { setBusy(true); setError(''); try { setDone(await acceptOpening(token, opening.id, key)); } catch (e) { setError(shownMessage(e)); } finally { setBusy(false); } }
  if (done) return <Modal title="École ouverte" subtitle={`${done.name} · ${done.code}`} onClose={onClose}>
    {done.invitation_sent ? <p>Un e-mail part vers <b>{opening.email}</b>. Son lien permet de choisir le mot de passe et d’entrer dans l’école.</p>
      : done.temporary_password ? <OneTimeSecret value={done.temporary_password} who={opening.person_name}/>
      : done.account === 'EXISTING' ? <p>{opening.person_name} a déjà un compte EduSync : la nouvelle école y est ajoutée, avec le même mot de passe.</p>
      : <p>L’école est ouverte. Le mot de passe provisoire a déjà été affiché : s’il est perdu, donnez-en un autre depuis la fiche de l’école.</p>}
    <div className="es-modal-foot"><button type="button" className="es-btn es-btn-ghost" onClick={onClose}>Terminé</button>
      <button type="button" className="es-btn es-btn-primary" onClick={() => onOpened(done.school_id)}>Ouvrir la fiche</button></div></Modal>;
  return <Modal title="Accepter cette école ?" subtitle={opening.school_name} onClose={onClose}>
    <p>L’école sera créée avec la formule <b>{formula(opening)?.name}</b>. <b>{opening.person_name}</b> en deviendra l’administrateur et recevra son accès.</p>
    {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
    <div className="es-modal-foot"><button type="button" className="es-btn es-btn-ghost" onClick={onClose}>Annuler</button>
      <OnlineActionButton type="button" className="es-btn es-btn-primary" disabled={busy} onClick={() => void go()}>{busy ? 'Ouverture…' : 'Oui, ouvrir l’école'}</OnlineActionButton></div></Modal>;
}

function RefuseDialog({token, opening, onClose, onDone}: {token: string; opening: SchoolOpening; onClose: () => void; onDone: () => void}) {
  const [key, setKey] = useState(() => crypto.randomUUID()), [reason, setReason] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('');
  async function go(e: React.FormEvent) {
    e.preventDefault(); if (reason.trim().length < 5) { setError('Écrivez le motif (5 caractères au moins).'); return; }
    setBusy(true); setError('');
    try { const told = await refuseOpening(token, opening.id, key, reason.trim()); if (told) toast.success(`Demande refusée. Un e-mail part vers ${opening.email}.`); else toast.warning(`Demande refusée. L’e-mail n’est pas disponible : appelez ${opening.person_name}.`); onDone(); } catch (x) { setError(shownMessage(x)); setKey(crypto.randomUUID()); } finally { setBusy(false); }
  }
  return <Modal title="Refuser cette demande" subtitle={opening.school_name} onClose={onClose}><form className="sc-form" onSubmit={e => void go(e)} noValidate>
    <div className="sc-field"><label htmlFor="so-reason">Motif *</label><textarea id="so-reason" rows={3} maxLength={500} value={reason} onChange={e => setReason(e.target.value)}/>
      <small className="sc-hint">{opening.person_name} recevra ce motif par e-mail. Écrivez-le avec des mots simples et polis.</small></div>
    {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
    <div className="es-modal-foot"><button type="button" className="es-btn es-btn-ghost" onClick={onClose}>Annuler</button>
      <OnlineActionButton className="es-btn es-btn-primary" disabled={busy}>{busy ? 'Un instant…' : 'Refuser la demande'}</OnlineActionButton></div></form></Modal>;
}
