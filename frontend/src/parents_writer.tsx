import React, {useCallback, useEffect, useRef, useState} from 'react';
import {parentPupils, parentSendings, writeToParents, type ParentClass, type ParentPupil, type ParentSending} from './api';
import {friendlyError} from './platform/errors';
import {useBackLayer} from './platform/mobile_back';
import {OnlineActionButton} from './platform/online_action';
import {Button, PageHeader, Skeleton, StatusBadge} from './platform/ui';

/* The school writes to the parents of a class, or invites them (owner, 2026-12-25: « le préfet écrit directement au parent, le
   directeur de discipline peut convoquer un parent »). Only the parents who entered the portal can be chosen. */

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n > 1 ? many : one}`;
const tomorrow = () => { const d = new Date(); d.setDate(d.getDate() + (d.getDay() === 6 ? 2 : 1)); return d.toLocaleDateString('en-CA'); };

export default function ParentWriter({token, cls, onBack}: {token: string; cls: ParentClass; onBack: () => void}) {
  const [rows, setRows] = useState<ParentPupil[] | null>(null), [picked, setPicked] = useState<Set<string>>(new Set()), [invite, setInvite] = useState(false);
  const [text, setText] = useState(''), [on, setOn] = useState(tomorrow), [at, setAt] = useState('09:00'), [error, setError] = useState(''), [busy, setBusy] = useState(false), [sent, setSent] = useState(0);
  const sending = useRef(crypto.randomUUID());        // the same sending tapped twice, or lost on the way, is written once
  useBackLayer(true, onBack);
  const load = useCallback(() => { parentPupils(token, cls.id).then(d => { setRows(d.items); setError(''); }).catch(e => setError(friendlyError(e))); }, [token, cls.id]);
  useEffect(load, [load]);
  const reachable = rows?.filter(r => r.state === 'ACTIVE') ?? [], away = (rows?.length ?? 0) - reachable.length;
  const flip = (id: string) => setPicked(s => { const n = new Set(s); if (!n.delete(id)) n.add(id); return n; });
  const all = reachable.length > 0 && picked.size === reachable.length;
  async function send() {
    setBusy(true); setError('');
    try {
      const out = await writeToParents(token, cls.id, {student_ids: [...picked], text, sending: sending.current, ...(invite ? {meet_on: on, meet_at: at} : {})});
      sending.current = crypto.randomUUID(); setSent(out.sent); setText(''); setPicked(new Set());
    } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }
  return <div className="ps">
    <button type="button" className="ps-back" onClick={onBack}>Toutes les classes</button>
    <PageHeader title={`Écrire aux parents · ${cls.label}`}/>
    {sent > 0 && <div className="ps-done" role="status"><b>Envoyé à {plural(sent, 'parent')}</b><p>Vous verrez qui a lu sous la liste des classes.</p><Button onClick={onBack}>Terminer</Button></div>}
    {!rows ? error ? <p className="ps-error" role="alert">{error} <Button onClick={load}>Réessayer</Button></p> : <Skeleton block/>
      : reachable.length === 0 ? <p className="ps-note">Aucun parent de cette classe n’est encore entré dans le portail. Il faut d’abord leur donner un code.</p>
      : <form className="ps-write" onSubmit={e => { e.preventDefault(); void send(); }}>
        <h3>1. À qui ?</h3>
        <label className="ps-all"><input type="checkbox" checked={all} onChange={() => setPicked(all ? new Set() : new Set(reachable.map(r => r.student_id)))}/><span><b>Tous les parents ({reachable.length})</b></span></label>
        <ul className="ps-pupils">{reachable.map(p => <li key={p.student_id}><label><input type="checkbox" checked={picked.has(p.student_id)} onChange={() => flip(p.student_id)}/><span><b>{p.name}</b><small>{p.guardian}</small></span></label></li>)}</ul>
        {away > 0 && <p className="ps-note">{plural(away, 'élève')} : le parent n’a pas encore le portail.</p>}
        <h3>2. Quoi ?</h3>
        <div className="ps-views" role="group" aria-label="Que faire"><button type="button" aria-pressed={!invite} onClick={() => setInvite(false)}>Message</button><button type="button" aria-pressed={invite} onClick={() => setInvite(true)}>Convoquer</button></div>
        {invite && <div className="ps-when"><label><span>Jour</span><input type="date" value={on} min={new Date().toLocaleDateString('en-CA')} onChange={e => setOn(e.target.value)} required/></label>
          <label><span>Heure</span><input type="time" value={at} onChange={e => setAt(e.target.value)} required/></label></div>}
        <label className="ps-text"><span>{invite ? 'Motif' : 'Message'}</span><textarea rows={invite ? 2 : 4} maxLength={600} value={text} onChange={e => setText(e.target.value)} placeholder={invite ? 'Exemple : retards répétés' : 'Exemple : la réunion des parents commence samedi à 9 h.'}/></label>
        {invite && <p className="ps-note">Le parent lit : « Nous vous prions de passer à l’école… », avec le jour, l’heure, le nom de l’élève et ce motif.</p>}
        {error && <p className="ps-error" role="alert">{error}</p>}
        <div className="ps-bar"><OnlineActionButton className="ui-btn ui-btn-primary ui-btn-md" disabled={busy || picked.size === 0 || text.trim().length < 3}>
          <span>{busy ? 'Envoi…' : picked.size === 0 ? 'Choisissez des parents' : text.trim().length < 3 ? (invite ? 'Écrivez le motif' : 'Écrivez le message') : `${invite ? 'Convoquer' : 'Envoyer à'} ${plural(picked.size, 'parent')}`}</span></OnlineActionButton></div>
      </form>}
  </div>;
}

export function Sendings({token}: {token: string}) {
  const [items, setItems] = useState<ParentSending[]>([]);
  useEffect(() => { parentSendings(token).then(d => setItems(d.items)).catch(() => undefined); }, [token]);
  if (!items.length) return null;
  return <section className="ps"><h3 className="ps-title">Déjà envoyés</h3><ul className="ps-pupils">{items.map(m => <li key={m.id + m.kind}>
    <span><b>{m.kind === 'FEES' ? 'Rappel des frais' : `${m.kind === 'SUMMONS' ? 'Convocation' : m.title.startsWith('Communiqué') ? 'Communiqué' : 'Message'} · ${m.classes.length > 4 ? `${m.classes.length} classes` : m.classes.join(', ')}`}</b><small>{new Date(m.sent_at).toLocaleDateString('fr-FR', {day: 'numeric', month: 'long'})}{m.kind === 'FEES' ? ' · envoyé seul par EduSync' : m.sender ? ` · ${m.sender}` : ''}{m.parents <= 3 && m.kind !== 'FEES' ? ` · ${m.pupils.join(', ')}` : ''}</small></span>
    <StatusBadge tone={m.read === m.parents ? 'ok' : 'neutral'}>{m.parents === 1 ? (m.read ? 'Lu' : 'Pas encore lu') : `Lu par ${m.read} sur ${m.parents}`}</StatusBadge>
    <p className="ps-said">{m.body}</p></li>)}</ul></section>;
}
