import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {toast} from 'sonner';
import {applyDeliberation, cancelDeliberation, getDeliberationCriteria, getDeliberationPreview, putDeliberationCriteria,
  type DeliberationCriteria, type DeliberationPreview, type DeliberationPupil} from './api';
import {friendlyError} from './platform/errors';
import {hasFinance} from './finance_module';
import {NavGlyph} from './platform/nav_icons';
import {Button, Skeleton} from './platform/ui';
import {RepechagePanel} from './pedagogy_repechage';
import {keptToast, wasKept} from './offline/kept';
import {useEntryKey} from './platform/entry_key';

/* V2 — the first deliberation of the year (owner 2026-11-27, préfet des études: « la délibération se fait ensemble ; chaque
   école fixe ses critères »). One screen, in the order of the conseil de classe: the criteria → what EduSync proposes
   (a side-effect free preview: counts first, then pupil by pupil, every point moved shown before → after) → the conseil
   leaves a pupil out of the adjustments or changes a decision with a motive → « Valider ». Cancellable: the marks before
   come back. Patterns: preview-then-apply with a per-change diff and counts, an undo that compensates (no deletion). */

const DECISION_TONE: Record<string, string> = {REUSSITE: 'ok', REPECHAGE: 'warn', RATTRAPAGE: 'warn', ECHEC: 'bad', NON_DELIBERE: 'bad'};
const PERIOD: Record<string, string> = {P1: '1re P.', P2: '2e P.', EX1: 'Exam. 1', P3: '3e P.', P4: '4e P.', EX2: 'Exam. 2', P5: '5e P.', P6: '6e P.', EX3: 'Exam. 3'};
const pc = (v: number | null) => v === null || v === undefined ? '—' : `${v.toFixed(1).replace('.', ',')} %`;

