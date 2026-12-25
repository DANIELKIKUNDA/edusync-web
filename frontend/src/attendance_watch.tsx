import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {toast} from 'sonner';
import {attendanceWatch, justifyAbsence, noteFamilyContact, writeToParents} from './api';
import {CONTACTS_PATH, HOW, longDay, shortDay, watchWithUnsent, type ContactInput, type ExcuseReason, type How, type WatchList, type WatchedPupil} from './attendance';
import {JustifyForm} from './attendance_justify';
import {LetterSheet} from './family_letter_sheet';
import {listOutbox, subscribeOutbox} from './offline/outbox';
import {Modal} from './platform/account';
import {friendlyError} from './platform/errors';
import {useLive} from './platform/live';
import {NavGlyph} from './platform/nav_icons';
import {Button, EmptyState, Skeleton} from './platform/ui';
import {internationalDigits} from './unpaid_actions';

const PAGE = 20;
type Doing = {what: 'write' | 'note' | 'justify'; p: WatchedPupil};

/* « Élèves à suivre » (owner, 2026-12-25): who misses school, why he is here, and the family one touch away. */
export function Watch({token}: {token: string}) {
  const [data, setData] = useState<WatchList | null>(null), [error, setError] = useState(''), [unsent, setUnsent] = useState<ContactInput[]>([]);
  const [done, setDone] = useState(false), [shown, setShown] = useState(PAGE), [doing, setDoing] = useState<Doing | null>(null);
  const load = useCallback(() => { attendanceWatch(token).then(d => { setData(d); setError(''); }).catch(e => setError(friendlyError(e))); }, [token]);
  useEffect(load, [load]);
  useLive(['pedagogy'], load);
  const waiting = useRef(0);
  useEffect(() => subscribeOutbox(() => { void listOutbox().then(rows => {
    const mine = rows.filter(r => r.status === 'PENDING' && r.path === CONTACTS_PATH).map(r => JSON.parse(r.body) as ContactInput);
    setUnsent(mine); if (mine.length < waiting.current) load(); waiting.current = mine.length;
  }).catch(() => undefined); }), [load]);
  const items = useMemo(() => data ? watchWithUnsent(data, unsent).items : [], [data, unsent]);
  if (error && !data) return <div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/><div><b>Élèves à suivre indisponibles</b><small>{error}</small></div><Button onClick={load}>Réessayer</Button></div>;
  if (!data) return <Skeleton lines={6}/>;
  const open = items.filter(p => p.to_contact), closed = items.filter(p => !p.to_contact), rows = done ? closed : open;
  async function note(p: WatchedPupil, how: How, text: string, key: string) {
    const out = await noteFamilyContact(token, {class_id: p.class_id, student_id: p.student_id, how, note: text}, key);
    setDoing(null); toast.success(out.offline_queued ? 'Gardé sur ce téléphone, envoyé au retour du réseau.' : `Famille de ${p.name} : noté.`); load();
  }
  const noteMessage = (p: WatchedPupil) => note(p, 'MESSAGE', '', crypto.randomUUID()).catch(e => toast.error(friendlyError(e)));
  async function justify(p: WatchedPupil, reason: ExcuseReason, text: string, until: string) {
    setDoing(null);
    try { const r = await justifyAbsence(token, {class_id: p.class_id, student_id: p.student_id, starts_on: p.justify!.from, ends_on: until, reason, note: text});
      toast.success(r.offline_queued ? 'Justification gardée sur ce téléphone.' : `Absence justifiée : ${p.name}`); load(); } catch (e) { toast.error(friendlyError(e)); }
  }
  return <>
    <div className="pg-chips" role="group" aria-label="Familles">
      <button type="button" aria-pressed={!done} onClick={() => { setDone(false); setShown(PAGE); }}>À contacter ({open.length})</button>
      <button type="button" aria-pressed={done} onClick={() => { setDone(true); setShown(PAGE); }}>Déjà contactées ({closed.length})</button></div>
    <p className="at-help">EduSync montre ici l’élève absent 2 jours de suite, celui qui a 3 absences non justifiées ou 5 retards en 30 jours, et celui qui manque un jour sur dix. Le renvoi pour frais ne compte pas. Les parents qui ont le portail sont déjà prévenus seuls à chaque absence et à chaque retard : cette liste montre les familles à rencontrer en plus.</p>
    {rows.length === 0 && <EmptyState icon="users" title={done ? 'Aucune famille contactée' : 'Aucun élève à suivre'} text={done ? 'Les familles contactées restent ici jusqu’à une nouvelle absence ou un nouveau retard.' : 'La liste se remplit toute seule avec les appels.'}/>}
    <ul className="at-watch">{rows.slice(0, shown).map(p => <Line key={p.student_id} p={p} act={what => setDoing({what, p})}/>)}</ul>
    {rows.length > shown && <Button onClick={() => setShown(n => n + PAGE)}>Voir la suite ({rows.length - shown})</Button>}
    {doing?.what === 'write' && <LetterSheet to={doing.p.family?.name || `Famille de ${doing.p.name}`} phone={doing.p.family?.phone ?? ''} message={doing.p.message!} onClose={() => setDoing(null)} onSent={() => void noteMessage(doing.p)}
      onPortal={doing.p.family?.portal ? async text => { await writeToParents(token, doing.p.class_id, {student_ids: [doing.p.student_id], text, sending: crypto.randomUUID()}); await noteMessage(doing.p); } : undefined}/>}
    {doing?.what === 'note' && <NoteSheet p={doing.p} onClose={() => setDoing(null)} onSave={(how, text, key) => note(doing.p, how, text, key)}/>}
    {doing?.what === 'justify' && <Modal title={doing.p.name} subtitle={doing.p.justify!.from === doing.p.justify!.to ? `Absent ${longDay(doing.p.justify!.from)}` : `Absent entre ${shortDay(doing.p.justify!.from)} et ${longDay(doing.p.justify!.to)}`} onClose={() => setDoing(null)}>
      <JustifyForm from={doing.p.justify!.from} to={doing.p.justify!.to} onSave={(r, t, until) => void justify(doing.p, r, t, until)}/></Modal>}
  </>;
}

