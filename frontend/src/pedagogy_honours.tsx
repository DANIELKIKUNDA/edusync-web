import React, {useEffect, useId, useState} from 'react';
import {toast} from 'sonner';
import {downloadHonours, getHonours, getHonoursSections, type Honours, type HonoursSection, type Laureate} from './api';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {Button, Skeleton} from './platform/ui';
import './pedagogy_honours.css';

/* « Palmarès » (owner, 2026-12-27: « les palmarès sont toujours faits pour chaque section … les 3 sections sont comme des écoles
   indépendantes »). One section and one period at a time; the server only counts the results already proclaimed. */
const YEAR = 'TG';
const some = (n: number, one: string) => `${n} ${one}${n > 1 ? 's' : ''}`;
const place = (p: Laureate) => p.place > 1 ? `${p.place}e` : p.sex === 'F' ? '1re' : '1er';
const fileOf = (s: string) => s.normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/[^\w]+/g, '-').toLowerCase();

function Best({pupils, withClass = true}: {pupils: Laureate[]; withClass?: boolean}) {
  return <ol className="pgh-best">{pupils.map(p => <li key={p.student_id} className={p.place <= 3 ? 'pgh-top' : ''}>
    <span className="pgh-place">{place(p)}</span><div><b>{p.name}</b><small>{withClass ? `${p.class} · ` : ''}{p.mention}</small></div><strong>{p.percent} %</strong></li>)}</ol>;
}

/** A list that opens: ten names per option and three per class would fill the phone. */
function Fold({title, hint, children}: {title: string; hint: string; children?: React.ReactNode}) {
  const [open, setOpen] = useState(false); const id = useId();
  if (!children) return <li className="pgh-fold"><div className="pgh-off"><b>{title}</b><small>{hint}</small></div></li>;
  return <li className="pgh-fold"><button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}><span><b>{title}</b><small>{hint}</small></span><NavGlyph g={open ? 'minus' : 'plus'} size={16}/></button>
    {open && <div id={id}>{children}</div>}</li>;
}

function Figures({data}: {data: Honours}) {
  const c = data.counts, second = c.passed_after.total + c.waiting.total;
  return <div className="pg-summary pgb-stats" aria-label="Synthèse de la section">
    <div><b>{c.enrolled.total}</b><small>{c.enrolled.total > 1 ? 'inscrits' : 'inscrit'} ({c.enrolled.girls} F · {c.enrolled.boys} G)</small></div>
    {data.section.marked ? <>
      <div className={c.passed.total ? 'pg-ok' : ''}><b>{c.passed.total}</b><small>{c.passed.total > 1 ? 'ont' : 'a'} réussi{c.passed.percent ? ` · ${c.passed.percent} %` : ''}</small></div>
      {second > 0 && <div><b>{second}</b><small>au repêchage · {c.passed_after.total} réussi{c.passed_after.total > 1 ? 's' : ''}</small></div>}
      <div className={c.failed.total ? 'bad' : ''}><b>{c.failed.total}</b><small>{c.failed.total > 1 ? 'n’ont' : 'n’a'} pas réussi</small></div>
      <div className={c.unranked.total ? 'warn' : ''}><b>{c.unranked.total}</b><small>non classé{c.unranked.total > 1 ? 's' : ''}</small></div></>
      : <div className="pg-ok"><b>{c.taking_part.total}</b><small>{c.taking_part.total > 1 ? 'ont' : 'a'} terminé l’année</small></div>}
    {c.deceased?.total > 0 && <div><b>{c.deceased.total}</b><small>décès</small></div>}
    <div><b>{c.left.total}</b><small>abandon{c.left.total > 1 ? 's' : ''}</small></div>
  </div>;
}

