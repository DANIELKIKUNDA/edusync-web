/* The free trial, as the school sees it: a line at the home, a card in « Mon abonnement ». */
import React, {useEffect, useState} from 'react';
import {getSchoolSubscriptionAccount} from './school_subscription_api';
import {left, longDay, price, type Trial} from './trial';
import './trial.css';

export function TrialNotice({token, onOpen}: {token: string; onOpen: () => void}) {
  const [trial, setTrial] = useState<Trial | null>(null);
  useEffect(() => {
    let on = true;
    getSchoolSubscriptionAccount(token).then(a => { if (on) setTrial(a.trial); }).catch(() => undefined);      // a reminder: silent without a connection
    return () => { on = false; };
  }, [token]);
  if (!trial) return null;
  return <button type="button" className="tr-notice" onClick={onOpen}><b>{left(trial)}</b><span>Voir mon abonnement</span></button>;
}

export function TrialCard({trial}: {trial: Trial}) {
  const over = trial.days_left === 0;
  return <section className="tr-card" aria-label="Essai gratuit">
    <h3>{left(trial)}</h3>
    {!over && <progress max={30} value={30 - trial.days_left} aria-label="Jours d’essai passés" />}
    <dl>
      <div><dt>{over ? 'Essai terminé le' : 'Dernier jour gratuit'}</dt><dd>{longDay(trial.last_day)}</dd></div>
      <div><dt>Votre formule</dt><dd>{trial.formula}</dd></div>
      <div><dt>{over ? 'Prix' : 'Prix après l’essai'}</dt><dd>{price(trial)}</dd></div>
    </dl>
    <p>{over ? 'Vos données sont conservées. L’équipe EduSync vous appelle pour la suite.'
      : 'Vous n’avez rien à payer pendant l’essai. L’équipe EduSync vous appelle avant la fin.'}</p>
  </section>;
}
