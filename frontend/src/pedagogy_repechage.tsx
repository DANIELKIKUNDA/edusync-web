import React, {useCallback, useEffect, useMemo, useState} from 'react';
import {toast} from 'sonner';
import {applySecondDeliberation, cancelDeliberation, getMyRepechages, getRepechage, putRepechage,
  type MyRepechage, type SecondPupil, type SecondRound} from './api';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {Button, Skeleton} from './platform/ui';
import {keptToast, wasKept} from './offline/kept';

/* V2 — the repêchage and the second deliberation (owner 2026-11-28, préfet des études). The teacher of each course gives
   the repêchage in % (one field per pupil, saved as soon as it is typed); EduSync says at once what the law says (under
   50 % at a repêchage the pupil has failed, even with 70 % elsewhere); the titular or the direction validates the second
   deliberation (a decision may be changed with a motive). A pupil sent by the school's financial rule succeeds: his % does
   not count. Patterns: inline autosave with a visible state, a live verdict next to the value, the counts first. */

const VERDICT: Record<string, [string, string]> = {A_REUSSI: ['A réussi', 'ok'], A_ECHOUE: ['A échoué', 'bad'], EN_ATTENTE: ['En attente', 'warn']};

function PercentField({token, classId, studentId, course, locked, onSaved}: {token: string; classId: string; studentId: string;
  course: SecondPupil['courses'][number]; locked: boolean; onSaved: (d: SecondRound) => void}) {
  const [text, setText] = useState(course.percent === null ? '' : String(course.percent));
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | 'kept' | 'error'>('idle');
  useEffect(() => { setText(course.percent === null ? '' : String(course.percent)); }, [course.percent]);
  const value = text === '' ? null : Number(text);
  const bad = value !== null && (!Number.isInteger(value) || value < 0 || value > 100);
  async function save() {
    if (bad || value === course.percent) return;
    setState('saving');
    try { const out = await putRepechage(token, {class_id: classId, student_id: studentId, course_code: course.code, percent: value});
      if (wasKept(out)) { setState('kept'); return; } onSaved(out); setState('saved'); }
    catch (e) { setState('error'); toast.error(friendlyError(e)); }
  }
  const tone = value === null || bad ? '' : value >= 50 ? 'ok' : 'bad';
  return <label className={`prp-course ${tone}`}>
    <span className="prp-label">{course.label}</span>
    <span className="prp-input"><input inputMode="numeric" aria-label={`Repêchage en ${course.label} (%)`} value={text} disabled={locked || !course.can_enter}
      maxLength={3} placeholder="—" onChange={e => { setText(e.target.value.replace(/\D/g, '')); setState('idle'); }}
      onBlur={() => void save()} onKeyDown={e => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); }}/><b>%</b></span>
    <small className="prp-state">{bad ? 'De 0 à 100' : state === 'saving' ? 'Enregistrement…' : state === 'kept' ? 'Gardé sur le téléphone' : state === 'error' ? 'Non enregistré'
      : value === null ? 'À encoder' : value >= 50 ? 'Réussi' : 'Échec (moins de 50 %)'}</small>
  </label>;
}