function CriteriaCard({token, classId, onSaved}: {token: string; classId: string; onSaved: () => void}) {
  const [c, setC] = useState<DeliberationCriteria | null>(null); const [edit, setEdit] = useState(false); const [busy, setBusy] = useState(false);
  const [f, setF] = useState({deliberate_from: '50', success: '50', light_margin: '10', max_light: '', financial_courses: '0', scope: 'CLASS'});
  const entry = useEntryKey(token, !!c), latest = useRef(token); latest.current = token;
  const load = useCallback(() => { getDeliberationCriteria(latest.current, classId).then(x => { setC(x);
    setF({deliberate_from: String(x.deliberate_from), success: String(x.success), light_margin: String(x.light_margin), max_light: x.max_light === null ? '' : String(x.max_light),
      financial_courses: String(x.financial_courses ?? 0),
      scope: x.can_edit_school && x.source !== 'CLASS' ? (x.source === 'LEVEL' ? 'LEVEL' : 'SCHOOL') : 'CLASS'}); }).catch(e => toast.error(friendlyError(e))); }, [entry, classId]);
  useEffect(load, [load]);
  if (!c) return <Skeleton lines={2}/>;
  const from = {DEFAULT: 'par défaut (la loi)', SCHOOL: 'de toute l’école', LEVEL: `des ${c.level_label}`, CLASS: 'de cette classe'}[c.source];
  async function save() {
    setBusy(true);
    try { await putDeliberationCriteria(token, {class_id: classId, scope: f.scope as 'SCHOOL' | 'LEVEL' | 'CLASS', deliberate_from: Number(f.deliberate_from),
      success: Number(f.success), light_margin: Number(f.light_margin), max_light: f.max_light === '' ? null : Number(f.max_light),
      financial_courses: Number(f.financial_courses || 0)});
      toast.success('Critères enregistrés : l’aperçu est recalculé.'); setEdit(false); load(); onSaved(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  const field = (k: keyof typeof f, label: string, hint: string) => <label className="pdl-field"><span>{label}</span>
    <input inputMode="decimal" value={f[k]} onChange={e => setF(x => ({...x, [k]: e.target.value.replace(/[^\d.,]/g, '').replace(',', '.')}))}/><small>{hint}</small></label>;
  return <section className="pdl-card" aria-label="Critères de délibération">
    <header><b>Critères {from}</b>{(c.can_edit_class || c.can_edit_school) && !edit && <Button size="sm" onClick={() => setEdit(true)}>Changer</Button>}</header>
    {!edit ? <ul className="pdl-crit">
      <li><b>{c.deliberate_from} %</b><small>délibéré à partir de</small></li>
      <li><b>{c.success} %</b><small>pour réussir</small></li>
      <li><b>{c.light_margin} %</b><small>marge d’un échec léger</small></li>
      <li><b>{c.max_light ?? 'sans limite'}</b><small>échecs légers effaçables</small></li>
      <li><b>{c.repechage ? 'Oui' : 'Non'}</b><small>repêchage dans cette classe</small></li>
      {hasFinance() && <li><b>{c.financial_courses ? `${c.financial_courses} cours` : 'Non'}</b><small>règle financière</small></li>}
    </ul> : <div className="pdl-edit">
      {field('deliberate_from', 'Délibéré à partir de (%)', 'ex. 47 : les élèves de 47 à 50 % sont relevés')}
      {field('success', 'Pour réussir (%)', 'la loi : 50')}
      {field('light_margin', 'Marge d’un échec léger (%)', 'ex. 10 : à moins de 10 % sous la moitié du cours')}
      {field('max_light', 'Échecs légers effaçables', 'vide = sans limite')}
      {hasFinance() && <label className="pdl-field"><span>Règle financière</span><select value={f.financial_courses} onChange={e => setF(x => ({...x, financial_courses: e.target.value}))}>
        <option value="0">Non appliquée</option><option value="1">1 grand cours</option><option value="2">2 grands cours</option><option value="3">3 grands cours</option></select>
        <small>Un élève qui a réussi mais a des frais en retard sort au repêchage dans ces cours ; ses points de repêchage ne comptent pas.</small></label>}
      <label className="pdl-field"><span>Pour</span><select value={f.scope} onChange={e => setF(x => ({...x, scope: e.target.value}))}>
        {c.can_edit_class && <option value="CLASS">Cette classe seulement</option>}
        {c.can_edit_school && <option value="LEVEL">Toutes les {c.level_label}</option>}
        {c.can_edit_school && <option value="SCHOOL">Toute l’école</option>}</select></label>
      <div className="pdl-actions"><Button variant="primary" disabled={busy} onClick={() => void save()}>{busy ? 'Enregistrement…' : 'Enregistrer'}</Button>
        <Button disabled={busy} onClick={() => setEdit(false)}>Annuler</Button></div>
    </div>}
  </section>;
}

type Choice = {decision: string; motive: string; repechage?: string[]};
function PupilRow({p, applied, excluded, onExclude, override, onOverride, courses}: {p: DeliberationPupil; applied: boolean; excluded: boolean;
  onExclude: (v: boolean) => void; override?: Choice; onOverride: (o?: Choice) => void; courses: string[]}) {
  const [open, setOpen] = useState(false);
  const decision = override?.decision ?? p.decision;
  return <li className={`pdl-pupil ${DECISION_TONE[decision] ?? ''}`}>
    <button type="button" className="pdl-head" aria-expanded={open} onClick={() => setOpen(x => !x)}>
      <span className="pdl-name">{p.name}<small>{pc(p.percent_before)}{p.moves.length && !excluded ? ` → ${pc(p.percent_after)}` : ''}</small></span>
      {p.financial && !override && <em className="pdl-chip warn">Règle financière</em>}
      <em className={`pdl-chip ${DECISION_TONE[decision] ?? ''}`}>{override ? 'Changée : ' : ''}{{REUSSITE: 'Réussite', REPECHAGE: 'Repêchage', RATTRAPAGE: 'Rattrapage', ECHEC: 'Échec', NON_DELIBERE: 'Non délibéré'}[decision]}</em>
      <NavGlyph g={open ? 'chevronDown' : 'chevronRight'} size={16}/>
    </button>
    {open && <div className="pdl-body">
      {p.financial && <p className="pdl-fin"><b>Règle financière de l’école :</b> l’élève a réussi mais a des frais en retard. Il sort au repêchage ; ses points
        de repêchage ne comptent pas.</p>}
      {p.repechage.length > 0 && <p><b>Repêchage :</b> {p.repechage.join(', ')}</p>}
      {p.rattrapage.length > 0 && <p><b>Rattrapage (examen manqué) :</b> {p.rattrapage.join(', ')}</p>}
      {p.moves.length > 0 && <table className="pdl-moves"><thead><tr><th>Cours</th><th>Colonne</th><th>Avant</th><th>Après</th><th>Pourquoi</th></tr></thead>
        <tbody>{p.moves.map((m, i) => <tr key={i} className={m.after > m.before ? 'up' : 'down'}><td>{m.course_label}</td><td>{PERIOD[m.period] ?? m.period}</td>
          <td>{m.before}</td><td><b>{m.after}</b></td><td>{m.reason === 'RELEVEMENT' ? 'Relèvement' : 'Péréquation'}</td></tr>)}</tbody></table>}
      {(p as any).motive && <p><b>Motif :</b> {(p as any).motive}</p>}
      {!applied && <div className="pdl-tools">
        {p.moves.length > 0 && <label className="pdl-check"><input type="checkbox" checked={!excluded} onChange={e => onExclude(!e.target.checked)}/> Appliquer ces ajustements</label>}
        <label className="pdl-field"><span>Décision du conseil</span>
          <select value={override?.decision ?? ''} onChange={e => onOverride(e.target.value ? {decision: e.target.value, motive: override?.motive ?? ''} : undefined)}>
            <option value="">Celle proposée</option><option value="REUSSITE">Réussite</option><option value="REPECHAGE">Repêchage</option>
            <option value="RATTRAPAGE">Rattrapage</option><option value="ECHEC">Échec</option></select></label>
        {override && <label className="pdl-field"><span>Motif (obligatoire)</span><input value={override.motive} placeholder="ex. décision du conseil de classe"
          onChange={e => onOverride({...override, motive: e.target.value})}/></label>}
      </div>}
      {!applied && override?.decision === 'REPECHAGE' && <fieldset className="pdl-pick"><legend>Cours du repêchage</legend>
        {courses.map(c => { const on = (override.repechage ?? p.repechage).includes(c);
          return <label key={c} className="pdl-check"><input type="checkbox" checked={on} onChange={e => {
            const now = new Set(override.repechage ?? p.repechage); if (e.target.checked) now.add(c); else now.delete(c);
            onOverride({...override, repechage: courses.filter(x => now.has(x))}); }}/>{c}</label>; })}</fieldset>}
    </div>}
  </li>;
}

export function DeliberationScreen({token, classId, label, onBack}: {token: string; classId: string; label: string; onBack: () => void}) {
  const [data, setData] = useState<DeliberationPreview | null>(null); const [busy, setBusy] = useState(false); const [ask, setAsk] = useState<'apply' | 'cancel' | null>(null);
  const [excluded, setExcluded] = useState<Set<string>>(new Set()); const [overrides, setOverrides] = useState<Record<string, Choice>>({});
  const [filter, setFilter] = useState('ALL');
  const load = useCallback(() => { getDeliberationPreview(token, classId).then(setData).catch(e => toast.error(friendlyError(e))); }, [token, classId]);
  useEffect(load, [load]);
  const shown = useMemo(() => (data?.pupils ?? []).filter(p => filter === 'ALL' || (overrides[p.student_id]?.decision ?? p.decision) === filter), [data, filter, overrides]);
  if (!data) return <Skeleton lines={8}/>;
  const s = data.summary; const applied = !!data.applied;
  const badOverride = Object.entries(overrides).some(([sid, o]) => o.motive.trim().length < 5
    || (o.decision === 'REPECHAGE' && !(o.repechage ?? data.pupils.find(p => p.student_id === sid)?.repechage ?? []).length));
  async function apply() {
    setBusy(true);
    try { const out = await applyDeliberation(token, {class_id: classId, exclude: [...excluded], overrides: Object.entries(overrides).map(([student_id, o]) => ({student_id, ...o}))});
      if (wasKept(out)) { keptToast('Délibération'); setAsk(null); return; }
      toast.success('Délibération validée : les nouvelles cotes sont sur les bulletins.'); setAsk(null); setExcluded(new Set()); setOverrides({}); load(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  async function cancel() {
    setBusy(true);
    try { if (wasKept(await cancelDeliberation(token, data!.applied!.id))) { keptToast('Annulation de la délibération'); setAsk(null); return; } toast.success('Délibération annulée : les cotes d’avant sont revenues.'); setAsk(null); load(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  const chips: [string, string, number][] = [['ALL', 'Tous', s.pupils], ['REUSSITE', 'Réussites', s.reussite], ['REPECHAGE', 'Repêchages', s.repechage],
    ['RATTRAPAGE', 'Rattrapages', s.rattrapage], ['ECHEC', 'Échecs', s.echec], ['NON_DELIBERE', 'Non délibérés', s.non_delibere]];
  return <div className="pdl">
    <div className="pgb-head"><button type="button" className="pgr-back" onClick={onBack}><NavGlyph g="chevronLeft" size={18}/>{label}</button>
      <h3>Délibération de fin d’année — 1re session</h3></div>
    {applied ? <div className="pdl-done" role="status"><NavGlyph g="checkCircle" size={18}/><span>Validée le {new Date(data.applied!.at).toLocaleDateString('fr-FR')}
      {data.applied!.by ? ` par ${data.applied!.by}` : ''} : les nouvelles cotes sont sur les bulletins, les anciennes restent dans l’historique.</span>
      {data.can_apply && !data.applied!.second_round && <Button size="sm" icon="sync" disabled={busy} onClick={() => setAsk('cancel')}>Annuler la délibération</Button>}</div>
      : <CriteriaCard token={token} classId={classId} onSaved={load}/>}
    <p className="pc-intro">{applied ? 'Décisions de la délibération :' : <>Voici ce qu’EduSync <b>propose</b> avec ces critères. Rien n’est encore écrit :
      ouvrez un élève pour voir chaque point ajouté ou déplacé, retirez-le des ajustements ou changez sa décision avec un motif, puis validez.</>}</p>
    <div className="pdl-summary" role="group" aria-label="Résumé">{chips.map(([k, l, n]) => <button key={k} type="button" aria-pressed={filter === k}
      className={`pdl-sum ${filter === k ? 'on' : ''} ${DECISION_TONE[k] ?? ''}`} onClick={() => setFilter(k)}><b>{n}</b><small>{l}</small></button>)}
      <div className="pdl-sum info"><b>{s.releves}</b><small>relevés</small></div><div className="pdl-sum info"><b>{s.perequations}</b><small>péréquations</small></div></div>
    <ol className="pdl-list">{shown.map(p => <PupilRow key={p.student_id} p={p} applied={applied} excluded={excluded.has(p.student_id)}
      onExclude={v => setExcluded(x => { const n = new Set(x); if (v) n.add(p.student_id); else n.delete(p.student_id); return n; })}
      courses={data.courses ?? []}
      override={overrides[p.student_id]} onOverride={o => setOverrides(x => { const n = {...x}; if (o) n[p.student_id] = o; else delete n[p.student_id]; return n; })}/>)}</ol>
    {applied && s.repechage > 0 && <RepechagePanel token={token} classId={classId} label={label} onDone={load}/>}
    {!applied && data.can_apply && <div className="pdl-foot"><Button variant="primary" icon="checkCircle" disabled={busy || badOverride} onClick={() => setAsk('apply')}>
      {badOverride ? 'Écrivez le motif (et les cours d’un repêchage)' : 'Valider la délibération'}</Button>
      <small>{s.releves} relevé{s.releves > 1 ? 's' : ''}{excluded.size ? ` (${excluded.size} retiré${excluded.size > 1 ? 's' : ''})` : ''} · {Object.keys(overrides).length} décision(s) changée(s)</small></div>}
    {ask === 'apply' && <div className="pgb-warn" role="alertdialog" aria-label="Valider la délibération"><b>Valider la délibération de {label} ?</b>
      <small>Les cotes ajustées s’écrivent sur les bulletins ; les anciennes restent dans l’historique et vous pourrez annuler.</small>
      <div className="pgb-synth"><Button variant="primary" disabled={busy} onClick={() => void apply()}>{busy ? 'Validation…' : 'Oui, valider'}</Button>
        <Button disabled={busy} onClick={() => setAsk(null)}>Non</Button></div></div>}
    {ask === 'cancel' && <div className="pgb-warn" role="alertdialog" aria-label="Annuler la délibération"><b>Annuler la délibération ?</b>
      <small>Toutes les cotes reviennent comme avant la délibération.</small>
      <div className="pgb-synth"><Button variant="primary" disabled={busy} onClick={() => void cancel()}>{busy ? 'Annulation…' : 'Oui, annuler'}</Button>
        <Button disabled={busy} onClick={() => setAsk(null)}>Non</Button></div></div>}
  </div>;
}
