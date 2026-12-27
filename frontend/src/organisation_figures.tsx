import React, {useEffect, useId, useState} from 'react';
import {previewPdf} from './document_io';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {figuresPaper, organisationFigures, schoolFigures, type FigureLine, type OrganisationFigures, type People, type SchoolFigures} from './platform/organisations_api';
import './organisation_figures.css';

/* The dashboards of an organisation (owner, 2026-12-27: « l'accueil doit tout parler »). Every total opens to its detail,
   school by school, and every school opens to its classes. Read only; the figures come added up from the server. */
const n = (v: number) => new Intl.NumberFormat('fr-FR').format(v);
export const some = (v: number, one: string, many = one + 's') => `${n(v)} ${v > 1 ? many : one}`;
const perClass = (x: FigureLine) => `${some(x.per_class, 'élève')} par classe`;
export type OpenSchool = (id: string) => void;

/** Read again each time the page is opened; the last figures stay visible meanwhile. */
export function useFigures<T>(load: (signal: AbortSignal) => Promise<T>, key: string) {
  const [data, setData] = useState<{key: string; value: T} | null>(null); const [error, setError] = useState(''); const [turn, setTurn] = useState(0);
  useEffect(() => {
    const ctl = new AbortController(); setError('');
    load(ctl.signal).then(value => setData({key, value})).catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); });
    return () => ctl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, turn]);
  return {data: data?.key === key ? data.value : null, error, again: () => setTurn(t => t + 1)};
}

export function Waiting({error, again}: {error: string; again: () => void}) {
  return error ? <div className="es-alert es-alert-bad" role="alert"><span>{error}</span><button type="button" className="sc-btn" onClick={again}>Réessayer</button></div>
    : <div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>;
}

export function PrintPaper({load, title, label = 'Imprimer'}: {load: () => Promise<Blob>; title: string; label?: string}) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  const print = async () => { setBusy(true); setError(''); try { previewPdf(await load(), title); } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); } };
  return <><button type="button" className="sc-btn of-print" disabled={busy} onClick={print}><NavGlyph g="print" size={16}/>{busy ? 'Préparation…' : label}</button>
    {error && <span className="es-alert es-alert-bad" role="alert">{error}</span>}</>;
}

function Split({p}: {p: People}) {
  return p.total > 0 ? <span className="of-split" aria-hidden="true"><i style={{flexGrow: p.girls}}/><i style={{flexGrow: p.boys}}/></span> : null;
}
const sexes = (p: People) => `${some(p.girls, 'fille')} · ${some(p.boys, 'garçon')}${p.total > p.girls + p.boys ? ` · ${n(p.total - p.girls - p.boys)} sans sexe noté` : ''}`;
const left = (x: {dropouts?: People; dropout_rate?: number}) => x.dropouts?.total ? `${some(x.dropouts.total, 'abandon')}${x.dropout_rate === undefined ? '' : ` (${n(x.dropout_rate)} %)`}` : '';

const lost = (x: {deaths?: number}) => x.deaths ? `${n(x.deaths)} décès` : '';

/** One line; with a detail it opens to its schools. `count` says what the line adds up besides pupils. */
function Line({x, count, onSchool}: {x: FigureLine; count: string; onSchool?: OpenSchool}) {
  const [open, setOpen] = useState(false); const id = useId(); const more = x.detail.length > 0 && !!onSchool;
  const body = <><span className="of-top"><b>{x.label}</b><strong>{n(x.pupils.total)}</strong></span><Split p={x.pupils}/><small>{sexes(x.pupils)}</small><small>{count}</small>
    {left(x) && <small className={x.alarming ? 'of-bad' : ''}>{x.alarming && <NavGlyph g="alert" size={13}/>}{left(x)}</small>}{lost(x) && <small>{lost(x)}</small>}</>;
  return <li className="of-line">
    {more ? <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}><span>{body}</span><NavGlyph g={open ? 'minus' : 'plus'} size={16}/></button>
      : onSchool ? <button type="button" onClick={() => onSchool(x.code)}><span>{body}</span><NavGlyph g="eye" size={16}/></button> : <div><span>{body}</span></div>}
    {more && open && <ul id={id} className="of-lines of-inner">{x.detail.map(d => <Line key={d.code} x={d} count={classesOf(d)} onSchool={onSchool}/>)}</ul>}
  </li>;
}
const classesOf = (x: FigureLine) => `${some(x.classes, 'classe')} · ${perClass(x)}${x.classes > 1 ? ` · la plus grande en a ${n(x.largest)}` : ''}`;
const inSchools = (x: FigureLine) => `${some(x.classes, 'classe')} dans ${some(x.schools, 'école')} · ${perClass(x)}`;

