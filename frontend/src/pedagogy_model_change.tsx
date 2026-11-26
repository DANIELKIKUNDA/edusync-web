import React, {useEffect, useRef, useState} from 'react';
import {toast} from 'sonner';
import {applyModelChange, cancelModelChange, moveModelLine, openModelChange, removeModelLine, saveModelLine, searchCourses, useModelReport,
  type ModelChange, type ModelLine} from './api';
import {Modal} from './platform/account';
import {confirmAction} from './platform/dialogs';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {Button, Skeleton} from './platform/ui';

/* V2 lot 4c — « Le bulletin de cette année est arrivé » (owner 2026-11-26). In the DRC the school buys the State's printed
   bulletins and sees the new national model first: the direction copies it here, line by line, from the bulletin in hand
   (or takes in one gesture the one another school already reported), sees what changes and which marks are converted
   (round(mark ÷ old max × new max), parent project), then applies. Nothing is lost: old marks stay in the history. */

const termLabels = (s: ModelChange['structure']) => s === 'TRIMESTRIEL' ? ['1er trim.', '2e trim.', '3e trim.'] : ['1er sem.', '2e sem.'];

export function ModelChangeDialog({token, refClass, title, onClose, onApplied}: {token: string; refClass: string; title: string; onClose: () => void; onApplied: () => void}) {
  const [view, setView] = useState<ModelChange | null>(null); const [error, setError] = useState(''); const [busy, setBusy] = useState('');
  useEffect(() => { openModelChange(token, refClass).then(setView).catch(e => setError(friendlyError(e))); }, [token, refClass]);
  async function act(key: string, run: () => Promise<ModelChange>, ok?: string) {
    setBusy(key);
    try { setView(await run()); if (ok) toast.success(ok); return true; } catch (e) { toast.error(friendlyError(e)); return false; } finally { setBusy(''); }
  }
  async function apply() {
    if (!view) return;
    const n = view.conversions.marks;
    if (!await confirmAction({title: 'Appliquer le nouveau bulletin ?', confirmLabel: 'Appliquer',
      message: `Le programme de ${view.label} devient celui du nouveau bulletin de l’État. ${n ? `${n} cote${n > 1 ? 's' : ''} ser${n > 1 ? 'ont' : 'a'} convertie${n > 1 ? 's' : ''} (anciennes valeurs gardées dans l’historique).` : 'Aucune cote à convertir.'}`})) return;
    if (await act('apply', () => applyModelChange(token, view.id), 'Nouveau bulletin appliqué')) onApplied();
  }
  async function cancel() {
    if (!view || !await confirmAction({title: 'Annuler ce changement ?', message: 'Rien ne sera modifié : le programme en service reste le même.', confirmLabel: 'Annuler le changement'})) return;
    setBusy('cancel');
    try { await cancelModelChange(token, view.id); toast.success('Changement annulé'); onClose(); } catch (e) { toast.error(friendlyError(e)); } finally { setBusy(''); }
  }
  const draft = view?.status === 'DRAFT';
  const labels = view ? termLabels(view.structure) : [];
  return <Modal wide title={`Le bulletin de cette année est arrivé · ${title}`}
    subtitle="Recopiez le bulletin de l’État que vous avez en main : EduSync convertit les cotes et refait le bulletin." onClose={onClose}>
    {!view && !error && <Skeleton lines={8}/>}
    {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
    {view && <div className="pmc">
      {draft && view.reports.filter(r => !r.same_as_mine).map(r => <div key={r.signature} className="pg-callout pmc-shared">
        <NavGlyph g="users" size={18}/><div><b>{r.schools} autre{r.schools > 1 ? 's' : ''} école{r.schools > 1 ? 's ont' : ' a'} déjà signalé le nouveau bulletin de cette classe</b>
          <small>{r.courses} cours, {r.differences} changement{r.differences > 1 ? 's' : ''} par rapport à votre programme. Vérifiez avec votre bulletin papier avant d’appliquer.</small></div>
        <Button variant="primary" disabled={!!busy} onClick={() => void act('report', () => useModelReport(token, view.id, r.signature), 'Bulletin repris : vérifiez puis appliquez')}>Utiliser ce bulletin</Button>
      </div>)}
      {!draft && <div className="pg-callout"><NavGlyph g="checkCircle" size={18}/><div><b>{view.status === 'APPLIED' ? 'Nouveau bulletin appliqué' : 'Changement annulé'}</b>
        {view.status === 'APPLIED' && <small>{view.summary.converted_marks ?? 0} cote(s) convertie(s). Les anciennes valeurs restent dans l’historique.</small>}</div></div>}

      <section className="pg-section"><h3>1. Les cours du nouveau bulletin, dans son ordre</h3>
        {draft && <p className="pp-help"><NavGlyph g="sparkles" size={15}/><span>Pour chaque cours, tapez <b>les points d’une période</b> comme sur le bulletin ;
          l’examen vaut le double. Décochez « enseigné ici » pour un cours de l’État que votre classe n’a pas : sa ligne restera vide.</span></p>}
        <ol className="pp-lines">{view.lines.map((l, i) => <ModelRow key={l.course_code} line={l} labels={labels} editable={draft} first={i === 0} last={i === view.lines.length - 1}
          busy={!!busy} onSave={b => act(l.course_code, () => saveModelLine(token, view.id, l.course_code, b), 'Cours enregistré')}
          onRemove={() => void act(l.course_code, () => removeModelLine(token, view.id, l.course_code), `${l.label} retiré du bulletin`)}
          onMove={d => void act(l.course_code, () => moveModelLine(token, view.id, l.course_code, d))}/>)}</ol>
        {draft && <AddStateCourse token={token} labels={labels} existing={new Set(view.lines.map(l => l.course_code))} busy={!!busy}
          onAdd={(code, b) => act(code, () => saveModelLine(token, view.id, code, b), 'Cours de l’État ajouté')}/>}
      </section>

      <section className="pg-section"><h3>2. Ce qui change</h3>
        {view.differences.length === 0 ? <p className="pc-intro">Rien pour l’instant : ce bulletin est identique au programme en service.</p>
          : <ul className="pmc-diffs">{view.differences.map((d, k) => <li key={k}><em>{d.kind}</em> <b>{d.label}</b></li>)}</ul>}
        {view.conversions.marks > 0 && <div className="pmc-conv"><b>{view.conversions.marks} cote{view.conversions.marks > 1 ? 's' : ''} à convertir</b>
          <small>Formule officielle : cote ÷ ancien maximum × nouveau maximum, arrondie.</small>
          <ul>{view.conversions.by_course.map(c => <li key={c.course_code}>{c.label} ({c.marks}) : {c.examples.map(e => `${e.period} ${e.old} → ${e.new}`).join(' · ')}{c.marks > c.examples.length ? ' …' : ''}</li>)}</ul></div>}
        {view.kept_marks > 0 && <p className="pc-intro">{view.kept_marks} cote(s) d’un cours retiré restent gardées, sans être comptées.</p>}
      </section>

      {draft && <footer className="pp-foot">
        <Button variant="quiet" disabled={!!busy} onClick={() => void cancel()}>Annuler ce changement</Button>
        <Button variant="primary" icon="checkCircle" disabled={!!busy || view.differences.length === 0} onClick={() => void apply()}>
          {busy === 'apply' ? 'Application…' : 'Appliquer le nouveau bulletin'}</Button>
      </footer>}
    </div>}
  </Modal>;
}

function ModelRow({line, labels, editable, first, last, busy, onSave, onRemove, onMove}: {line: ModelLine; labels: string[]; editable: boolean; first: boolean;
  last: boolean; busy: boolean; onSave: (b: {term_points: number[]; has_exam: boolean; taught: boolean}) => Promise<boolean>; onRemove: () => void;
  onMove: (d: 'up' | 'down') => void}) {
  const [pts, setPts] = useState(line.term_points.map(String)); const [exam, setExam] = useState(line.has_exam); const [taught, setTaught] = useState(line.taught);
  useEffect(() => { setPts(line.term_points.map(String)); setExam(line.has_exam); setTaught(line.taught); }, [line]);
  const dirty = pts.some((p, i) => Number(p) !== line.term_points[i]) || exam !== line.has_exam || taught !== line.taught;
  return <li className={dirty ? 'pp-dirty' : ''}>
    <div className="pp-course"><b>{line.label}</b>
      <span className="pp-badges">{line.source === 'AJOUT_ETAT' && <em className="pp-b-add">Ajout de l’État</em>}{!line.taught && <em className="pp-b-mod">Pas enseigné ici</em>}
        {!line.has_exam && <em>Sans examen</em>}</span></div>
    {editable ? <div className="pp-inputs">
      {labels.map((t, k) => <label key={t}><span>{t}</span><input type="number" inputMode="numeric" min={0} max={500} value={pts[k] ?? ''}
        onChange={e => setPts(x => x.map((y, j) => j === k ? e.target.value.replace(/\D/g, '').slice(0, 3) : y))} aria-label={`${line.label} — points d’une période, ${t}`}/>
        <small>{exam ? `examen ${2 * Number(pts[k] || 0)}` : 'pas d’examen'}</small></label>)}
      <label className="pp-check"><input type="checkbox" checked={exam} onChange={e => setExam(e.target.checked)}/>Avec examen</label>
      <label className="pp-check"><input type="checkbox" checked={taught} onChange={e => setTaught(e.target.checked)}/>Enseigné ici</label>
    </div> : <div className="pp-read">{labels.map((t, k) => <span key={t}>{t} <b>{line.term_points[k]}</b>{line.has_exam ? <> · ex. <b>{2 * line.term_points[k]}</b></> : null}</span>)}</div>}
    {editable && <div className="pp-tools">
      {dirty && <Button size="sm" variant="primary" disabled={busy} onClick={() => void onSave({term_points: pts.map(p => Number(p || 0)), has_exam: exam, taught})}>Enregistrer</Button>}
      <button type="button" className="pp-icon pp-up" aria-label={`Monter ${line.label}`} disabled={busy || first} onClick={() => onMove('up')}><NavGlyph g="chevronDown" size={18}/></button>
      <button type="button" className="pp-icon pp-down" aria-label={`Descendre ${line.label}`} disabled={busy || last} onClick={() => onMove('down')}><NavGlyph g="chevronDown" size={18}/></button>
      <button type="button" className="pp-icon pp-del" aria-label={`${line.label} : retiré par l’État`} title="Retiré par l’État" disabled={busy} onClick={onRemove}><NavGlyph g="trash" size={17}/></button>
    </div>}
  </li>;
}

function AddStateCourse({token, labels, existing, busy, onAdd}: {token: string; labels: string[]; existing: Set<string>; busy: boolean;
  onAdd: (code: string, b: {term_points: number[]; has_exam: boolean; taught: boolean}) => Promise<boolean>}) {
  const [q, setQ] = useState(''); const [results, setResults] = useState<{code: string; label: string}[]>([]);
  const [picked, setPicked] = useState<{code: string; label: string} | null>(null);
  const [pts, setPts] = useState<string[]>(labels.map(() => '10')); const [exam, setExam] = useState(true); const [taught, setTaught] = useState(true);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (q.trim().length < 2) { setResults([]); return; }
    timer.current = window.setTimeout(() => { searchCourses(token, q).then(r => setResults(r.filter(c => !existing.has(c.code)))).catch(() => setResults([])); }, 250);
  }, [q, token, existing]);
  if (!picked) return <div className="pp-add">
    <label className="pg-search"><NavGlyph g="plus" size={16}/><span className="sr-only">Ajouter un cours de l’État</span>
      <input value={q} onChange={e => setQ(e.target.value)} placeholder="Un cours ajouté par l’État : tapez son nom"/></label>
    {results.length > 0 && <ul className="pp-results">{results.slice(0, 8).map(c => <li key={c.code}><button type="button" onClick={() => { setPicked(c); setQ(''); }}>{c.label}</button></li>)}</ul>}
  </div>;
  return <div className="pp-add pp-add-form"><b>{picked.label}</b>
    <div className="pp-inputs">
      {labels.map((t, k) => <label key={t}><span>{t}</span><input type="number" inputMode="numeric" min={0} max={500} value={pts[k]}
        onChange={e => setPts(x => x.map((y, j) => j === k ? e.target.value.replace(/\D/g, '').slice(0, 3) : y))}/><small>{exam ? `examen ${2 * Number(pts[k] || 0)}` : 'pas d’examen'}</small></label>)}
      <label className="pp-check"><input type="checkbox" checked={exam} onChange={e => setExam(e.target.checked)}/>Avec examen</label>
      <label className="pp-check"><input type="checkbox" checked={taught} onChange={e => setTaught(e.target.checked)}/>Enseigné ici</label>
    </div>
    <div className="pp-tools"><Button variant="primary" disabled={busy} onClick={() => void onAdd(picked.code, {term_points: pts.map(p => Number(p || 0)), has_exam: exam, taught})
      .then(ok => { if (ok) setPicked(null); })}>Ajouter ce cours</Button><Button variant="quiet" onClick={() => setPicked(null)}>Annuler</Button></div>
  </div>;
}
