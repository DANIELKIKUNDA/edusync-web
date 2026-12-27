import React from 'react';
import {Card, OpenSchool, PrintPaper, Tiles, useFigures, Waiting, yearText} from './organisation_figures';
import {formatMoney} from './platform/format';
import {NavGlyph} from './platform/nav_icons';
import {moneyPaper, organisationMoney, schoolMoney, type Fees, type MoneyLine, type OrganisationMoney, type Received, type SchoolMoney} from './platform/organisations_api';

/* The money of the schools, for a private promoter only: the server refuses it to every other organisation. Francs and
   dollars are never added. « À payer » = what is already due: the rate is judged on it, never on the months to come. */
const percent = (v: number) => `${new Intl.NumberFormat('fr-FR').format(v)} %`;
const WORDS: Record<string, string> = {CDF: 'Francs congolais', USD: 'Dollars'};
const today = (r: Received[]) => r.map(x => formatMoney(x.today, x.currency)).join(' · ') || formatMoney('0', 'CDF');

function Rate({f, alert}: {f: Fees; alert: number}) {
  if (f.rate === null) return <small>Rien n’est encore à payer.</small>;
  return <><span className="of-one" aria-hidden="true"><i style={{width: `${Math.min(100, f.rate)}%`}}/></span>
    <small className={f.rate < alert ? 'of-bad' : ''}>{f.rate < alert && <NavGlyph g="alert" size={13}/>}{percent(f.rate)} payé sur {formatMoney(f.due, f.currency)}</small>
    {Number(f.late) > 0 && <small>En retard : {formatMoney(f.late, f.currency)}</small>}</>;
}

function Row({x, alert, onOpen}: {x: MoneyLine; alert: number; onOpen?: () => void}) {
  const body = <span><span className="of-top"><b>{x.label}</b></span>{x.fees.map(f => <Rate key={f.currency} f={f} alert={alert}/>)}
    {!x.fees.length && <small>Aucun frais fixé.</small>}{x.received.length > 0 && <small>Reçu aujourd’hui : {today(x.received)}</small>}</span>;
  return <li className="of-line">{onOpen ? <button type="button" onClick={onOpen}>{body}<NavGlyph g="eye" size={16}/></button> : <div>{body}</div>}</li>;
}

function Money({total, alert}: {total: MoneyLine; alert: number}) {
  const currencies = [...new Set([...total.received, ...total.fees].map(x => x.currency))];
  return <>{currencies.map(c => {
    const r = total.received.find(x => x.currency === c); const f = total.fees.find(x => x.currency === c); const m = (v: string) => formatMoney(v, c);
    return <React.Fragment key={c}>
      {currencies.length > 1 && <h3 className="of-cur">{WORDS[c] ?? c}</h3>}
      {r && <Tiles items={[{icon: 'finance', value: m(r.today), label: 'Reçu aujourd’hui'}, {icon: 'calendar', value: m(r.week), label: 'Cette semaine'}, {icon: 'calendar', value: m(r.month), label: 'Ce mois'},
        {icon: 'chart', value: m(r.year), label: 'Depuis la rentrée'}]}/>}
      {f && <Card title="Frais des élèves"><dl className="of-sums"><div><dt>À payer jusqu’à aujourd’hui</dt><dd>{m(f.due)}</dd></div><div><dt>Déjà payé là-dessus</dt><dd>{m(f.due_settled)}</dd></div>
        <div className={Number(f.late) > 0 ? 'of-late' : ''}><dt>En retard</dt><dd>{m(f.late)}</dd></div></dl><div className="of-rate"><Rate f={{...f, late: '0'}} alert={alert}/></div>
        <p className="sc-hint">Toute l’année : {m(f.expected)} attendus, il reste {m(f.left)}. Un mois est à payer une fois terminé.</p></Card>}
    </React.Fragment>;
  })}</>;
}

