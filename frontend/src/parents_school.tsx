import React, {useCallback, useEffect, useMemo, useState} from 'react';
import {toast} from 'sonner';
import {issueParentCodes, parentClasses, parentOpening, parentPupils, saveParentOpening, withdrawParent, type ParentAccess, type ParentClass, type ParentOpening, type ParentPapers, type ParentPupil} from './api';
import {previewPdf} from './document_io';
import {Modal} from './platform/account';
import {friendlyError} from './platform/errors';
import {useBackLayer} from './platform/mobile_back';
import {NavGlyph} from './platform/nav_icons';
import {OnlineActionButton} from './platform/online_action';
import {Button, EmptyState, PageHeader, Skeleton, StatusBadge, type Tone} from './platform/ui';
import Announcement from './parents_announcement';
import {Reminders} from './parents_reminders';
import ParentWriter, {Sendings} from './parents_writer';
import {useEntryKey} from './platform/entry_key';
import './parents_school.css';

/* « Portail parents » (owner, 2026-12-25), the school's side: a class, its parents, one paper each. The codes exist only on
   the papers: a lost paper is replaced by a new one, which cancels the first. */

const STATE: Record<ParentPupil['state'], [string, Tone]> = {ACTIVE: ['Déjà entré', 'ok'], WAITING: ['Papier donné', 'brand'], NONE: ['Pas de code', 'neutral'], NO_PHONE: ['Téléphone manquant', 'warn']};
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n > 1 ? many : one}`;

type View = 'write' | 'codes' | 'reminders' | 'opening';

export default function ParentsPage({token}: {token: string}) {
  const [data, setData] = useState<ParentAccess | null>(null), [error, setError] = useState('');
  const [open, setOpen] = useState<ParentClass | null>(null), [view, setView] = useState<View | null>(null), [announcing, setAnnouncing] = useState(false);
  const load = useCallback(() => { parentClasses(token).then(d => { setData(d); setError(''); }).catch(e => setError(friendlyError(e))); }, [token]);
  useEffect(load, [load]);
  const views: [View, string][] = data ? [...(data.can_write ? [['write', 'Écrire'] as [View, string]] : []), ...(data.can_give_codes ? [['codes', 'Donner les codes'], ['reminders', 'Rappels'], ['opening', 'Ce qu’ils voient']] as [View, string][] : [])] : [];
  const back = () => { setOpen(null); load(); };
  const entered = data?.items.reduce((n, c) => n + c.entered, 0) ?? 0, pupils = data?.items.reduce((n, c) => n + c.pupils, 0) ?? 0;
  // a school that starts gives the papers first; once parents are there, it writes to them
  const shown = view ?? (data?.can_write && (entered > 0 || !data.can_give_codes) ? 'write' : 'codes');
  if (announcing && data) return <Announcement token={token} classes={data.items} onBack={() => { setAnnouncing(false); load(); }}/>;
  if (open) return shown === 'write' ? <ParentWriter token={token} cls={open} onBack={back}/> : <ClassParents token={token} cls={open} onBack={back}/>;
  return <div className="ps">
    <PageHeader title="Portail parents" subtitle={data ? `Le parent de ${plural(entered, 'élève')} sur ${pupils} suit déjà son enfant sur son téléphone.` : 'Chaque parent suit son enfant sur son téléphone.'}/>
    {views.length > 1 && <div className="ps-views" role="group" aria-label="Portail parents">{views.map(([key, label]) => <button key={key} type="button" aria-pressed={shown === key} onClick={() => setView(key)}>{label}</button>)}</div>}
    {shown === 'write' && data && data.items.length > 0 && <Button variant="primary" icon="message" onClick={() => setAnnouncing(true)}>Communiqué à tous les parents</Button>}
    {shown === 'write' && data && <p className="ps-note">Pour une seule famille ou une seule classe, choisissez la classe. Le parent reçoit le message sur son téléphone, et vous voyez s’il l’a lu.</p>}
    {shown === 'reminders' ? <Reminders token={token}/> : shown === 'opening' ? <Opening token={token}/> : error ? <p className="ps-error" role="alert">{error} <Button onClick={load}>Réessayer</Button></p> : !data ? <Skeleton block/>
      : data.items.length === 0 ? <EmptyState icon="users" title="Aucune classe avec des élèves"/>
      : <ul className="ps-classes">{data.items.map(c => <li key={c.id}><button type="button" onClick={() => setOpen(c)}><span><b>{c.label}</b><small>{c.section_label}</small></span>
        <span className="ps-count"><b>{c.entered}</b> sur {c.pupils}<small>parents entrés</small></span><NavGlyph g="chevronRight" size={18}/></button></li>)}</ul>}
    {shown === 'write' && data && <Sendings token={token}/>}
  </div>;
}

function ClassParents({token, cls, onBack}: {token: string; cls: ParentClass; onBack: () => void}) {
  const [rows, setRows] = useState<ParentPupil[] | null>(null), [picked, setPicked] = useState<Set<string>>(new Set()), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [done, setDone] = useState<ParentPapers | null>(null), [leaving, setLeaving] = useState<ParentPupil | null>(null);
  useBackLayer(true, onBack);
  // ready to print: whoever has never received a paper is already chosen
  const load = useCallback(() => parentPupils(token, cls.id).then(d => { setRows(d.items); setPicked(new Set(d.items.filter(p => p.state === 'NONE').map(p => p.student_id))); setError(''); })
    .catch(e => setError(friendlyError(e))), [token, cls.id]);
  useEffect(() => { void load(); }, [load]);
  const missing = useMemo(() => rows?.filter(r => r.state === 'NO_PHONE').length ?? 0, [rows]);
  const flip = (id: string) => setPicked(s => { const n = new Set(s); if (!n.delete(id)) n.add(id); return n; });
  async function print() {
    setBusy(true); setError('');
    try { const out = await issueParentCodes(token, cls.id, [...picked]); setDone(out); show(out); await load(); }
    catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }
  const show = (p: ParentPapers) => previewPdf(new Blob([Uint8Array.from(atob(p.pdf), c => c.charCodeAt(0))], {type: 'application/pdf'}), `Codes des parents ${cls.label}`);
  return <div className="ps">
    <button type="button" className="ps-back" onClick={onBack}>Toutes les classes</button>
    <PageHeader title={cls.label} subtitle="Imprimez les papiers, découpez-les, puis donnez à chaque parent le sien, en main propre."/>
    {done && <div className="ps-done" role="status"><b>{plural(done.papers.length, 'papier prêt', 'papiers prêts')}</b><p>Un papier sert une seule fois, pendant 30 jours. Les codes ne sont gardés nulle part : imprimez maintenant.</p>
      <Button icon="print" onClick={() => show(done)}>Ouvrir les papiers</Button></div>}
    {missing > 0 && <p className="ps-note">{plural(missing, 'élève')} sans téléphone du parent : ajoutez le numéro dans la fiche de l’élève, puis revenez ici.</p>}
    {error && <p className="ps-error" role="alert">{error}</p>}
    {!rows ? !error && <Skeleton block/> : <ul className="ps-pupils">{rows.map(p => <li key={p.student_id}>
      <label><input type="checkbox" checked={picked.has(p.student_id)} disabled={p.state === 'NO_PHONE'} onChange={() => flip(p.student_id)}/>
        <span><b>{p.name}</b><small>{p.guardian ?? 'Aucun responsable'}{p.phone ? ` · ${p.phone}` : ''}</small></span></label>
      <StatusBadge tone={STATE[p.state][1]}>{STATE[p.state][0]}</StatusBadge>
      {(p.state === 'ACTIVE' || p.state === 'WAITING') && p.guardian_id && <button type="button" className="ps-out" onClick={() => setLeaving(p)}>{p.state === 'ACTIVE' ? 'Retirer l’accès' : 'Annuler le code'}</button>}</li>)}</ul>}
    {rows && <div className="ps-bar"><OnlineActionButton type="button" className="ui-btn ui-btn-primary ui-btn-md" disabled={busy || picked.size === 0} onClick={() => void print()}>
      <NavGlyph g="print" size={17}/><span>{busy ? 'Préparation…' : picked.size ? `Imprimer les codes de ${plural(picked.size, 'élève')}` : 'Choisissez des élèves'}</span></OnlineActionButton></div>}
    {leaving && <Modal title={leaving.state === 'ACTIVE' ? 'Retirer l’accès ?' : 'Annuler le code ?'} subtitle={leaving.guardian ?? ''} onClose={() => setLeaving(null)}>
      <p>Ce parent ne verra plus aucun de ses enfants dans cette école. Vous pourrez lui donner un nouveau code.</p>
      <div className="es-modal-foot"><button type="button" className="es-btn es-btn-ghost" onClick={() => setLeaving(null)}>Garder</button>
        <OnlineActionButton type="button" className="es-btn es-btn-danger" onClick={() => { const p = leaving; setLeaving(null); withdrawParent(token, cls.id, p.guardian_id!).then(() => { toast.success('Accès retiré'); return load(); }).catch(e => setError(friendlyError(e))); }}>Retirer</OnlineActionButton></div></Modal>}
  </div>;
}

const PARTS: [keyof Omit<ParentOpening, 'bulletin_rule'>, string, string][] = [['payments', 'Paiements', 'Les reçus de la caisse et les mois qui restent à payer'],
  ['bulletins', 'Résultats', 'Seulement après la proclamation, avec les échecs et des conseils'], ['homework', 'Devoirs', 'Ce que les enseignants donnent à faire à la maison'], ['attendance', 'Présences', 'Les absences et les retards de l’appel'], ['conduct', 'Conduite', 'Les points et leur raison']];
function Opening({token}: {token: string}) {
  const [o, setO] = useState<(ParentOpening & {can_configure: boolean}) | null>(null), [error, setError] = useState(''), [busy, setBusy] = useState(false), [changed, setChanged] = useState(false);
  const entry = useEntryKey(token, !!o);
  useEffect(() => { parentOpening(token).then(setO).catch(e => setError(friendlyError(e))); }, [entry]);
  if (!o) return error ? <p className="ps-error" role="alert">{error}</p> : <Skeleton block/>;
  const set = (v: Partial<ParentOpening>) => { setO({...o, ...v}); setChanged(true); };
  const save = async () => { setBusy(true); setError('');
    try { const {can_configure: _, ...input} = o; await saveParentOpening(token, input); setChanged(false); toast.success('Enregistré : les parents voient le changement tout de suite'); } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); } };
  return <form className="ps-opening" onSubmit={e => { e.preventDefault(); void save(); }}><fieldset disabled={!o.can_configure}>
    {PARTS.map(([k, label, text]) => <label key={k}><input type="checkbox" checked={o[k]} onChange={e => set({[k]: e.target.checked})}/><span><b>{label}</b><small>{text}</small></span></label>)}
    {o.bulletins && <div role="radiogroup" aria-label="Qui voit les résultats"><h3>Qui voit les résultats ?</h3>
      <label><input type="radio" name="rule" checked={o.bulletin_rule === 'FREE'} onChange={() => set({bulletin_rule: 'FREE'})}/><span><b>Tous les parents</b></span></label>
      <label><input type="radio" name="rule" checked={o.bulletin_rule === 'PAID_MONTHS'} onChange={() => set({bulletin_rule: 'PAID_MONTHS'})}/><span><b>Ceux qui ont payé les mois passés</b>
        <small>Exemple : le 10 novembre, il faut avoir payé octobre. Les autres voient ce qui reste à payer ; tout s’ouvre seul après le paiement.</small></span></label></div>}
  </fieldset>
    {error && <p className="ps-error" role="alert">{error}</p>}
    {o.can_configure ? <OnlineActionButton className="ui-btn ui-btn-primary ui-btn-md" disabled={busy || !changed}><span>{busy ? 'Enregistrement…' : 'Enregistrer'}</span></OnlineActionButton> : <p className="ps-note">Le préfet ou l’administrateur de l’école décide de ces choix.</p>}
  </form>;
}