function Pupil({p, token, classId, locked, canApply, override, onOverride, onSaved}: {p: SecondPupil; token: string; classId: string; locked: boolean;
  canApply: boolean; override?: {decision: string; motive: string}; onOverride: (o?: {decision: string; motive: string}) => void; onSaved: (d: SecondRound) => void}) {
  const decision = override?.decision ?? p.decision;
  const [label, tone] = VERDICT[decision] ?? [decision, ''];
  return <li className={`prp-pupil ${tone}`}>
    <div className="prp-head"><b>{p.name}</b>
      {p.financial && <em className="pdl-chip warn">Règle financière</em>}
      <em className={`pdl-chip ${tone}`}>{override ? 'Changée : ' : ''}{label}</em></div>
    {p.financial && <p className="pdl-fin">Envoyé au repêchage par la règle financière de l’école : il a réussi, ses points de repêchage ne comptent pas.</p>}
    <div className="prp-courses">{p.courses.map(c => <PercentField key={c.code} token={token} classId={classId} studentId={p.student_id} course={c}
      locked={locked} onSaved={onSaved}/>)}</div>
    {!p.financial && p.failed.length > 0 && <p className="prp-law">La loi : moins de 50 % au repêchage en {p.failed.join(', ')} — l’élève a échoué.</p>}
    {p.motive && <p><b>Motif :</b> {p.motive}</p>}
    {canApply && !locked && <div className="pdl-tools">
      <label className="pdl-field"><span>Décision du conseil</span>
        <select value={override?.decision ?? ''} onChange={e => onOverride(e.target.value ? {decision: e.target.value, motive: override?.motive ?? ''} : undefined)}>
          <option value="">Celle de la loi</option><option value="A_REUSSI">A réussi</option><option value="A_ECHOUE">A échoué</option></select></label>
      {override && <label className="pdl-field"><span>Motif (obligatoire)</span><input value={override.motive} placeholder="ex. décision du conseil de classe"
        onChange={e => onOverride({...override, motive: e.target.value})}/></label>}
    </div>}
  </li>;
}

