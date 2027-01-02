import React, {useEffect, useMemo, useRef, useState} from 'react';
import {toast} from 'sonner';
import {getReprise, putRepriseCell, type RepriseCell, type RepriseView} from './api';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {Button, Skeleton} from './platform/ui';
import {useEntryKey} from './platform/entry_key';
import './pedagogy_reprise.css';

/* « Reprise en cours d'année » (owner, 2026-12-11; mock-up of 4 screens validated). A school that starts EduSync after
   some periods recopies its PAPER bulletins, pupil by pupil, the way a bulletin is read: courses in rows, past periods in
   columns. Patterns (users with no computer experience, 99 % on a phone): one task per screen, everything pre-chosen,
   a numeric keyboard, Enter → next cell, autosave of each cell (kept on the phone without network), a progress bar,
   a clear summary with the next logical step. The titular and the direction recopy; only past periods, only empty
   cells: a mark already in EduSync is shown, never replaced. */

type CellState = 'idle' | 'saving' | 'saved' | 'queued' | 'error';
type Step = {kind: 'periods'} | {kind: 'pupil'; index: number} | {kind: 'done'};

const given = (c: RepriseCell) => !!c && c.status !== null;
const shown = (c: RepriseCell) => (c?.status === 'NOTE' ? String(c.value ?? '') : c?.status === 'ABSENT' ? 'a' : '');

export function RepriseScreen({token, classId, label, onBack}: {token: string; classId: string; label: string; onBack: () => void}) {
  const [view, setView] = useState<RepriseView | null>(null); const [error, setError] = useState('');
  const [step, setStep] = useState<Step>({kind: 'periods'});
  const [chosen, setChosen] = useState<string[]>([]);
  // the cells already given when the screen opened: shown, never offered; a cell typed now stays correctable (a typo)
  const [locked, setLocked] = useState<Set<string>>(new Set());
  const entry = useEntryKey(token, !!view);
  useEffect(() => {
    getReprise(token, classId).then(v => {
      setView(v);
      setLocked(new Set(v.pupils.flatMap(u => Object.entries(u.cells).flatMap(([c, ps]) => Object.entries(ps).filter(([, x]) => given(x)).map(([p]) => `${u.student_id}|${c}|${p}`)))));
      // pre-chosen: every past period that still has an empty cell
      setChosen(v.periods.filter(p => v.pupils.some(u => Object.values(u.cells).some(c => c[p.code] !== undefined && !given(c[p.code])))).map(p => p.code));
    }).catch(e => setError(friendlyError(e)));
  }, [entry, classId]);

  const head = <div className="pgb-head"><button type="button" className="pgr-back" onClick={onBack}><NavGlyph g="chevronLeft" size={18}/>{label}</button>
    <h3>Recopier les bulletins papier</h3></div>;
  if (error) return <>{head}<div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/><div><b>Reprise indisponible</b><small>{error}</small></div></div></>;
  if (!view) return <>{head}<Skeleton lines={6}/></>;
  if (!view.periods.length) return <>{head}<p className="pc-intro">Aucune période n’est encore finie : les cotes se saisissent normalement dans « Mes classes ».</p></>;

  if (step.kind === 'periods') return <div className="prs">{head}
    <p className="pc-intro">Votre école a commencé EduSync en cours d’année : recopiez les cotes des périodes passées, <b>élève par élève, comme on lit le bulletin</b>.</p>
    <section className="prs-card" aria-label="Périodes à recopier"><b>Quelles périodes recopier ?</b><small>Déjà cochées pour vous.</small>
      {view.periods.map(p => <label key={p.code} className="prs-check">
        <input type="checkbox" checked={chosen.includes(p.code)} onChange={e => setChosen(x => e.target.checked ? [...x, p.code] : x.filter(c => c !== p.code))}/>
        <span>{p.label}</span></label>)}
    </section>
    <p className="prs-note">Les cotes déjà données dans EduSync ne seront jamais remplacées.</p>
    <Button variant="primary" disabled={!chosen.length || !view.pupils.length} onClick={() => setStep({kind: 'pupil', index: 0})}>
      {view.pupils.length ? `Commencer — 1er élève sur ${view.pupils.length}` : 'Aucun élève dans la classe'}</Button>
  </div>;

  if (step.kind === 'done') {
    const empty = view.pupils.reduce((n, p) => n + Object.values(p.cells).reduce((m, c) => m + chosen.filter(k => c[k] !== undefined && !given(c[k])).length, 0), 0);
    return <div className="prs">{head}
      <div className="prs-done"><b>{view.pupils.length} / {view.pupils.length}</b><span>élèves parcourus</span></div>
      {empty > 0 ? <p className="prs-note">{empty} case{empty > 1 ? 's' : ''} laissée{empty > 1 ? 's' : ''} vide{empty > 1 ? 's' : ''} : les élèves concernés restent « non classés » jusqu’à la cote.</p>
        : <p className="prs-note ok">Toutes les cases des périodes choisies sont remplies.</p>}
      <Button variant="primary" onClick={onBack}>Voir les résultats et proclamer</Button>
    </div>;
  }
  return <PupilPage token={token} classId={classId} view={view} chosen={chosen} index={step.index} head={head} locked={locked}
    onCell={(sid, course, period, cell) => setView(v => v && {...v, pupils: v.pupils.map(p => p.student_id !== sid ? p
      : {...p, cells: {...p.cells, [course]: {...p.cells[course], [period]: cell}}})})}
    onGo={i => setStep(i >= view.pupils.length ? {kind: 'done'} : {kind: 'pupil', index: Math.max(0, i)})}/>;
}

