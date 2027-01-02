import React, {useEffect, useRef, useState} from 'react';
import {toast} from 'sonner';
import {parentReminders, saveParentReminders, type ReminderChoice, type ReminderPlan} from './api';
import {longDay} from './attendance';
import {friendlyError} from './platform/errors';
import {OnlineActionButton} from './platform/online_action';
import {Button, Skeleton} from './platform/ui';
import {useEntryKey} from './platform/entry_key';

/* « C'est le système lui-même qui signale » (owner, 2026-12-25): the school switches on once, chooses two days, and reads the very
   words the parents will receive. */
const range = (a: number, b: number) => Array.from({length: b - a + 1}, (_, i) => a + i);
const chosen = ({on, reminder_day, stop_day, turns_away}: ReminderChoice): ReminderChoice => ({on, reminder_day, stop_day, turns_away});

export function Reminders({token}: {token: string}) {
  const [plan, setPlan] = useState<ReminderPlan | null>(null), [error, setError] = useState(''), [busy, setBusy] = useState(false), [changed, setChanged] = useState(false);
  const last = useRef(0);
  const load = () => { parentReminders(token).then(p => { setPlan(p); setError(''); }).catch(e => setError(friendlyError(e))); };
  const entry = useEntryKey(token, !!plan);
  useEffect(load, [entry]);
  if (!plan) return error ? <p className="ps-error" role="alert">{error} <Button onClick={load}>Réessayer</Button></p> : <Skeleton block/>;
  const set = (v: Partial<ReminderChoice>) => {
    const next = {...plan, ...v}, turn = ++last.current;
    setPlan(next); setChanged(true);
    parentReminders(token, chosen(next)).then(p => { if (turn === last.current) setPlan(p); }).catch(e => { if (turn === last.current) setError(friendlyError(e)); });
  };
  const save = async () => { setBusy(true); setError(''); last.current++;
    try { setPlan(await saveParentReminders(token, chosen(plan))); setChanged(false); toast.success(plan.on ? 'EduSync rappellera les parents tout seul' : 'Les rappels des frais sont arrêtés'); } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); } };
  return <form className="ps-opening" onSubmit={e => { e.preventDefault(); void save(); }}>
    <section className="ps-auto"><h3>Toujours automatique</h3><p>EduSync prévient le parent seul, sans que personne n’écrive : paiement reçu, reçu annulé, absence sans motif, retard, résultats proclamés.</p></section>
    <fieldset disabled={!plan.can_configure}>
      <label><input type="checkbox" checked={plan.on} onChange={e => set({on: e.target.checked})}/><span><b>Rappeler les frais non payés</b><small>Seulement aux parents qui doivent encore, le soir à partir de 17 h.</small></span></label>
      {plan.on && <><div className="ps-when"><label><span>Premier rappel, chaque mois</span><select value={plan.reminder_day} onChange={e => set({reminder_day: Number(e.target.value)})}>{range(10, 28).map(d => <option key={d} value={d}>le {d}</option>)}</select></label>
        <label><span>Contrôle, le mois suivant</span><select value={plan.stop_day} onChange={e => set({stop_day: Number(e.target.value)})}>{range(1, 20).map(d => <option key={d} value={d}>{d === 1 ? 'le 1er' : `le ${d}`}</option>)}</select></label></div>
        <label><input type="checkbox" checked={plan.turns_away} onChange={e => set({turns_away: e.target.checked})}/><span><b>L’école renvoie l’élève qui n’a pas payé</b><small>La veille au soir, le parent est prié de régulariser ou de garder l’enfant à la maison.</small></span></label></>}
    </fieldset>
    {plan.on && <section className="ps-auto"><h3>Prochains rappels</h3>{plan.next.length === 0 ? <p>Aucune année scolaire en cours : rien ne partira.</p> : <ol>{plan.next.map(n => <li key={n.step + n.on}><b>{longDay(n.on)}, le soir</b><p className="ps-said">{n.title}. {n.body}</p></li>)}</ol>}
      <p className="ps-note">Exemple avec un élève imaginaire. EduSync ne dérange pas la famille qui a promis une date, ni l’enfant payé sur un salaire. Il tient compte des congés.</p></section>}
    {error && <p className="ps-error" role="alert">{error}</p>}
    {plan.can_configure ? <OnlineActionButton className="ui-btn ui-btn-primary ui-btn-md" disabled={busy || !changed}><span>{busy ? 'Enregistrement…' : 'Enregistrer'}</span></OnlineActionButton> : <p className="ps-note">Le préfet ou l’administrateur de l’école décide de ces choix.</p>}
  </form>;
}