export function Card({title, hint, children, action}: {title: string; hint?: string; children: React.ReactNode; action?: React.ReactNode}) {
  return <section className="sc-card of-card"><div className="sc-card-head"><h3>{title}</h3>{action}</div>{hint && <p className="sc-hint">{hint}</p>}{children}</section>;
}

export function Tiles({items}: {items: {icon: string; value: string; label: string; note?: string; bad?: boolean; onOpen?: () => void}[]}) {
  return <div className="of-tiles">{items.map(t => {
    const inside = <><NavGlyph g={t.icon} size={18}/><strong className={t.value.length > 7 ? 'of-long' : undefined}>{t.value}</strong><b>{t.label}</b>{t.note && <small>{t.note}</small>}</>;
    return t.onOpen ? <button key={t.label} type="button" className={`of-tile${t.bad ? ' is-bad' : ''}`} onClick={t.onOpen}>{inside}</button> : <div key={t.label} className={`of-tile${t.bad ? ' is-bad' : ''}`}>{inside}</div>;
  })}</div>;
}
export const yearText = (years: string[]) => years.length > 1 ? `Années scolaires ${years.join(', ')} : toutes les écoles ne sont pas dans la même année.` : years.length ? `Année scolaire ${years[0]}` : '';
export type View = 'section' | 'level' | 'option' | 'school' | 'dropouts';

export function OrganisationHome({token, onSchool, onView, onSchools, money, alerts}: {token: string; onSchool: OpenSchool; onView: (v: View) => void; onSchools: () => void; money?: React.ReactNode; alerts?: React.ReactNode}) {
  const {data: d, error, again} = useFigures<OrganisationFigures>(s => organisationFigures(token, s), 'home');
  if (!d) return <Waiting error={error} again={again}/>;
  if (!d.schools) return <p className="sc-muted">Aucune école n’est encore rattachée à votre organisation.</p>;
  const t = d.total; const alarms = d.by_school.filter(x => x.alarming); const counted = d.schools - d.missing.length;
  return <div className="of-page">
    <div className="of-bar"><span>{yearText(d.years)}</span><PrintPaper load={() => figuresPaper(token)} title="Effectifs de l’organisation"/></div>
    <Tiles items={[
      {icon: 'school', value: n(d.schools), label: d.schools > 1 ? 'Écoles' : 'École', note: d.missing.length ? `${n(counted)} avec des chiffres` : undefined, onOpen: onSchools},
      {icon: 'students', value: n(t.pupils.total), label: 'Élèves', note: 'encore à l’école', onOpen: () => onView('section')},
      {icon: 'layers', value: n(t.classes), label: t.classes > 1 ? 'Classes' : 'Classe', note: `${perClass(t)}`, onOpen: () => onView('level')},
      ...(d.movements ? [{icon: 'logout', value: n(t.dropouts?.total ?? 0), label: 'Abandons', note: `${n(t.dropout_rate ?? 0)} % des inscrits`, bad: t.alarming, onOpen: () => onView('dropouts')}] : [])]}/>
    {alerts}
    {t.pupils.total > 0 && <Card title="Filles et garçons"><div className="of-sexes"><span><i/><b>{n(t.pupils.girls)}</b> filles ({n(t.girls_share)} %)</span><span><i/><b>{n(t.pupils.boys)}</b> garçons</span></div><Split p={t.pupils}/>
      {t.pupils.total > t.pupils.girls + t.pupils.boys && <p className="sc-hint">{some(t.pupils.total - t.pupils.girls - t.pupils.boys, 'élève')} sans sexe noté par l’école.</p>}</Card>}
    {!!t.deaths && <p className="of-calm is-soft"><NavGlyph g="info" size={16}/>{lost(t)} cette année, comptés à part des abandons.</p>}
    {(alarms.length > 0 || d.missing.length > 0) ? <Card title="À regarder"><ul className="of-watch">
      {alarms.map(x => <li key={x.code}><button type="button" onClick={() => onSchool(x.code)}><NavGlyph g="alert" size={18}/><span><b>{x.label}</b><small>{left(x)} : votre alerte est à {d.dropout_alert} %</small></span></button></li>)}
      {d.missing.map(m => <li key={m.id} className="is-soft"><div><NavGlyph g="info" size={18}/><span><b>{m.name}</b><small>{m.why}. Cette école n’est pas dans les totaux.</small></span></div></li>)}</ul></Card>
      : d.movements && <p className="of-calm"><NavGlyph g="check" size={16}/>Aucune école n’atteint votre alerte de {d.dropout_alert} % d’abandons.</p>}
    {money}
    {d.by_section.length > 0 && <Card title="Par section" hint="Touchez une section pour voir chaque école."><ul className="of-lines">{d.by_section.map(x => <Line key={x.code} x={x} count={inSchools(x)} onSchool={onSchool}/>)}</ul></Card>}
    {d.by_level.length > 0 && <button type="button" className="sc-btn sc-btn-primary of-wide" onClick={() => onView('level')}><NavGlyph g="chart" size={16}/>Voir par niveau : 1re, 2e, 3e…</button>}
    {d.most_dropouts.length > 0 && <Card title="Écoles avec le plus d’abandons"><Dropouts lines={d.most_dropouts.slice(0, 5)} onSchool={onSchool}/>
      {d.most_dropouts.length > 5 && <button type="button" className="sc-btn of-wide" onClick={() => onView('dropouts')}>Voir les {n(d.most_dropouts.length)} écoles</button>}</Card>}
  </div>;
}

