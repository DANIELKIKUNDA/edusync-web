import React, {useEffect, useState} from 'react';
import {Card, some, useFigures, Waiting} from './organisation_figures';
import {friendlyError} from './platform/errors';
import {formatDate, formatMoney} from './platform/format';
import {NavGlyph} from './platform/nav_icons';
import {classPupils, findPupils, pupilFile, type ClassLine, type PupilFile, type PupilList, type PupilRow} from './platform/organisations_api';
import type {Amount, Column, Payments, Presence} from './parents/api';

/* Inside a school of the organisation, read only: a class, a pupil by name, his file. The server sends only the parts that the
   policy opens; a part that is not sent is not shown, and nothing says that it exists. */
type Open = (id: string) => void;
const sums = (a: Amount[]) => a.map(x => formatMoney(x.amount, x.currency)).join(' + ');

function Rows({list, onOpen, inClass}: {list: PupilRow[]; onOpen?: Open; inClass?: boolean}) {
  return <ul className="of-lines">{list.map(p => {
    const body = <span><span className="of-top"><b>{p.name}</b></span><small>{[inClass ? '' : p.class_label, p.matricule, p.gender === 'F' ? 'Fille' : p.gender === 'M' ? 'Garçon' : ''].filter(Boolean).join(' · ')}</small>
      {p.state && p.state !== 'PRESENT' && <small className="of-bad">{p.state_label}</small>}</span>;
    return <li key={p.id} className="of-line">{onOpen ? <button type="button" onClick={() => onOpen(p.id)}>{body}<NavGlyph g="eye" size={16}/></button> : <div>{body}</div>}</li>;
  })}</ul>;
}

/** Search by name, or choose a class. `onOpen` is absent when the policy opens the names but not the files. */
export function PupilsPart({token, school, classes, chosen, onClass, onOpen}: {token: string; school: string; classes: ClassLine[]; chosen: string; onClass: (id: string) => void; onOpen?: Open}) {
  const [q, setQ] = useState(''); const [found, setFound] = useState<PupilList | null>(null); const [error, setError] = useState(''); const words = q.trim();
  useEffect(() => {
    setFound(null); setError('');
    if (words.length < 2) return;
    const ctl = new AbortController();
    const wait = window.setTimeout(() => findPupils(token, school, words, ctl.signal).then(setFound).catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); }), 300);
    return () => { window.clearTimeout(wait); ctl.abort(); };
  }, [token, school, words]);
  return <>
    <label className="or-search"><NavGlyph g="search" size={16}/><input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="Nom ou matricule de l’élève" aria-label="Chercher un élève"/></label>
    {words.length >= 2 ? <>
      {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
      {!found && !error && <div className="es-skeleton" aria-busy="true"><i/><i/></div>}
      {found && (found.items.length ? <Card title={some(found.items.length, 'élève trouvé', 'élèves trouvés')} hint={found.items.length >= found.limit ? 'Il y en a peut-être d’autres : écrivez le nom complet.' : undefined}><Rows list={found.items} onOpen={onOpen}/></Card>
        : <p className="sc-muted">Aucun élève ne porte ce nom dans cette école.</p>)}</>
      : <><label className="of-pick"><span>Ou choisissez une classe</span><select value={chosen} onChange={e => onClass(e.target.value)}><option value="">Choisir…</option>
        {classes.map(c => <option key={c.id} value={c.id}>{c.label} · {c.section}</option>)}</select></label>
        {chosen && <OneClass key={chosen} token={token} school={school} id={chosen} label={classes.find(c => c.id === chosen)?.label ?? 'Classe'} onOpen={onOpen}/>}</>}
  </>;
}

function OneClass({token, school, id, label, onOpen}: {token: string; school: string; id: string; label: string; onOpen?: Open}) {
  const {data: d, error, again} = useFigures<PupilList>(s => classPupils(token, school, id, s), id);
  if (!d) return <Waiting error={error} again={again}/>;
  return <Card title={`${label} : ${some(d.items.length, 'élève')}`}>{d.items.length ? <Rows list={d.items} onOpen={onOpen} inClass/> : <p className="sc-muted">Aucun élève dans cette classe.</p>}</Card>;
}

