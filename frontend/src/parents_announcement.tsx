import React, {useRef, useState} from 'react';
import {announcementAudience, announceToParents, type ParentAudience, type ParentClass} from './api';
import {Modal} from './platform/account';
import {friendlyError} from './platform/errors';
import {useBackLayer} from './platform/mobile_back';
import {OnlineActionButton} from './platform/online_action';
import {Button, PageHeader} from './platform/ui';

/* One « communiqué » written once for every parent (owner, 2026-12-25). It cannot be taken back: the person sees the exact number of
   parents and reads the text again before it leaves. */
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n > 1 ? many : one}`;

export default function Announcement({token, classes, onBack}: {token: string; classes: ParentClass[]; onBack: () => void}) {
  const [some, setSome] = useState(false), [picked, setPicked] = useState<Set<string>>(new Set()), [text, setText] = useState('');
  const [ready, setReady] = useState<ParentAudience | null>(null), [sent, setSent] = useState(0), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const sending = useRef(crypto.randomUUID());        // the same communiqué tapped twice, or lost on the way, is written once
  useBackLayer(true, onBack);
  const ids = some ? [...picked] : classes.map(c => c.id), sections = [...new Set(classes.map(c => c.section_label))];
  const flip = (list: string[], on: boolean) => setPicked(s => { const n = new Set(s); list.forEach(id => on ? n.add(id) : n.delete(id)); return n; });
  async function go(send: boolean) {
    setBusy(true); setError('');
    try {
      if (send) { setSent((await announceToParents(token, {class_ids: ids, text, sending: sending.current})).parents); setReady(null); }
      else setReady(await announcementAudience(token, ids));
    }
    catch (e) { setReady(null); setError(friendlyError(e)); } finally { setBusy(false); }
  }
  if (sent) return <div className="ps"><PageHeader title="Communiqué"/><div className="ps-done" role="status"><b>Envoyé à {plural(sent, 'parent')}</b><p>Vous verrez combien l’ont lu sous « Déjà envoyés ».</p><Button onClick={onBack}>Terminer</Button></div></div>;
  return <div className="ps">
    <button type="button" className="ps-back" onClick={onBack}>Retour</button>
    <PageHeader title="Communiqué" subtitle="Vous l’écrivez une fois, chaque parent le reçoit sur son téléphone."/>
    <form className="ps-write" onSubmit={e => { e.preventDefault(); void go(false); }}>
      <h3>1. À qui ?</h3>
      <div className="ps-views" role="group" aria-label="À qui"><button type="button" aria-pressed={!some} onClick={() => setSome(false)}>Toutes les classes ({classes.length})</button><button type="button" aria-pressed={some} onClick={() => setSome(true)}>Choisir</button></div>
      {some && sections.map(label => { const list = classes.filter(c => c.section_label === label), all = list.every(c => picked.has(c.id)); return <div key={label} role="group" aria-label={label}>
        <label className="ps-all"><input type="checkbox" checked={all} onChange={() => flip(list.map(c => c.id), !all)}/><span><b>Tout : {label}</b></span></label>
        <ul className="ps-pupils">{list.map(c => <li key={c.id}><label><input type="checkbox" checked={picked.has(c.id)} onChange={() => flip([c.id], !picked.has(c.id))}/><span><b>{c.label}</b></span></label></li>)}</ul></div>; })}
      <h3>2. Quoi ?</h3>
      <label className="ps-text"><span>Communiqué</span><textarea rows={6} maxLength={600} value={text} onChange={e => setText(e.target.value)} placeholder="Exemple : il n’y a pas cours lundi. Les cours reprennent mardi à 7 h 30."/></label>
      {error && <p className="ps-error" role="alert">{error}</p>}
      <div className="ps-bar"><OnlineActionButton className="ui-btn ui-btn-primary ui-btn-md" disabled={busy || ids.length === 0 || text.trim().length < 3}><span>{busy ? 'Un instant…' : ids.length === 0 ? 'Choisissez des classes' : text.trim().length < 3 ? 'Écrivez le communiqué' : 'Relire avant d’envoyer'}</span></OnlineActionButton></div>
    </form>
    {ready && <Modal title={`Envoyer à ${plural(ready.parents, 'parent')} ?`} subtitle={some ? plural(ids.length, 'classe') : 'Toutes les classes'} onClose={() => setReady(null)}>
      <p className="ps-said">{text.trim()}</p>
      {ready.pupils_without > 0 && <p className="ps-note">{plural(ready.pupils_without, 'élève')} : aucun parent dans le portail. Prévenez ces familles autrement.</p>}
      <p className="ps-note">Une fois envoyé, il ne peut plus être retiré.</p>
      <div className="es-modal-foot"><button type="button" className="es-btn es-btn-ghost" disabled={busy} onClick={() => setReady(null)}>Corriger</button>
        <OnlineActionButton type="button" className="es-btn es-btn-primary" disabled={busy} onClick={() => void go(true)}>{busy ? 'Envoi…' : 'Envoyer'}</OnlineActionButton></div></Modal>}
  </div>;
}