function Dropouts({lines, onSchool}: {lines: FigureLine[]; onSchool: OpenSchool}) {
  const top = Math.max(1, ...lines.map(x => x.dropouts?.total ?? 0));
  return <ol className="of-rank">{lines.map(x => <li key={x.code}><button type="button" onClick={() => onSchool(x.code)}>
    <span className="of-top"><b>{x.label}</b><strong>{n(x.dropouts?.total ?? 0)}</strong></span><span className="of-one" aria-hidden="true"><i style={{width: `${(x.dropouts?.total ?? 0) * 100 / top}%`}}/></span>
    <small className={x.alarming ? 'of-bad' : ''}>{x.alarming && <NavGlyph g="alert" size={13}/>}{n(x.dropout_rate ?? 0)} % de ses {n(x.enrolled?.total ?? 0)} inscrits · {sexes(x.dropouts ?? {girls: 0, boys: 0, total: 0})}</small></button></li>)}</ol>;
}

const VIEWS: [View, string][] = [['section', 'Par section'], ['level', 'Par niveau'], ['option', 'Par option'], ['school', 'Par école'], ['dropouts', 'Abandons']];
export function OrganisationSyntheses({token, view, onView, onSchool}: {token: string; view: View; onView: (v: View) => void; onSchool: OpenSchool}) {
  const {data: d, error, again} = useFigures<OrganisationFigures>(s => organisationFigures(token, s), 'syntheses');
  if (!d) return <Waiting error={error} again={again}/>;
  const views = VIEWS.filter(([k]) => k === 'option' ? d.by_option.length > 0 : k === 'dropouts' ? d.movements : true); const shown = views.some(([k]) => k === view) ? view : 'section';
  const lines = {section: d.by_section, level: d.by_level, option: d.by_option, school: d.by_school, dropouts: d.most_dropouts}[shown];
  return <div className="of-page">
    <div className="of-bar"><span>{yearText(d.years)}</span><PrintPaper load={() => figuresPaper(token)} title="Effectifs de l’organisation"/></div>
    <div className="of-tabs" role="group" aria-label="Choisir la synthèse">{views.map(([k, label]) => <button key={k} type="button" aria-pressed={shown === k} onClick={() => onView(k)}>{label}</button>)}</div>
    {!lines.length ? <p className="sc-muted">{shown === 'dropouts' ? 'Aucun abandon cette année.' : 'Aucun élève inscrit pour le moment.'}</p>
      : shown === 'dropouts' ? <Card title="Écoles avec le plus d’abandons"><Dropouts lines={lines} onSchool={onSchool}/></Card>
      : <Card title={VIEWS.find(([k]) => k === shown)![1]} hint={shown === 'school' ? 'Touchez une école pour voir ses classes.' : 'Touchez une ligne pour voir chaque école.'}>
        <ul className="of-lines">{lines.map(x => <Line key={x.code} x={x} count={shown === 'school' ? classesOf(x) : inSchools(x)} onSchool={onSchool}/>)}</ul>
        <p className="of-total"><b>Total</b><span>{some(d.total.pupils.total, 'élève')} · {sexes(d.total.pupils)} · {some(d.total.classes, 'classe')}</span></p></Card>}
    {d.missing.length > 0 && <p className="sc-hint">Pas dans les totaux : {d.missing.map(m => m.name).join(', ')}.</p>}
  </div>;
}

