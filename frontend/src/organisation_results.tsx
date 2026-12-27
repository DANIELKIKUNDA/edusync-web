import React, {useState} from 'react';
import {Card, OpenSchool, PrintPaper, some, Tiles, useFigures, Waiting} from './organisation_figures';
import {NavGlyph} from './platform/nav_icons';
import {organisationResults, resultsPaper, schoolResults, type OrganisationLaureate, type OrganisationResults, type ResultLine, type ResultsChoice, type ResultsSynthesis, type SchoolResults} from './platform/organisations_api';

/* The results of the schools, one section at a time as in a palmarès (owner, 2026-12-27). Only what was proclaimed is counted,
   and schools are compared on the same period only. The server sends no name when the organisation may not see the pupils. */
const percent = (v: number) => `${new Intl.NumberFormat('fr-FR').format(v)} %`;
const place = (p: OrganisationLaureate) => p.place > 1 ? `${p.place}e` : p.sex === 'F' ? '1re' : '1er';
const passed = (x: ResultLine) => `${x.passed} ${x.passed > 1 ? 'ont' : 'a'} réussi sur ${some(x.taking_part, 'élève')}`;
const waiting = (x: ResultLine) => x.waiting_classes > 0 ? `${some(x.waiting_classes, 'classe')} pas encore proclamée${x.waiting_classes > 1 ? 's' : ''}` : '';

function Line({x, onSchool}: {x: ResultLine; onSchool?: OpenSchool}) {
  const [open, setOpen] = useState(false); const more = x.detail.length > 0 && !!onSchool;
  const body = <span><span className="of-top"><b>{x.label}</b>{x.rate !== null && <strong>{percent(x.rate)}</strong>}</span>
    {x.rate !== null && <><span className="of-one" aria-hidden="true"><i style={{width: `${x.rate}%`}}/></span><small>{passed(x)}</small></>}{waiting(x) && <small>{waiting(x)}</small>}</span>;
  return <li className="of-line">
    {more ? <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{body}<NavGlyph g={open ? 'minus' : 'plus'} size={16}/></button>
      : onSchool ? <button type="button" onClick={() => onSchool(x.code)}>{body}<NavGlyph g="eye" size={16}/></button> : <div>{body}</div>}
    {more && open && <ul className="of-lines of-inner">{x.detail.map(d => <Line key={d.code} x={d} onSchool={onSchool}/>)}</ul>}
  </li>;
}

function Best({pupils, single}: {pupils: OrganisationLaureate[]; single?: boolean}) {
  return <ol className="of-best">{pupils.map(p => <li key={p.student_id} className={p.place <= 3 ? 'is-top' : ''}><i>{place(p)}</i>
    <span><b>{p.name}</b><small>{[single ? '' : p.school, p.class, p.mention].filter(Boolean).join(' · ')}</small></span><strong>{p.percent} %</strong></li>)}</ol>;
}

function Choose({d, choice, onChoice}: {d: ResultsSynthesis; choice: ResultsChoice; onChoice: (c: ResultsChoice) => void}) {
  const columns = d.sections.find(s => s.code === d.section)?.columns ?? [];
  return <>
    {d.sections.length > 1 && <div className="of-tabs" role="group" aria-label="Choisir la section">{d.sections.map(s => <button key={s.code} type="button" aria-pressed={d.section === s.code} onClick={() => onChoice({...choice, section: s.code, column: ''})}>{s.label}</button>)}</div>}
    {columns.length > 1 && <label className="of-pick">Résultats de <select value={d.column ?? ''} onChange={e => onChoice({section: d.section ?? '', column: e.target.value})}>{columns.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}</select></label>}
    {columns.length === 1 && <p className="sc-hint">Résultats : {columns[0].label}</p>}
  </>;
}

function Honours({d, single}: {d: ResultsSynthesis; single?: boolean}) {
  if (!d.names) return <p className="sc-hint">Les meilleurs élèves ne sont pas montrés : votre organisation ne voit pas les noms des élèves.</p>;
  return <>{(d.best?.length ?? 0) > 0 && <Card title="Les meilleurs élèves"><Best pupils={d.best!} single={single}/></Card>}
    {d.best_by_option?.map(g => <Card key={g.label} title={`Les meilleurs : ${g.label}`}><Best pupils={g.best.slice(0, 3)} single={single}/></Card>)}</>;
}