function Line({p, act}: {p: WatchedPupil; act: (what: Doing['what']) => void}) {
  const phone = internationalDigits(p.family?.phone), c = p.contact;
  return <li aria-label={p.name}>
    <div><b>{p.name}</b><small>{p.class_label}{p.family?.name ? ` · ${p.family.name}` : ''}</small></div>
    <ul>{p.signs.map(s => <li key={s.code}>{s.text}</li>)}</ul>
    {p.told_on && <p>Parent déjà prévenu par EduSync {longDay(p.told_on)}</p>}
    {c && <p>{c.how} {longDay(c.on)}{c.by ? `, par ${c.by}` : ''}{c.note ? ` : ${c.note}` : ''}{c.unsent ? ' · gardé sur ce téléphone' : ''}</p>}
    {(p.may_contact || p.justify) && <div className="at-watch-acts">
      {p.may_contact && (phone ? <a className="es-btn" href={`tel:+${phone}`}><NavGlyph g="phone" size={16}/>Appeler</a> : <span>Aucun numéro enregistré</span>)}
      {p.message && <button type="button" className="es-btn" onClick={() => act('write')}><NavGlyph g="message" size={16}/>Écrire</button>}
      {p.justify && <button type="button" className="es-btn" onClick={() => act('justify')}>Justifier</button>}
      {p.may_contact && <button type="button" className="es-btn es-btn-primary" onClick={() => act('note')}>Famille contactée</button>}</div>}
  </li>;
}

function NoteSheet({p, onClose, onSave}: {p: WatchedPupil; onClose: () => void; onSave: (how: How, note: string, key: string) => Promise<void>}) {
  const [how, setHow] = useState<How>('CALL'), [text, setText] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const key = useRef(crypto.randomUUID());                     // one contact per opened sheet, even when pressed twice
  const save = async () => { setBusy(true); setError(''); try { await onSave(how, text, key.current); } catch (e) { setError(friendlyError(e)); setBusy(false); } };
  return <Modal title="Famille contactée" subtitle={`${p.name}, ${p.class_label}`} onClose={onClose}><div className="at-fix">
    <div className="at-choices" role="radiogroup" aria-label="Comment ?">{HOW.map(([k, l]) => <button key={k} type="button" role="radio" aria-checked={how === k} onClick={() => setHow(k)}>{l}</button>)}</div>
    <label>Ce que la famille a dit (facultatif)<input value={text} maxLength={200} onChange={e => setText(e.target.value)} placeholder="Ex. : l’enfant quitte la maison chaque matin"/></label>
    {error && <p role="alert">{error}</p>}
    <Button variant="primary" disabled={busy} onClick={() => void save()}>{busy ? 'Enregistrement…' : 'Enregistrer'}</Button></div></Modal>;
}