/** On the home of a private promoter: today's money and the schools that collect too little. */
export function MoneyGlance({token, onMoney, onSchool}: {token: string; onMoney: () => void; onSchool: OpenSchool}) {
  const {data: d, error, again} = useFigures<OrganisationMoney>(s => organisationMoney(token, s), 'money-glance');
  if (!d) return <Waiting error={error} again={again}/>;
  const slow = d.by_school.filter(x => x.alarming);
  return <Card title="Argent"><button type="button" className="of-glance" onClick={onMoney}><NavGlyph g="finance" size={20}/><span><small>Reçu aujourd’hui</small><b>{today(d.total.received)}</b></span><NavGlyph g="eye" size={16}/></button>
    {slow.length > 0 ? <ul className="of-watch">{slow.slice(0, 3).map(x => <li key={x.code}><button type="button" onClick={() => onSchool(x.code)}><NavGlyph g="alert" size={18}/><span><b>{x.label}</b>
      <small>{x.fees.filter(f => f.rate !== null).map(f => `${percent(f.rate!)} payé${x.fees.length > 1 ? ` en ${f.currency === 'CDF' ? 'francs' : 'dollars'}` : ''}`).join(' · ')} : votre alerte est à {d.payment_alert} %</small></span></button></li>)}</ul>
      : d.by_school.length > 0 && <p className="of-calm"><NavGlyph g="check" size={16}/>Toutes les écoles sont au-dessus de votre alerte de {d.payment_alert} % payé.</p>}
    {slow.length > 3 && <button type="button" className="sc-btn of-wide" onClick={onMoney}>Voir les {slow.length} écoles</button>}</Card>;
}

export function OrganisationMoneyPage({token, onSchool}: {token: string; onSchool: OpenSchool}) {
  const {data: d, error, again} = useFigures<OrganisationMoney>(s => organisationMoney(token, s), 'money');
  if (!d) return <Waiting error={error} again={again}/>;
  return <div className="of-page">
    <div className="of-bar"><span>{yearText(d.years)}</span>{d.by_school.length > 0 && <PrintPaper load={() => moneyPaper(token)} title="Argent de l’organisation"/>}</div>
    <Money total={d.total} alert={d.payment_alert}/>
    {d.by_school.length > 0 ? <Card title="Par école" hint="L’école qui encaisse le moins vient en premier. Touchez-la pour voir ses classes."><ul className="of-lines">{d.by_school.map(x => <Row key={x.code} x={x} alert={d.payment_alert} onOpen={() => onSchool(x.code)}/>)}</ul></Card>
      : <p className="sc-muted">Aucun montant pour le moment.</p>}
    {d.by_section.length > 1 && <Card title="Par section"><ul className="of-lines">{d.by_section.map(x => <Row key={x.code} x={x} alert={d.payment_alert}/>)}</ul></Card>}
    {d.missing.length > 0 && <Card title="Pas dans les totaux"><ul className="of-watch">{d.missing.map(m => <li key={m.id} className="is-soft"><div><NavGlyph g="info" size={18}/><span><b>{m.name}</b><small>{m.why}.</small></span></div></li>)}</ul></Card>}
  </div>;
}

export function SchoolMoneyPart({token, id}: {token: string; id: string}) {
  const {data: d, error, again} = useFigures<SchoolMoney>(s => schoolMoney(token, id, s), `money-${id}`);
  if (!d) return <Waiting error={error} again={again}/>;
  if (d.missing) return <p className="of-calm is-soft"><NavGlyph g="info" size={16}/>{d.missing}.</p>;
  return <>
    <div className="of-bar"><span>{yearText(d.years)}</span><PrintPaper load={() => moneyPaper(token, id)} title={`Argent — ${d.school.name}`}/></div>
    <Money total={d.total} alert={d.payment_alert}/>
    {d.classes.length > 0 && <Card title="Par classe" hint="La classe qui paie le moins vient en premier."><ul className="of-lines">{d.classes.map(x => <Row key={x.code} x={x} alert={d.payment_alert}/>)}</ul></Card>}
  </>;
}
