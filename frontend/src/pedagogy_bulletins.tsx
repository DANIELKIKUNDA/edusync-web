import React, {useCallback, useEffect, useRef, useState} from 'react';
import {toast} from 'sonner';
import {applyE13, cancelE13, saveE13Centre, cancelProclamation, downloadBulletins, downloadProclamationArchive, downloadE13Sheet, downloadProclamation, downloadSynthesis, getBulletinAvailability, getClassResults, getE13,
  getGradeProgress, getMissingMarks, getMyTeaching, getProclamationState, proclaimColumn,
  type BulletinAvailability, type ClassResults, type E13View, type MissingMarks, type ProclamationState} from './api';
import {DeliberationScreen} from './pedagogy_deliberation';
import {GradeEntry} from './pedagogy_grades';
import {friendlyError} from './platform/errors';
import {useLive} from './platform/live';
import {NavGlyph} from './platform/nav_icons';
import {Button, Skeleton} from './platform/ui';
import {ModelChangeDialog} from './pedagogy_model_change';
import {ModelChangeHistory} from './pedagogy_model_history';
import {ReasonDialog} from './pedagogy_calendar';
import {keptToast, wasKept} from './offline/kept';
import {rememberOpenedClass} from './offline/pedagogy_sync';
import {RepriseScreen} from './pedagogy_reprise';
import {useEntryKey} from './platform/entry_key';

/* V2 lot 4 — « Bulletins » (owner 2026-11-23: « des bulletins identiques aux vrais … utilisés comme archives ; l'enseignant
   va les utiliser pour remplir les bulletins cartonnés »). One task per screen: choose the class → see its results →
   print. The PDF is the real MINEDUC page of the class, filled by the server (the screen only shows and downloads).
   The direction sees the classes of its sections; a titular sees the classes he holds. */

type ClassItem = {class_id: string; label: string; section_label: string; section_code?: string; structure?: string | null;
  period?: string | null; left?: number};
/* the columns of a year, as the server names them (domain.results.STRUCTURES / LABELS) */
const COLUMNS: Record<string, [string, string][]> = {
  SEMESTRIEL: [['P1', '1re période'], ['P2', '2e période'], ['EX1', 'Examen 1'], ['TOT_S1', '1er semestre'], ['P3', '3e période'], ['P4', '4e période'],
    ['EX2', 'Examen 2'], ['TOT_S2', '2e semestre'], ['TG', 'Année (total général)']],
  TRIMESTRIEL: [['P1', '1re période'], ['P2', '2e période'], ['EX1', 'Examen 1'], ['TOT_T1', '1er trimestre'], ['P3', '3e période'], ['P4', '4e période'],
    ['EX2', 'Examen 2'], ['TOT_T2', '2e trimestre'], ['P5', '5e période'], ['P6', '6e période'], ['EX3', 'Examen 3'], ['TOT_T3', '3e trimestre'],
    ['TG', 'Année (total général)']],
};
const fileOf = (s: string) => s.normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/[^\w-]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');

export function BulletinsTab({token, direction, canChangeModel = false}: {token: string; direction: boolean; canChangeModel?: boolean}) {
  const [classes, setClasses] = useState<ClassItem[] | null>(null); const [error, setError] = useState('');
  const [open, setOpen] = useState<ClassItem | null>(null);
  useEffect(() => {
    (direction ? getGradeProgress(token).then(r => r.items.map(i => ({class_id: i.class_id, label: i.label, section_label: i.section_label,
      section_code: i.section_code, structure: i.structure, period: i.period, left: Math.max(0, i.courses - i.complete)})))
               : getMyTeaching(token).then(r => r.titular_of.map(t => ({class_id: t.class_id, label: t.label, section_label: 'Mes classes'}))))
      .then(setClasses).catch(e => setError(friendlyError(e)));
  }, [token, direction]);
  if (error) return <div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/><div><b>Bulletins indisponibles</b><small>{error}</small></div></div>;
  if (!classes) return <Skeleton lines={6}/>;
  if (open) return <ClassBulletins token={token} item={open} canChangeModel={canChangeModel} onBack={() => setOpen(null)}/>;
  if (!classes.length) return <p className="pc-intro">{direction ? 'Aucune classe avec un programme en service.' : 'Vous n’êtes titulaire d’aucune classe.'}</p>;
  const sections = [...new Set(classes.map(c => c.section_label))];
  return <>
    <p className="pc-intro">Le bulletin est la <b>page officielle de l’État</b>, remplie par EduSync : chaque cote est à la place où
      l’enseignant la recopie sur le bulletin cartonné.</p>
    {sections.map(sec => <section key={sec} className="pg-section"><h3>{sec}</h3>
      {direction && <SectionSynthesis token={token} section={sec} classes={classes.filter(c => c.section_label === sec)}/>}
      <ul className="pgb-classes">{classes.filter(c => c.section_label === sec).map(c => <li key={c.class_id}>
        <button type="button" onClick={() => setOpen(c)}><b>{c.label}</b>
          {c.left === undefined ? <span>Résultats et bulletins</span>
            : <span className={`pc-chip ${c.left ? 'pc-warn' : 'pc-ok'}`}>{c.period ? `${c.period} · ` : ''}{c.left ? `${c.left} cours à finir` : 'Prêt'}</span>}
          <NavGlyph g="chevronRight" size={16}/></button>
      </li>)}</ul></section>)}
    <ModelChangeHistory token={token}/>
  </>;
}