/** The headcounts of one school. With `onClass`, a class opens to its pupils. */
export function SchoolCountsPart({token, d, onClass}: {token: string; d: SchoolFigures; onClass?: (id: string) => void}) {
  const t = d.total; const sections = [...new Set(d.classes.map(c => c.section))];
  return <>
    <div className="of-bar"><span>{yearText(d.years)}</span>{!d.missing && <PrintPaper load={() => figuresPaper(token, d.school.id)} title={`Effectifs — ${d.school.name}`}/>}</div>
    {d.missing ? <p className="of-calm is-soft"><NavGlyph g="info" size={16}/>{d.missing}.</p> : <>
      <Tiles items={[{icon: 'students', value: n(t.pupils.total), label: 'Élèves', note: `${sexes(t.pupils)}`}, {icon: 'layers', value: n(t.classes), label: t.classes > 1 ? 'Classes' : 'Classe', note: `${perClass(t)}`},
        ...(d.movements ? [{icon: 'logout', value: n(t.dropouts?.total ?? 0), label: 'Abandons', note: `${n(t.dropout_rate ?? 0)} % des inscrits`, bad: t.alarming},
          {icon: 'external', value: n(t.transfers?.total ?? 0), label: 'Transferts', note: 'partis dans une autre école'}, ...(t.deaths ? [{icon: 'info', value: n(t.deaths), label: 'Décès', note: 'à part des abandons'}] : [])] : [])]}/>
      <Card title="Par section"><ul className="of-lines">{d.by_section.map(x => <Line key={x.code} x={x} count={classesOf(x)}/>)}</ul></Card>
      {d.by_option.length > 0 && <Card title="Par option"><ul className="of-lines">{d.by_option.map(x => <Line key={x.code} x={x} count={classesOf(x)}/>)}</ul></Card>}
      {sections.map(s => <Card key={s} title={`Classes : ${s}`}><ul className="of-lines">{d.classes.filter(c => c.section === s).map(c => <Room key={c.id} onOpen={onClass && (() => onClass(c.id))}>
        <span className="of-top"><b>{c.label}</b><strong>{n(c.pupils.total)}</strong></span><Split p={c.pupils}/><small>{sexes(c.pupils)}</small>
        {gone(c) && <small>{gone(c)}</small>}</Room>)}</ul></Card>)}
    </>}
  </>;
}
const gone = (c: SchoolFigures['classes'][number]) => [left(c), lost(c), c.transfers?.total ? some(c.transfers.total, 'transfert') : ''].filter(Boolean).join(' · ');
const Room = ({onOpen, children}: {onOpen?: () => void; children: React.ReactNode}) => <li className="of-line">{onOpen ? <button type="button" onClick={onOpen}><span>{children}</span><NavGlyph g="eye" size={16}/></button> : <div><span>{children}</span></div>}</li>;