/** The repêchage of a class: the teacher gives his %, the titular / direction validates the second deliberation. */
export function RepechagePanel({token, classId, label, onDone}: {token: string; classId: string; label: string; onDone?: () => void}) {
  const [data, setData] = useState<SecondRound | null>(null); const [busy, setBusy] = useState(false); const [ask, setAsk] = useState<'apply' | 'cancel' | null>(null);
  const [overrides, setOverrides] = useState<Record<string, {decision: string; motive: string}>>({});
  const load = useCallback(() => { getRepechage(token, classId).then(setData).catch(e => toast.error(friendlyError(e))); }, [token, classId]);
  useEffect(load, [load]);
  const waiting = useMemo(() => (data?.pupils ?? []).filter(p => (overrides[p.student_id]?.decision ?? p.decision) === 'EN_ATTENTE').length, [data, overrides]);
  if (!data) return <Skeleton lines={5}/>;
  if (!data.first) return null;
  if (!data.pupils.length) return <section className="pdl-card"><b>Repêchage</b><small>Aucun élève au repêchage dans cette classe.</small></section>;
  const s = data.summary; const locked = !!data.applied;
  const badOverride = Object.values(overrides).some(o => o.motive.trim().length < 5);
  async function apply() {
    setBusy(true);
    try { const out = await applySecondDeliberation(token, {class_id: classId, overrides: Object.entries(overrides).map(([student_id, o]) => ({student_id, ...o}))});
      if (wasKept(out)) { keptToast('Deuxième délibération'); setAsk(null); return; }
      setData(out);
      toast.success('Deuxième délibération validée : les bulletins disent « passe » ou « double ».'); setAsk(null); setOverrides({}); onDone?.(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  async function cancel() {
    setBusy(true);
    try { if (wasKept(await cancelDeliberation(token, data!.applied!.id))) { keptToast('Annulation de la 2e délibération'); setAsk(null); return; } toast.success('Deuxième délibération annulée : les % peuvent être corrigés.'); setAsk(null); load(); onDone?.(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  return <section className="prp" aria-label="Repêchage et deuxième délibération">
    <h4>Repêchage — 2e session</h4>
    {locked ? <div className="pdl-done" role="status"><NavGlyph g="checkCircle" size={18}/><span>2e délibération validée le {new Date(data.applied!.at).toLocaleDateString('fr-FR')}
      {data.applied!.by ? ` par ${data.applied!.by}` : ''}.</span>
      {data.can_apply && <Button size="sm" icon="sync" disabled={busy} onClick={() => setAsk('cancel')}>Annuler la 2e délibération</Button>}</div>
      : <p className="pc-intro">Chaque enseignant encode le repêchage <b>en %</b> dans son cours. EduSync applique la loi : <b>moins de 50 %</b> à un repêchage,
        l’élève a échoué.</p>}
    <div className="pdl-summary" role="group" aria-label="Résumé">
      <div className="pdl-sum info ok"><b>{s.reussi}</b><small>ont réussi</small></div>
      <div className="pdl-sum info bad"><b>{s.echoue}</b><small>ont échoué</small></div>
      <div className="pdl-sum info warn"><b>{s.attente}</b><small>en attente</small></div>
      <div className="pdl-sum info"><b>{s.missing}</b><small>% à encoder</small></div></div>
    <ol className="pdl-list">{data.pupils.map(p => <Pupil key={p.student_id} p={p} token={token} classId={classId} locked={locked} canApply={data.can_apply}
      override={overrides[p.student_id]} onSaved={setData}
      onOverride={o => setOverrides(x => { const n = {...x}; if (o) n[p.student_id] = o; else delete n[p.student_id]; return n; })}/>)}</ol>
    {!locked && data.can_apply && <div className="pdl-foot"><Button variant="primary" icon="checkCircle" disabled={busy || badOverride || waiting > 0} onClick={() => setAsk('apply')}>
      {waiting ? `${waiting} élève${waiting > 1 ? 's' : ''} en attente d’un %` : badOverride ? 'Écrivez le motif des décisions changées' : 'Valider la 2e délibération'}</Button>
      <small>{s.reussi} réussi{s.reussi > 1 ? 's' : ''} · {s.echoue} échec{s.echoue > 1 ? 's' : ''}</small></div>}
    {ask === 'apply' && <div className="pgb-warn" role="alertdialog" aria-label="Valider la deuxième délibération"><b>Valider la 2e délibération de {label} ?</b>
      <small>Les bulletins diront « passe » ou « double » ; les % de repêchage s’écrivent dans leur colonne.</small>
      <div className="pgb-synth"><Button variant="primary" disabled={busy} onClick={() => void apply()}>{busy ? 'Validation…' : 'Oui, valider'}</Button>
        <Button disabled={busy} onClick={() => setAsk(null)}>Non</Button></div></div>}
    {ask === 'cancel' && <div className="pgb-warn" role="alertdialog" aria-label="Annuler la deuxième délibération"><b>Annuler la 2e délibération ?</b>
      <small>Les % restent ; vous pourrez les corriger puis valider de nouveau.</small>
      <div className="pgb-synth"><Button variant="primary" disabled={busy} onClick={() => void cancel()}>{busy ? 'Annulation…' : 'Oui, annuler'}</Button>
        <Button disabled={busy} onClick={() => setAsk(null)}>Non</Button></div></div>}
  </section>;
}

/** « Mes classes »: the teacher's repêchages still to give, one card per class and course. */
export function MyRepechages({token, onOpen}: {token: string; onOpen: (classId: string, label: string) => void}) {
  const [items, setItems] = useState<MyRepechage[] | null>(null);
  useEffect(() => { getMyRepechages(token).then(x => setItems(x.items)).catch(() => setItems([])); }, [token]);
  if (!items?.length) return null;
  return <section className="prp-mine" aria-label="Repêchages à encoder"><b>Repêchages à encoder</b>
    <ul>{items.map(i => <li key={`${i.class_id}-${i.course_code}`}><button type="button" onClick={() => onOpen(i.class_id, i.class_label)}>
      <span><b>{i.class_label}</b> · {i.course_label ?? i.course_code}<small>{i.pupils} élève{i.pupils > 1 ? 's' : ''}
        {i.missing ? ` · ${i.missing} % à encoder` : ' · tout est encodé'}</small></span>
      <NavGlyph g="chevronRight" size={16}/></button></li>)}</ul></section>;
}

/** The teacher's screen for one class (from « Repêchages à encoder »). */
export function RepechageScreen({token, classId, label, onBack}: {token: string; classId: string; label: string; onBack: () => void}) {
  return <div className="pdl">
    <div className="pgb-head"><button type="button" className="pgr-back" onClick={onBack}><NavGlyph g="chevronLeft" size={18}/>Mes classes</button>
      <h3>Repêchage — {label}</h3></div>
    <RepechagePanel token={token} classId={classId} label={label}/>
  </div>;
}