/* The section's « synthèse des résultats » (parent SYN-TPL-01): every class of the section, one column, for the direction. */
function SectionSynthesis({token, section, classes}: {token: string; section: string; classes: ClassItem[]}) {
  const code = classes.find(c => c.section_code)?.section_code;
  const structure = classes.find(c => c.structure)?.structure ?? 'SEMESTRIEL';
  const [column, setColumn] = useState('P1'); const [busy, setBusy] = useState(false);
  if (!code) return null;
  async function print() {
    setBusy(true);
    try { await downloadSynthesis(token, code!, column, `synthese-${fileOf(section)}-${column}.pdf`); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  return <div className="pgb-synth">
    <label className="pgb-col">Synthèse des résultats de
      <select value={column} onChange={e => setColumn(e.target.value)}>
        {(COLUMNS[structure] ?? COLUMNS.SEMESTRIEL).map(([c, l]) => <option key={c} value={c}>{l}</option>)}</select></label>
    <Button icon="print" disabled={busy} onClick={() => void print()}>{busy ? 'Préparation…' : `Synthèse de la section (${classes.length} classes)`}</Button>
  </div>;
}

const PERIOD_LABEL: Record<string, string> = {P1: '1re période', P2: '2e période', P3: '3e période', P4: '4e période', P5: '5e période', P6: '6e période',
  EX1: 'examen 1', EX2: 'examen 2', EX3: 'examen 3'};

/* Lot 4f (owner 2026-11-26) — « une intelligence qui analyse tout ça en quelques secondes »: every pupil who stays non classé,
   the marks he misses, why (arrived after the period, absent, not given), what it blocks, and — when this user may give
   it — the button that opens the right sheet at the right period. Rules, computed by the server: free, offline, private. */
function MissingPanel({data, onGive}: {data: MissingMarks; onGive: (course: string, period: string) => void}) {
  const [all, setAll] = useState(false);
  if (!data.pupils.length) return <p className="pgb-ok"><NavGlyph g="check" size={16}/>{data.summary}</p>;
  const shownPupils = all ? data.pupils : data.pupils.slice(0, 5);
  return <section className="pgb-missing" aria-label="Ce qui empêche de classer">
    <h3><NavGlyph g="sparkles" size={18}/>{data.summary}</h3>
    <ul>{shownPupils.map(p => <li key={p.student_id}>
      <b>{p.name}</b><small>{p.sentence}</small>
      <div className="pgb-gaps">{p.courses.flatMap(c => c.gaps.map(g => {
        const what = `${c.label} · ${PERIOD_LABEL[g.period] ?? g.period}`;
        return g.can_enter ? <Button key={c.course_code + g.period} size="sm" icon="plus" onClick={() => onGive(c.course_code, g.period)}>Donner : {what}</Button>
          : <span key={c.course_code + g.period} className="pgb-gap">{what}<em>{g.reason_label}{c.teacher ? ` · ${c.teacher}` : ''}</em></span>;
      }))}</div>
    </li>)}</ul>
    {data.pupils.length > 5 && <button type="button" className="pcd-follow" onClick={() => setAll(x => !x)}>{all ? 'Voir moins' : `Voir les ${data.pupils.length} élèves`}</button>}
  </section>;
}

/* Lot 4g (owner 2026-11-26: « mon système doit être comme un agent IA ») — the assistant of the class: the one thing to do
   now, and « Proclamer » for the titular (or the direction). With pupils still non classés it asks first, never blocks. */
function ClassAssistant({token, state, column, onDone, onColumn}: {token: string; state: ProclamationState; column: string; onDone: () => void; onColumn: (c: string) => void}) {
  const [busy, setBusy] = useState(false); const [ask, setAsk] = useState<{message: string; names: string[]} | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const col = state.columns.find(c => c.code === column);
  async function reprint() {
    if (!col?.proclaimed) return;
    setBusy(true);
    try { await downloadProclamationArchive(token, col.proclaimed.id, `proclamation-lue-${state.class.label}-${column}.pdf`.replace(/\s+/g, '-')); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  async function go(accept = false) {
    // asked on the phone itself when pupils are still non classés (the copy of the class says so) — also without network
    if (!accept && col && col.non_classified > 0) { setAsk({message: `${col.non_classified} élève${col.non_classified > 1 ? 's' : ''} encore non classé${col.non_classified > 1 ? 's' : ''} : proclamer quand même ? Ils seront non classés sur la liste.`, names: []}); return; }
    setBusy(true);
    try {
      const out = await proclaimColumn(token, {class_id: state.class.id, column, accept_non_classes: accept});
      if (wasKept(out)) { setAsk(null); keptToast('Proclamation'); return; }
      if ('confirm' in out) { setAsk({message: out.message, names: out.names}); return; }
      setAsk(null); toast.success(`Résultats proclamés : la liste est gardée telle qu’elle a été lue (${out.classified} classés${out.non_classified ? `, ${out.non_classified} non classés` : ''}).`);
      onDone();
    } catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  return <section className={`pgb-agent ${state.next?.kind === 'READY' ? 'ready' : ''}`} aria-label="Assistant de la classe">
    {state.next && <p><NavGlyph g="sparkles" size={18}/><span>{state.next.message}</span>
      {state.next.column !== column && <button type="button" className="pcd-follow" onClick={() => onColumn(state.next!.column)}>Voir</button>}</p>}
    {col?.proclaimed ? <p className="pgb-done"><NavGlyph g="checkCircle" size={18}/><span>{col.label} proclamé le {new Date(col.proclaimed.at).toLocaleDateString('fr-FR')}
      {col.proclaimed.by ? ` par ${col.proclaimed.by}` : ''} : la liste est gardée telle qu’elle a été lue.</span>
      <span className="pgb-synth"><Button size="sm" icon="print" disabled={busy} onClick={() => void reprint()}>Réimprimer la liste lue</Button>
        {state.can_cancel && <Button size="sm" variant="quiet" disabled={busy} onClick={() => setCancelling(true)}>Annuler la proclamation</Button>}</span></p>
      : col?.over && state.can_proclaim ? <Button variant={col.ready ? 'primary' : 'secondary'} icon="checkCircle" disabled={busy} onClick={() => void go()}>
        {busy ? 'Proclamation…' : `Proclamer — ${col.label.toLowerCase()}`}</Button>
      : col && !col.over ? <small>{col.label} : on proclame quand la période est finie.</small> : null}
    {ask && <div className="pgb-warn" role="alertdialog" aria-label="Proclamer quand même ?">
      <b>{ask.message}</b>{ask.names.length > 0 && <small>{ask.names.join(' · ')}</small>}
      <div className="pgb-synth"><Button variant="primary" disabled={busy} onClick={() => void go(true)}>Proclamer quand même</Button>
        <Button disabled={busy} onClick={() => setAsk(null)}>Attendre les cotes</Button></div></div>}
    {cancelling && col?.proclaimed && <ReasonDialog title={`Annuler la proclamation — ${col.label.toLowerCase()}`}
      hint="Exceptionnel (liste proclamée par erreur). La liste lue reste dans les archives avec votre motif ; on pourra proclamer à nouveau."
      placeholder="Ex. : liste proclamée avant les cotes de rattrapage"
      onClose={() => setCancelling(false)} onConfirm={async reason => { const id = col.proclaimed!.id; setCancelling(false);
        try { if (wasKept(await cancelProclamation(token, id, reason))) { keptToast('Annulation de la proclamation'); return; } toast.success('Proclamation annulée : la liste reste dans les archives.'); onDone(); }
        catch (e) { toast.error(friendlyError(e)); } }}/>}
  </section>;
}

/* E13 (owner 2026-11-27: « on pleure à cause de ce travail ») — for a 4e only: the titular types each pupil's percentage of
   the year; every mark of the year is redone at once (the pupil's profile kept), the archive bulletins are ready to print,
   the fiche E13 too. The marks before stay in the history; the decision can be cancelled. */
function E13Panel({token, classId, label, onDone}: {token: string; classId: string; label: string; onDone: () => void}) {
  const [view, setView] = useState<E13View | null | undefined>(undefined);
  const [pct, setPct] = useState<Record<string, string>>({}); const [busy, setBusy] = useState(false); const [ask, setAsk] = useState<'apply' | 'cancel' | null>(null);
  const [paste, setPaste] = useState(false); const [pasted, setPasted] = useState('');
  const [centre, setCentre] = useState('');
  const entry = useEntryKey(token, !!view), latest = useRef(token); latest.current = token;
  const load = useCallback(() => {
    getE13(latest.current, classId).then(v => { setView(v); setCentre(v?.centre_code ?? ''); if (v) setPct(Object.fromEntries(v.pupils.map(p => [p.student_id, p.percent ? String(Math.round(Number(p.percent.replace(',', '.')))) : '']))); })
      .catch(() => setView(null));
  }, [entry, classId]);
  useEffect(load, [load]);
  if (!view) return null;
  const bad = view.pupils.filter(p => !/^\d{1,3}$/.test(pct[p.student_id] ?? '') || Number(pct[p.student_id]) > 100);
  function fromPaste() {
    const nums = pasted.split(/[\s;,]+/).map(x => x.trim()).filter(Boolean);
    setPct(Object.fromEntries(view!.pupils.map((p, i) => [p.student_id, nums[i] ?? pct[p.student_id] ?? ''])));
    setPaste(false); setPasted('');
  }
  async function apply() {
    setBusy(true);
    try { const out = await applyE13(token, classId, view!.pupils.map(p => ({student_id: p.student_id, percent: Number(pct[p.student_id])})));
      if (wasKept(out)) { keptToast('Points E13'); setAsk(null); return; }
      toast.success(`Points E13 appliqués : les bulletins de ${out.items.length} élèves sont refaits.`); setAsk(null); load(); onDone(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  async function saveCentre() {
    setBusy(true);
    try { const out = await saveE13Centre(token, classId, centre);
      if (wasKept(out)) { keptToast('Code du centre'); return; }
      toast.success(`Code du centre ${out.centre_code} : il s’imprime sur le bulletin de chaque élève de la classe.`); load(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  async function cancel() {
    setBusy(true);
    try { if (wasKept(await cancelE13(token, view!.active!.id))) { keptToast('Annulation des points E13'); setAsk(null); return; } toast.success('Points E13 annulés : les cotes d’avant sont revenues.'); setAsk(null); load(); onDone(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  return <section className="pgb-e13" aria-label="Points E13">
    <h3><NavGlyph g="sparkles" size={18}/>Points E13 — {label}</h3>
    {/* owner 2026-12-14: every pupil of the class sits the Examen d'État in the same centre: the code is typed once */}
    <div className="pgb-centre">
      {view.can_apply ? <>
        <label htmlFor={`centre-${classId}`}>Code du centre de l’Examen d’État</label>
        <div className="pgb-synth">
          <input id={`centre-${classId}`} inputMode="numeric" maxLength={12} value={centre} placeholder="ex. 40213" autoComplete="off"
            onChange={e => setCentre(e.target.value.toUpperCase().replace(/[^0-9A-Z]/g, '').slice(0, 12))}/>
          <Button size="sm" variant={view.centre_code ? undefined : 'primary'} disabled={busy || !centre || centre === (view.centre_code ?? '')}
            onClick={() => void saveCentre()}>{view.centre_code ? 'Changer' : 'Enregistrer'}</Button>
        </div>
        <small>Tapé une seule fois : il s’imprime sur le bulletin de chaque élève de la classe.</small>
      </> : <p>Code du centre de l’Examen d’État : <b>{view.centre_code || 'pas encore donné par le titulaire'}</b></p>}
    </div>
    {view.active ? <>
      <p>Appliqués le {new Date(view.active.applied_at).toLocaleDateString('fr-FR')}{view.active.by ? ` par ${view.active.by}` : ''} : les bulletins archives
        donnent exactement ces pourcentages. Maximum général : <b>{view.maximum}</b>.</p>
      <div className="pgb-synth">
        <Button variant="primary" icon="print" onClick={() => void downloadE13Sheet(token, classId, `fiche-E13-${label}.pdf`).catch(e => toast.error(friendlyError(e)))}>Fiche E13</Button>
        {view.can_apply && <Button icon="sync" disabled={busy} onClick={() => setAsk('cancel')}>Annuler les points E13</Button>}
      </div>
      {ask === 'cancel' && <div className="pgb-warn" role="alertdialog" aria-label="Annuler les points E13"><b>Remettre les cotes d’avant l’E13 ?</b>
        <small>Toutes les cotes de l’année reviennent comme avant. Vous pourrez fixer d’autres pourcentages ensuite.</small>
        <div className="pgb-synth"><Button variant="primary" disabled={busy} onClick={() => void cancel()}>{busy ? 'Annulation…' : 'Oui, annuler'}</Button>
          <Button disabled={busy} onClick={() => setAsk(null)}>Non</Button></div></div>}
    </> : view.can_apply ? <>
      <p>Tapez le <b>pourcentage de fin d’année</b> de chaque élève (un nombre entier). EduSync refait toutes les cotes de l’année pour l’obtenir,
        en gardant le profil de chaque élève : fort là où il est fort, faible là où il est faible.</p>
      <button type="button" className="pcd-follow" onClick={() => setPaste(x => !x)}>Coller une colonne de pourcentages</button>
      {paste && <div className="pgb-synth"><textarea value={pasted} onChange={e => setPasted(e.target.value)} rows={4} placeholder={'69\n64\n52…'} aria-label="Pourcentages collés, un par ligne"/>
        <Button size="sm" onClick={fromPaste}>Remplir dans l’ordre de la liste</Button></div>}
      <ol className="pgb-e13-list">{view.pupils.map(p => <li key={p.student_id}>
        <span>{p.name}<small>{p.percent ? `aujourd’hui ${p.percent} %` : 'pas encore classé'}</small></span>
        <label><span className="sr-only">Pourcentage E13 de {p.name}</span>
          <input inputMode="numeric" maxLength={3} value={pct[p.student_id] ?? ''} aria-invalid={bad.some(b => b.student_id === p.student_id)}
            onChange={e => setPct(x => ({...x, [p.student_id]: e.target.value.replace(/\D/g, '').slice(0, 3)}))}/> %</label>
      </li>)}</ol>
      <div className="pgb-synth"><Button variant="primary" icon="checkCircle" disabled={busy || bad.length > 0} onClick={() => setAsk('apply')}>
        {bad.length ? `Encore ${bad.length} pourcentage${bad.length > 1 ? 's' : ''} à taper` : 'Refaire les bulletins avec ces pourcentages'}</Button></div>
      {ask === 'apply' && <div className="pgb-warn" role="alertdialog" aria-label="Refaire les bulletins"><b>Refaire toutes les cotes de l’année de {view.pupils.length} élèves ?</b>
        <small>Les cotes actuelles restent dans l’historique ; vous pourrez annuler l’E13.</small>
        <div className="pgb-synth"><Button variant="primary" disabled={busy} onClick={() => void apply()}>{busy ? 'Calcul…' : 'Oui, refaire les bulletins'}</Button>
          <Button disabled={busy} onClick={() => setAsk(null)}>Non</Button></div></div>}
    </> : <p>Le titulaire de la classe (ou la direction) fixe les points E13.</p>}
  </section>;
}

function ClassBulletins({token, item, canChangeModel, onBack}: {token: string; item: ClassItem; canChangeModel: boolean; onBack: () => void}) {
  const [changing, setChanging] = useState(false);
  const [column, setColumn] = useState('P1'); const [data, setData] = useState<ClassResults | null>(null);
  const [avail, setAvail] = useState<BulletinAvailability | null>(null); const [error, setError] = useState(''); const [busy, setBusy] = useState('');
  const [missing, setMissing] = useState<MissingMarks | null>(null); const [giving, setGiving] = useState<{course: string; period: string} | null>(null);
  const [procl, setProcl] = useState<ProclamationState | null>(null); const [delib, setDelib] = useState(false); const [reprise, setReprise] = useState(false);
  const load = useCallback(() => {
    getClassResults(token, item.class_id, column).then(setData).catch(e => setError(friendlyError(e)));
    getMissingMarks(token, item.class_id).then(setMissing).catch(() => setMissing(null));
    getProclamationState(token, item.class_id).then(setProcl).catch(() => setProcl(null));
  }, [token, item.class_id, column]);
  useEffect(load, [load]);
  const loadAvail = useCallback(() => { getBulletinAvailability(token, item.class_id).then(setAvail).catch(() => undefined); }, [token, item.class_id]);
  useEffect(loadAvail, [loadAvail]);
  useEffect(() => rememberOpenedClass(item.class_id), [item.class_id]);
  useLive(['pedagogy'], load);
  // 10/12/2026 (robot bulletins): choosing the column already shown emptied the results and nothing reloaded them — the page
  // stayed « loading » for ever. Only a real change of column empties and reloads.
  const pickColumn = (c: string) => { if (c === column) return; setData(null); setColumn(c); };
  async function proclaim() {
    setBusy('procl');
    try { await downloadProclamation(token, item.class_id, column, `proclamation-${fileOf(item.label)}-${column}.pdf`); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(''); }
  }
  async function print(studentId?: string, name?: string) {
    setBusy(studentId ?? 'all');
    try { await downloadBulletins(token, item.class_id, `bulletins-${fileOf(item.label)}${name ? '-' + fileOf(name) : ''}.pdf`, studentId); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(''); }
  }
  const head = <div className="pgb-head">
    <button type="button" className="pgr-back" onClick={onBack}><NavGlyph g="chevronLeft" size={18}/>Classes</button>
    <h3>{item.label}</h3></div>;
  if (reprise) return <RepriseScreen token={token} classId={item.class_id} label={item.label} onBack={() => { setReprise(false); load(); }}/>;
  if (delib) return <DeliberationScreen token={token} classId={item.class_id} label={item.label} onBack={() => { setDelib(false); load(); }}/>;
  if (giving) return <GradeEntry token={token} classId={item.class_id} course={giving.course} period={giving.period} backLabel={item.label}
    onBack={() => { setGiving(null); load(); }}/>;
  if (error) return <>{head}<div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/><div><b>Résultats indisponibles</b><small>{error}</small></div></div></>;
  if (!data) return <>{head}<Skeleton lines={8}/></>;
  const st = data.statistics; const ready = !!avail?.ready;
  const ranked = data.results.filter(r => r.status === 'CLASSE'); const nc = data.results.filter(r => r.status === 'NON_CLASSE');
  const gone = data.results.filter(r => r.status === 'ABANDON'); const lost = data.results.filter(r => r.status === 'DECEASED');
  return <div className="pgb">
    {head}
    <div className="pgb-print">
      <Button variant="primary" icon="print" disabled={!ready || !!busy} onClick={() => void print()}>
        {busy === 'all' ? 'Préparation…' : `Bulletins officiels de la classe (${ranked.length + nc.length + gone.length})`}</Button>
      <small>{ready ? (avail?.rebuilt ? 'Nouveau modèle de l’État appliqué : le tableau des cours est refait sur la page officielle, une page par élève.'
        : 'Modèle officiel MINEDUC de cette classe, une page par élève.') : (avail?.message ?? 'Vérification du modèle officiel…')}</small>
      {canChangeModel && avail?.ref_class_code && avail.official_model && <Button icon="refresh" disabled={!!busy} onClick={() => setChanging(true)}>
        Le bulletin de cette année est arrivé</Button>}
      {avail && !avail.rebuilt && (avail.courses_not_on_official_page.length > 0 || avail.maxima_changed.length > 0) && <div className="pgb-warn" role="note">
        <b>Le programme de l’école diffère du bulletin officiel</b>
        {avail.maxima_changed.length > 0 && <small>Maxima changés par l’école (la page officielle garde ceux du MINEDUC) : {avail.maxima_changed.join(' · ')}</small>}
        {avail.courses_not_on_official_page.length > 0 && <small>Cours de l’école absents de la page officielle (non imprimés) : {avail.courses_not_on_official_page.join(', ')}</small>}
        <small>Les totaux du bulletin suivent le programme de l’école : revoyez le programme dans « Programmes » pour qu’il redevienne l’officiel.</small>
      </div>}
    </div>
    {procl && <ClassAssistant token={token} state={procl} column={column} onDone={load} onColumn={pickColumn}/>}
    <E13Panel token={token} classId={item.class_id} label={item.label} onDone={load}/>
    <section className="pgb-delib" aria-label="Délibération"><div><b>Fin d’année : délibération</b>
      <small>Critères de l’école, relèvement, péréquation, repêchage — EduSync prépare, le conseil de classe décide.</small></div>
      <Button icon="users" onClick={() => setDelib(true)}>Ouvrir la délibération</Button></section>
    {missing && missing.pupils.length > 0 && procl?.can_proclaim && <section className="pgb-reprise" aria-label="Reprise en cours d’année">
      <b>Votre école a commencé EduSync en cours d’année ?</b>
      <small>Recopiez les cotes des périodes passées depuis les bulletins papier, élève par élève, comme on lit le bulletin.</small>
      <Button variant="primary" icon="doc" onClick={() => setReprise(true)}>Recopier les bulletins papier</Button></section>}
    {missing && <MissingPanel data={missing} onGive={(course, period) => setGiving({course, period})}/>}
    <label className="pgb-col">Résultats de
      <select value={column} onChange={e => pickColumn(e.target.value)}>
        {data.columns.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}</select></label>
    <div className="pgb-synth">
      <Button icon="print" disabled={!!busy || ranked.length + nc.length === 0} onClick={() => void proclaim()}>
        {busy === 'procl' ? 'Préparation…' : `Liste de proclamation — ${data.column.label.toLowerCase()}`}</Button>
      <small>Classement, statistiques filles / garçons et non classés, prêts à lire et à afficher.</small>
    </div>
    <div className="pg-summary pgb-stats" aria-label="Statistiques de la classe">
      <div><b>{st.participants.T}</b><small>participants ({st.participants.F} F · {st.participants.G} G)</small></div>
      <div className={st.reussite.T ? 'pg-ok' : ''}><b>{st.reussite.T}</b><small>réussites{st.reussite.percent ? ` · ${st.reussite.percent} %` : ''}</small></div>
      <div className={st.echec.T ? 'bad' : ''}><b>{st.echec.T}</b><small>échecs (sous 50 %)</small></div>
      <div className={st.non_classes.T ? 'warn' : ''}><b>{st.non_classes.T}</b><small>non classés</small></div>
    </div>
    {st.sexe_manquant.length > 0 && <p className="pgb-warn">Sexe non renseigné pour {st.sexe_manquant.length} élève{st.sexe_manquant.length > 1 ? 's' : ''} :
      complétez la fiche de l’élève pour des statistiques justes.</p>}
    <ol className="pgb-list">
      {ranked.map(r => <li key={r.student_id}>
        <span className="pgb-place">{r.place}</span>
        <div><b>{r.name}</b><small>{r.total} / {r.maximum} · <span className={r.success ? '' : 'pgr-fail'}>{r.percent} %</span>{r.application ? ` · application ${r.application}` : ''}</small></div>
        <Button size="sm" icon="print" disabled={!ready || !!busy} onClick={() => void print(r.student_id, r.name)}>{busy === r.student_id ? '…' : 'Bulletin'}</Button>
      </li>)}
    </ol>
    {nc.length > 0 && <section className="pg-section"><h3>Non classés ({nc.length})</h3>
      <p className="pc-intro">Une cote manque : l’enseignant doit d’abord donner la cote manquante (rattrapage), puis l’élève sera classé.</p>
      <ul className="pgb-list nc">{nc.map(r => <li key={r.student_id}>
        <span className="pgb-place">NC</span><div><b>{r.name}</b><small>{r.motive}</small></div>
        <Button size="sm" icon="print" disabled={!ready || !!busy} onClick={() => void print(r.student_id, r.name)}>{busy === r.student_id ? '…' : 'Bulletin'}</Button>
      </li>)}</ul></section>}
    {changing && avail?.ref_class_code && <ModelChangeDialog token={token} refClass={avail.ref_class_code} title={item.label}
      onClose={() => setChanging(false)} onApplied={() => { loadAvail(); load(); }}/>}
    {gone.length > 0 && <section className="pg-section"><h3>Abandons ({gone.length})</h3>
      <ul className="pgb-list">{gone.map(r => <li key={r.student_id}><span className="pgb-place">—</span><div><b>{r.name}</b><small>Compté dans les statistiques, hors classement</small></div></li>)}</ul></section>}
    {lost.length > 0 && <section className="pg-section"><h3>Décès ({lost.length})</h3>
      <ul className="pgb-list">{lost.map(r => <li key={r.student_id}><span className="pgb-place">—</span><div><b>{r.name}</b><small>Compté à part, hors classement</small></div></li>)}</ul></section>}
  </div>;
}