function PupilPage({token, classId, view, chosen, index, head, locked, onCell, onGo}: {token: string; classId: string; view: RepriseView; chosen: string[];
  index: number; head: React.ReactNode; locked: Set<string>; onCell: (sid: string, course: string, period: string, cell: RepriseCell) => void; onGo: (i: number) => void}) {
  const pupil = view.pupils[index];
  const periods = view.periods.filter(p => chosen.includes(p.code));
  const [text, setText] = useState<Record<string, string>>({}); const [state, setState] = useState<Record<string, CellState>>({});
  const inputs = useRef<(HTMLInputElement | null)[]>([]);
  useEffect(() => { setText({}); setState({}); inputs.current = []; window.scrollTo({top: 0}); }, [pupil.student_id]);
  // the cells to type, in the reading order of the paper bulletin: along the row, then the next course
  const isLocked = (c: string, p: string) => locked.has(`${pupil.student_id}|${c}|${p}`);
  const order = useMemo(() => view.courses.flatMap(c => periods.filter(p => pupil.cells[c.code]?.[p.code] !== undefined && !isLocked(c.code, p.code))
    .map(p => `${c.code}|${p.code}`)), [view.courses, periods, pupil, locked]);
  const next = (key: string) => { const i = order.indexOf(key); inputs.current[i + 1]?.focus(); inputs.current[i + 1]?.select(); };
  async function save(course: string, period: string, raw: string) {
    const key = `${course}|${period}`; const value = raw.trim().toLowerCase();
    if (!value) return;
    const max = view.courses.find(c => c.code === course)?.max[period] ?? 0;
    if (value !== 'a' && (!/^\d{1,3}$/.test(value) || Number(value) > max)) { setState(s => ({...s, [key]: 'error'})); toast.error(`Une cote de 0 à ${max}, ou « a » pour absent.`); return; }
    setState(s => ({...s, [key]: 'saving'}));
    try {
      const r = await putRepriseCell(token, {class_id: classId, student_id: pupil.student_id, course_code: course, period, input: value});
      setState(s => ({...s, [key]: r.offline_queued ? 'queued' : 'saved'}));
      onCell(pupil.student_id, course, period, {status: value === 'a' ? 'ABSENT' : 'NOTE', value: value === 'a' ? null : Number(value), version: r.version ?? null});
    } catch (e) { setState(s => ({...s, [key]: 'error'})); toast.error(friendlyError(e)); }
  }
  const queued = Object.values(state).some(s => s === 'queued');
  let k = -1;
  return <div className="prs">{head}
    <header className="prs-pupil" aria-label="Élève">
      <div><b>{pupil.name}</b><small>{index + 1} / {view.pupils.length}</small></div>
      <i className="prs-bar" role="progressbar" aria-valuemin={0} aria-valuemax={view.pupils.length} aria-valuenow={index + 1}><span style={{width: `${(index + 1) / view.pupils.length * 100}%`}}/></i>
    </header>
    <p className="prs-tip">Lisez la ligne du bulletin papier, tapez la cote puis <b>Entrée</b> : on passe à la case suivante. <b>a</b> = absent.</p>
    <div className="prs-table" role="table" aria-label={`Bulletin de ${pupil.name}`} style={{['--prs-cols' as string]: periods.length} as React.CSSProperties}>
      <div className="prs-row prs-th" role="row"><span role="columnheader">Cours</span>{periods.map(p => <span key={p.code} role="columnheader">{p.label}</span>)}</div>
      {view.courses.filter(c => periods.some(p => pupil.cells[c.code]?.[p.code] !== undefined)).map(c => <div key={c.code} className="prs-row" role="row">
        <span role="rowheader" className="prs-course">{c.label}</span>
        {periods.map(p => {
          const cell = pupil.cells[c.code]?.[p.code]; const key = `${c.code}|${p.code}`; const max = c.max[p.code];
          if (cell === undefined || !max) return <span key={p.code} role="cell" className="prs-none">—</span>;
          if (isLocked(c.code, p.code)) return <span key={p.code} role="cell" className={`prs-given ${cell!.status === 'NOTE' && cell!.value !== null && cell!.value * 2 < max ? 'red' : ''}`}
            title="Déjà dans EduSync : gardée">{shown(cell)}<small>/{max}</small></span>;
          const i = ++k; const t = text[key] ?? shown(cell); const n = /^\d+$/.test(t) ? Number(t) : null;
          return <span key={p.code} role="cell" className={`prs-cell prs-${state[key] ?? 'idle'}`}>
            <input ref={el => { inputs.current[i] = el; }} inputMode="numeric" enterKeyHint="next" maxLength={3} autoComplete="off" value={t}
              className={n !== null && n * 2 < max ? 'red' : ''} aria-label={`${c.label} — ${p.label}, sur ${max}`}
              onChange={e => setText(x => ({...x, [key]: e.target.value.replace(/[^0-9aA]/g, '').slice(0, 3)}))}
              onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); next(key); } }}
              onBlur={e => void save(c.code, p.code, e.target.value)}/><small>/{max}</small></span>;
        })}
      </div>)}
    </div>
    <p className={`prs-save ${queued ? 'queued' : ''}`} role="status"><NavGlyph g={queued ? 'cloudUp' : 'checkCircle'} size={15}/>
      {queued ? 'Gardé sur le téléphone · envoyé dès le retour du réseau' : 'Chaque cote est enregistrée dès que vous passez à la suivante'}</p>
    <div className="prs-nav">
      <Button disabled={index === 0} onClick={() => onGo(index - 1)}>Précédent</Button>
      <Button variant="primary" onClick={() => onGo(index + 1)}>{index + 1 < view.pupils.length ? 'Élève suivant' : 'Terminer'}</Button>
    </div>
  </div>;
}