export function PupilPage({token, school, id}: {token: string; school: string; id: string}) {
  const {data: d, error, again} = useFigures<PupilFile>(s => pupilFile(token, school, id, s), id);
  if (!d) return <Waiting error={error} again={again}/>;
  const p = d.pupil;
  return <div className="of-page">
    <div className="or-head"><h2>{p.name}</h2><p className="sc-muted">{[p.class_label, p.matricule, p.gender === 'F' ? 'Fille' : p.gender === 'M' ? 'Garçon' : ''].filter(Boolean).join(' · ')}</p>
      {p.state && p.state !== 'PRESENT' && <p className="of-calm is-soft"><NavGlyph g="info" size={16}/>{p.state_label}</p>}</div>
    {!d.validated && <p className="of-calm is-soft"><NavGlyph g="info" size={16}/>L’école n’a pas encore validé son inscription.</p>}
    {d.money && <Money d={d.money}/>}{d.results && <Results columns={d.results.columns}/>}{d.presence && <Days d={d.presence}/>}
    {d.guardians && <Card title="Famille">{d.guardians.length ? <ul className="of-lines">{d.guardians.map((g, i) => <li key={i} className="of-line"><div><span><span className="of-top"><b>{g.name}</b></span><small>{g.role}{g.main ? ' · responsable principal' : ''}</small></span>
      {g.phone && <a className="sc-btn of-print" href={`tel:${g.phone}`}><NavGlyph g="phone" size={16}/>{g.phone}</a>}</div></li>)}</ul> : <p className="sc-muted">Aucun responsable noté par l’école.</p>}</Card>}
    <p className="sc-hint">Vous regardez, vous ne modifiez rien. Pour corriger une information, parlez-en à l’école.</p>
  </div>;
}

function Money({d}: {d: Payments}) {
  return <Card title="Paiements">
    <p className={`of-calm${d.late.length ? ' is-bad' : ''}`}><NavGlyph g={d.late.length ? 'alert' : 'check'} size={16}/><span>{d.late.length ? <><b>En retard : {sums(d.late)}</b><br/>{d.late_labels.join(', ')}</> : 'Aucun retard : tous les mois passés sont payés.'}</span></p>
    <dl className="of-sums"><div><dt>Payé cette année</dt><dd>{sums(d.paid) || formatMoney('0', 'CDF')}</dd></div>{d.now.length > 0 && <div><dt>À payer ce mois-ci</dt><dd>{sums(d.now)}</dd></div>}</dl>
    {d.payments.length > 0 && <details className="of-more"><summary>Voir {some(d.payments.length, 'reçu')}</summary><ul className="of-lines">{d.payments.map(x => <li key={x.receipt} className="of-line"><div><span>
      <span className="of-top"><b>{formatMoney(x.amount, x.currency)}</b><small>{formatDate(x.paid_at)}</small></span><small>{x.for.join(', ') || 'Paiement'} · reçu {x.receipt}</small>{x.cancelled && <small className="of-bad">Reçu annulé</small>}</span></div></li>)}</ul></details>}</Card>;
}

function Results({columns}: {columns: Column[]}) {
  return <Card title="Résultats" hint="Seulement les résultats déjà proclamés.">{columns.length ? <ul className="of-lines">{columns.map(c => <li key={c.code} className="of-line"><div><span>
    <span className="of-top"><b>{c.label}</b><strong>{c.status === 'CLASSE' ? `${c.percent} %` : 'Non classé'}</strong></span>
    {c.status === 'CLASSE' && <small>{c.place === 1 ? '1re place' : `${c.place}e place`} sur {c.ranked}</small>}{c.failures.length > 0 && <small>{some(c.failures.length, 'échec')} : {c.failures.join(', ')}</small>}</span></div></li>)}</ul>
    : <p className="sc-muted">Aucun résultat proclamé pour le moment.</p>}</Card>;
}

function Days({d}: {d: Presence}) {
  return <Card title="Présences">{d.days_called ? <dl className="of-sums"><div><dt>Jours où l’appel a été fait</dt><dd>{d.days_called}</dd></div><div><dt>Absences</dt><dd>{d.absent}</dd></div>
    <div className={d.unjustified ? 'of-late' : ''}><dt>Absences sans motif</dt><dd>{d.unjustified}</dd></div><div><dt>Retards</dt><dd>{d.late}</dd></div></dl> : <p className="sc-muted">L’appel n’a pas encore été fait.</p>}</Card>;
}