function Section({token, section, column}: {token: string; section: HonoursSection; column: string}) {
  const [data, setData] = useState<Honours | null>(null); const [error, setError] = useState(''); const [busy, setBusy] = useState<'' | 'palmares' | 'best'>('');
  useEffect(() => {
    const ctl = new AbortController(); setData(null); setError('');
    getHonours(token, section.code, column, ctl.signal).then(setData).catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); });
    return () => ctl.abort();
  }, [token, section.code, column]);
  if (error) return <div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/><div><b>Palmarès indisponible</b><small>{error}</small></div></div>;
  if (!data) return <Skeleton lines={6}/>;
  const print = async (paper: 'palmares' | 'best') => {
    setBusy(paper);
    try { await downloadHonours(token, paper, section.code, column, `${paper === 'best' ? 'tableau-honneur' : 'palmares'}-${fileOf(section.label)}-${column}.pdf`); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(''); }
  };
  const ready = data.classes.filter(c => c.ready), missing = data.classes.filter(c => !c.ready);
  return <>
    {ready.length > 0 ? <div className="pgh-print">
      <Button variant="primary" icon="print" disabled={!!busy} onClick={() => void print('palmares')}>{busy === 'palmares' ? 'Préparation…' : 'Imprimer le palmarès'}</Button>
      <small>La synthèse de la section, puis chaque classe avec tous ses élèves.</small>
      {data.best.length > 0 && <><Button icon="print" disabled={!!busy} onClick={() => void print('best')}>{busy === 'best' ? 'Préparation…' : 'Imprimer le tableau d’honneur'}</Button>
        <small>Les meilleurs élèves seulement, à afficher à l’école.</small></>}
    </div> : <p className="pgb-warn" role="status"><b>Rien à imprimer pour le moment.</b><small>{section.marked ? 'Le palmarès se fait avec les résultats proclamés : ouvrez « Bulletins », puis « Proclamer » dans chaque classe.' : 'Le palmarès de la maternelle se prépare pendant le dernier mois de l’année.'}</small></p>}
    {missing.length > 0 && ready.length > 0 && <p className="pgb-warn" role="status"><b>{missing.length > 1 ? `${missing.length} classes ne sont pas encore dans le palmarès` : 'Une classe n’est pas encore dans le palmarès'}</b>
      <small>{missing.map(c => `${c.label} : ${(c.why ?? '').toLowerCase()}`).join(' · ')}</small></p>}
    {ready.length > 0 && <Figures data={data}/>}
    {data.best.length > 0 && <section className="pg-section" aria-label="Les meilleurs élèves"><h3>Les meilleurs élèves de la section</h3><Best pupils={data.best}/></section>}
    {data.groups.length > 0 && <section className="pg-section" aria-label="Les meilleurs par option"><h3>Par option</h3>
      <ul className="pgh-folds">{data.groups.map(g => <Fold key={g.label} title={g.label} hint={`${place(g.best[0])} : ${g.best[0].name} · ${g.best[0].percent} %`}><Best pupils={g.best}/></Fold>)}</ul></section>}
    <section className="pg-section" aria-label="Classe par classe"><h3>Par classe</h3>
      <ul className="pgh-folds">{data.classes.map(c => <Fold key={c.id} title={c.label} hint={!c.ready ? c.why ?? '' : section.marked ? `${some(c.counts.enrolled.total, 'élève')} · ${c.counts.passed.total + c.counts.passed_after.total} ${c.counts.passed.total + c.counts.passed_after.total > 1 ? 'ont' : 'a'} réussi`
        : `${some(c.counts.enrolled.total, 'élève')}`}>{c.best.length > 0 ? <Best pupils={c.best} withClass={false}/> : null}</Fold>)}</ul></section>
  </>;
}

export function HonoursTab({token}: {token: string}) {
  const [sections, setSections] = useState<HonoursSection[] | null>(null); const [error, setError] = useState('');
  const [code, setCode] = useState(''); const [column, setColumn] = useState(YEAR);
  useEffect(() => { getHonoursSections(token).then(r => { setSections(r.items); setCode(r.items.find(s => s.marked)?.code ?? r.items[0]?.code ?? ''); }).catch(e => setError(friendlyError(e))); }, [token]);
  if (error) return <div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/><div><b>Palmarès indisponible</b><small>{error}</small></div></div>;
  if (!sections) return <Skeleton lines={6}/>;
  const section = sections.find(s => s.code === code);
  if (!section) return <p className="pc-intro">Aucune section avec des classes cette année.</p>;
  const shown = section.columns.some(c => c.code === column) ? column : YEAR;
  return <div className="pgh">
    <p className="pc-intro">Chaque section a son palmarès, comme une école à part.</p>
    {sections.length > 1 && <div className="pgh-sections" role="group" aria-label="Section">{sections.map(s => <button key={s.code} type="button" aria-pressed={s.code === code} onClick={() => setCode(s.code)}>{s.label}</button>)}</div>}
    {section.columns.length > 1 && <label className="pgb-col">Résultats de
      <select value={shown} onChange={e => setColumn(e.target.value)}>{section.columns.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}</select></label>}
    <Section key={section.code} token={token} section={section} column={shown}/>
  </div>;
}