function Total({d}: {d: ResultsSynthesis}) {
  const t = d.total;
  return <Tiles items={[{icon: 'star', value: t.rate === null ? '—' : percent(t.rate), label: 'Réussite', note: 'repêchage compris'}, {icon: 'students', value: String(t.taking_part), label: 'Élèves', note: 'ont participé'},
    {icon: 'check', value: String(t.passed), label: t.passed > 1 ? 'Ont réussi' : 'A réussi'}, {icon: 'layers', value: String(t.classes), label: t.classes > 1 ? 'Classes proclamées' : 'Classe proclamée', note: waiting(t) || undefined}]}/>;
}
const NOTHING = 'Aucun résultat proclamé pour le moment. Ils apparaissent ici dès qu’une école proclame.';

export function OrganisationResultsPage({token, onSchool}: {token: string; onSchool: OpenSchool}) {
  const [choice, setChoice] = useState<ResultsChoice>({section: '', column: ''});
  const {data: d, error, again} = useFigures<OrganisationResults>(s => organisationResults(token, choice, s), `results-${choice.section}-${choice.column}`);
  if (!d) return <Waiting error={error} again={again}/>;
  const some_ = d.total.taking_part > 0;
  return <div className="of-page">
    {some_ && <div className="of-bar"><span>Chaque section à part, d’après les résultats proclamés.</span><PrintPaper load={() => resultsPaper(token, {section: d.section ?? '', column: d.column ?? ''})} title="Résultats des écoles"/></div>}
    <Choose d={d} choice={choice} onChoice={setChoice}/>
    {!some_ ? <p className="sc-muted">{NOTHING}</p> : <>
      <Total d={d}/>
      <Card title="Par école" hint="Les écoles sont comparées sur la même période. Touchez une école pour voir ses classes."><ul className="of-lines">{d.by_school.map(x => <Line key={x.code} x={x} onSchool={onSchool}/>)}</ul></Card>
      {d.by_level.length > 0 && <Card title="Par niveau" hint="Touchez un niveau pour voir chaque école."><ul className="of-lines">{d.by_level.map(x => <Line key={x.label} x={x} onSchool={onSchool}/>)}</ul></Card>}
      {d.by_option.length > 0 && <Card title="Par option"><ul className="of-lines">{d.by_option.map(x => <Line key={x.label} x={x} onSchool={onSchool}/>)}</ul></Card>}
      <Honours d={d}/></>}
    {d.missing.length > 0 && <Card title="Pas dans ces résultats"><ul className="of-watch">{d.missing.map(m => <li key={m.id} className="is-soft"><div><NavGlyph g="info" size={18}/><span><b>{m.name}</b><small>{m.why}.</small></span></div></li>)}</ul></Card>}
  </div>;
}

/** On the home: the latest results of the first section, and the way in. */
export function ResultsGlance({token, onOpen}: {token: string; onOpen: () => void}) {
  const {data: d, error, again} = useFigures<OrganisationResults>(s => organisationResults(token, {section: '', column: ''}, s), 'results-glance');
  if (!d) return <Waiting error={error} again={again}/>;
  const section = d.sections.find(s => s.code === d.section); const column = section?.columns.find(c => c.code === d.column);
  return <Card title="Résultats"><button type="button" className="of-glance" onClick={onOpen}><NavGlyph g="star" size={20}/><span>
    <small>{section && column ? `${section.label} · ${column.label}` : 'Rien n’est encore proclamé'}</small><b>{d.total.rate === null ? 'Voir les résultats' : `${percent(d.total.rate)} de réussite`}</b></span><NavGlyph g="eye" size={16}/></button></Card>;
}

export function SchoolResultsPart({token, id}: {token: string; id: string}) {
  const [choice, setChoice] = useState<ResultsChoice>({section: '', column: ''});
  const {data: d, error, again} = useFigures<SchoolResults>(s => schoolResults(token, id, choice, s), `results-${id}-${choice.section}-${choice.column}`);
  if (!d) return <Waiting error={error} again={again}/>;
  return <>
    <Choose d={d} choice={choice} onChoice={setChoice}/>
    {!d.total.taking_part ? <p className="of-calm is-soft"><NavGlyph g="info" size={16}/>{d.missing ?? 'Résultats pas encore proclamés'}.</p> : <>
      <div className="of-bar"><span>D’après les résultats proclamés.</span><PrintPaper load={() => resultsPaper(token, {section: d.section ?? '', column: d.column ?? ''}, id)} title={`Résultats — ${d.school.name}`}/></div>
      <Total d={d}/>
      <Card title="Par classe"><ul className="of-lines">{d.classes.map(x => <Line key={x.code} x={x}/>)}</ul></Card>
      {d.by_option.length > 0 && <Card title="Par option"><ul className="of-lines">{d.by_option.map(x => <Line key={x.label} x={x}/>)}</ul></Card>}
      <Honours d={d} single/></>}
  </>;
}
