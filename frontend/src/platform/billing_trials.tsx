/* The schools in their 30 free days: who to call, and when. */
import React from 'react';
import {EmptyState} from './ui';
import {left, longDay, price, toCall, type SchoolTrial} from './trial';

export function Trials({items}: {items: SchoolTrial[]}) {
  return <section className="bl-panel">
    <div className="bl-head"><h3>Essais gratuits</h3></div>
    {!items.length ? <EmptyState icon="school" title="Aucune école en essai" text="Une école reçoit ses 30 jours quand vous acceptez sa demande (Écoles, « Demandes »)." /> :
      <ul className="bl-list">{items.map(x => <li key={x.school_id} className="bl-card" aria-label={x.school_name}>
        <div className="bl-card-top"><b className="bl-school">{x.school_name}</b><span className={`bl-status ${x.days_left ? toCall(x) ? 'warn' : 'info' : 'bad'}`}>{left(x)}</span></div>
        <dl className="bl-facts">
          <div><dt>Dernier jour</dt><dd>{longDay(x.last_day)}</dd></div>
          <div><dt>Formule</dt><dd>{x.formula}</dd></div>
          <div><dt>Prix</dt><dd>{price(x)}</dd></div>
        </dl>
        {x.phone && <div className="bl-card-actions"><a className="sc-btn bl-call" href={`tel:${x.phone.replace(/[^+\d]/g, '')}`}>Appeler {x.phone}</a></div>}
      </li>)}</ul>}
  </section>;
}
