import React, {useState} from 'react';
import {Card, OpenSchool, PrintPaper, some, Tiles, useFigures, Waiting} from './organisation_figures';
import {NavGlyph} from './platform/nav_icons';
import {evolutionPaper, evolutionResults, organisationEvolution, schoolEvolution, type EvolutionLine, type EvolutionResults, type EvolutionSynthesis, type OrganisationEvolution, type RateLine, type ResultsChoice, type SchoolEvolution} from './platform/organisations_api';

/* This year beside last year. Only the schools that have both are added up, the others are named; the dropouts of last year stop at
   the same day of the school year. Never a colour alone: the sign and the words always say it. */
const n = (v: number) => new Intl.NumberFormat('fr-FR').format(Math.abs(v));
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${n(v)}`;
const percent = (v: number | null | undefined) => v === null || v === undefined ? '—' : `${n(v)} %`;
const moved = (x: EvolutionLine) => x.difference === 0 ? 'Autant d’élèves que l’an passé' : `${some(Math.abs(x.difference), 'élève')} de ${x.difference > 0 ? 'plus' : 'moins'}${x.growth === null ? '' : ` (${signed(x.growth)} %)`}`;
const back = (x: EvolutionLine) => x.not_back ? `${n(x.not_back)} pas ${x.not_back > 1 ? 'revenus' : 'revenu'} sur ${n(x.expected ?? 0)} attendus` : '';

function Beside({x}: {x: EvolutionLine}) {
  const top = Math.max(1, x.pupils, x.pupils_last);
  return <span className="oe-beside"><span><small>L’an passé</small><i className="is-last" aria-hidden="true"><u style={{width: `${x.pupils_last * 100 / top}%`}}/></i><b>{n(x.pupils_last)}</b></span>
    <span><small>Cette année</small><i aria-hidden="true"><u style={{width: `${x.pupils * 100 / top}%`}}/></i><b>{n(x.pupils)}</b></span></span>;
}

function Line({x, onSchool}: {x: EvolutionLine; onSchool?: OpenSchool}) {
  const [open, setOpen] = useState(false); const more = x.detail.length > 0 && !!onSchool;
  const body = <span><span className="of-top"><b>{x.label}</b><strong>{signed(x.difference)}</strong></span><Beside x={x}/>
    <small className={x.shrinking ? 'of-bad' : ''}>{x.shrinking && <NavGlyph g="alert" size={13}/>}{moved(x)}</small>{back(x) && <small>{back(x)}</small>}
    {x.dropouts !== undefined && (x.dropouts > 0 || !!x.dropouts_same_day) && <small>{some(x.dropouts, 'abandon')}, {n(x.dropouts_same_day ?? 0)} l’an passé à la même date</small>}</span>;
  return <li className="of-line">
    {more ? <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{body}<NavGlyph g={open ? 'minus' : 'plus'} size={16}/></button>
      : onSchool ? <button type="button" onClick={() => onSchool(x.code)}>{body}<NavGlyph g="eye" size={16}/></button> : <div>{body}</div>}
    {more && open && <ul className="of-lines of-inner">{x.detail.map(d => <Line key={d.code} x={d} onSchool={onSchool}/>)}</ul>}
  </li>;
}

const between = (d: EvolutionSynthesis) => d.years.length === 1 ? `${d.years[0].last} et ${d.years[0].now}` : d.years.length ? 'Toutes les écoles ne comparent pas les mêmes années.' : '';

function Total({d}: {d: EvolutionSynthesis}) {
  const t = d.total;
  return <><Tiles items={[
    {icon: 'students', value: n(t.pupils), label: 'Inscrits', note: `${n(t.pupils_last)} l’an passé`}, {icon: 'trend', value: signed(t.difference), label: 'Écart', note: t.growth === null ? undefined : `${signed(t.growth)} %`, bad: t.shrinking},
    ...(t.back_rate !== null && t.back_rate !== undefined ? [{icon: 'users', value: percent(t.back_rate), label: 'Sont revenus', note: back(t) || 'tous les attendus'}] : []),
    ...(t.dropouts !== undefined ? [{icon: 'logout', value: n(t.dropouts), label: 'Abandons', note: `${n(t.dropouts_same_day ?? 0)} l’an passé à la même date`}] : [])]}/>
    <Card title="Ce que cela veut dire"><ul className="oe-words"><li>{moved(t)}.</li>
      {!!t.new && <li>{some(t.new, 'nouvel élève', 'nouveaux élèves')}.</li>}
      {!!t.not_back && <li>{some(t.not_back, 'élève présent', 'élèves présents')} jusqu’à la fin de l’an passé {t.not_back > 1 ? 'ne sont' : 'n’est'} pas revenu{t.not_back > 1 ? 's' : ''}, alors que la classe suivante existe dans l’école.</li>}
      {!!t.dropouts_last_year && <li>L’an passé, {some(t.dropouts_last_year, 'abandon')} sur toute l’année.</li>}
      {t.girls_share !== null && t.girls_share_last !== null && <li>Filles : {percent(t.girls_share)} des inscrits, {percent(t.girls_share_last)} l’an passé.</li>}</ul></Card></>;
}

function Rate({x, onSchool}: {x: RateLine; onSchool?: OpenSchool}) {
  const body = <span><span className="of-top"><b>{x.label}</b><strong>{percent(x.rate)}</strong></span>
    <small>{percent(x.rate_last)} l’an passé : {x.difference === 0 ? 'pareil' : `${some(Math.abs(x.difference), 'point')} de ${x.difference > 0 ? 'plus' : 'moins'}`}</small></span>;
  return <li className="of-line">{onSchool ? <button type="button" onClick={() => onSchool(x.code)}>{body}<NavGlyph g="eye" size={16}/></button> : <div>{body}</div>}</li>;
}

function Results({token, school, onSchool}: {token: string; school?: string; onSchool?: OpenSchool}) {
  const [choice, setChoice] = useState<ResultsChoice>({section: '', column: ''});
  const {data: d, error, again} = useFigures<EvolutionResults>(s => evolutionResults(token, choice, school, s), `evolution-results-${school ?? ''}-${choice.section}-${choice.column}`);
  if (!d) return <Waiting error={error} again={again}/>;
  const columns = d.sections.find(s => s.code === d.section)?.columns ?? [];
  return <Card title="Réussite" hint={d.total ? 'La même période, les deux années.' : undefined}>
    {d.sections.length > 1 && <div className="of-tabs" role="group" aria-label="Choisir la section">{d.sections.map(s => <button key={s.code} type="button" aria-pressed={d.section === s.code} onClick={() => setChoice({section: s.code, column: ''})}>{s.label}</button>)}</div>}
    {columns.length > 1 && <label className="of-pick">Résultats de <select value={d.column ?? ''} onChange={e => setChoice({section: d.section ?? '', column: e.target.value})}>{columns.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}</select></label>}
    {d.total ? <ul className="of-lines">{!school && d.by_school.length > 1 && <Rate x={{...d.total, label: 'Toutes ces écoles'}}/>}{d.by_school.map(x => <Rate key={x.code} x={x} onSchool={onSchool}/>)}</ul>
      : <p className="sc-muted">Aucune période n’est encore proclamée les deux années.</p>}</Card>;
}

export function OrganisationEvolutionPage({token, results, onSchool}: {token: string; results: boolean; onSchool: OpenSchool}) {
  const {data: d, error, again} = useFigures<OrganisationEvolution>(s => organisationEvolution(token, s), 'evolution');
  if (!d) return <Waiting error={error} again={again}/>;
  return <div className="of-page">
    {!d.years.length ? <p className="sc-muted">Aucune école n’a encore deux années dans EduSync. La comparaison s’ouvrira toute seule dès la deuxième année.</p> : <>
      <div className="of-bar"><span>{between(d)}</span><PrintPaper load={() => evolutionPaper(token)} title="D’une année à l’autre"/></div>
      <Total d={d}/>
      <Card title="Par école" hint="L’école qui a perdu le plus d’élèves vient en premier. Touchez-la pour l’ouvrir."><ul className="of-lines">{d.by_school.map(x => <Line key={x.code} x={x} onSchool={onSchool}/>)}</ul></Card>
      <Card title="Par section" hint="Touchez une section pour voir chaque école."><ul className="of-lines">{d.by_section.map(x => <Line key={x.code} x={x} onSchool={onSchool}/>)}</ul></Card>
      {d.by_level.length > 1 && <Card title="Par niveau"><ul className="of-lines">{d.by_level.map(x => <Line key={x.code} x={x} onSchool={onSchool}/>)}</ul></Card>}
      {results && <Results token={token} onSchool={onSchool}/>}</>}
    {d.missing.length > 0 && <Card title="Pas dans cette comparaison"><ul className="of-watch">{d.missing.map(m => <li key={m.id} className="is-soft"><div><NavGlyph g="info" size={18}/><span><b>{m.name}</b><small>{m.why}.</small></span></div></li>)}</ul></Card>}
  </div>;
}

/** On the home: the gap with last year, and the way in. Nothing before a school has two years. */
export function EvolutionGlance({token, onOpen}: {token: string; onOpen: () => void}) {
  const {data: d} = useFigures<OrganisationEvolution>(s => organisationEvolution(token, s), 'evolution-glance');
  if (!d?.years.length) return null;
  return <Card title="D’une année à l’autre"><button type="button" className="of-glance" onClick={onOpen}><NavGlyph g="trend" size={20}/><span>
    <small>{d.missing.length ? `${some(d.schools - d.missing.length, 'école comparée', 'écoles comparées')}` : 'Toutes les écoles'}</small><b>{moved(d.total)}</b></span><NavGlyph g="eye" size={16}/></button></Card>;
}

export function SchoolEvolutionPart({token, id, results}: {token: string; id: string; results: boolean}) {
  const {data: d, error, again} = useFigures<SchoolEvolution>(s => schoolEvolution(token, id, s), `evolution-${id}`);
  if (!d) return <Waiting error={error} again={again}/>;
  if (d.missing) return <p className="of-calm is-soft"><NavGlyph g="info" size={16}/>{d.missing}.</p>;
  return <><div className="of-bar"><span>{between(d)}</span><PrintPaper load={() => evolutionPaper(token, id)} title={`D’une année à l’autre — ${d.school.name}`}/></div>
    <Total d={d}/>
    <Card title="Par section"><ul className="of-lines">{d.by_section.map(x => <Line key={x.code} x={x}/>)}</ul></Card>
    {d.by_level.length > 1 && <Card title="Par niveau"><ul className="of-lines">{d.by_level.map(x => <Line key={x.code} x={x}/>)}</ul></Card>}
    {results && <Results token={token} school={id}/>}</>;
}
