// « Préparer la nouvelle année » (owner, 2026-12-28): the settings of the year before are taken over in one gesture. What is taken
// over is counted before; the two rules of money are asked (prices, pupils who arrive during the year); then what is left to do, in the order a school does it.
import React, {useEffect, useState} from 'react';
import {carryOverYear, yearToCarryOver, type AcademicYear, type CarriedKind, type CarriedOver} from './api';
import {friendlyError} from './platform/errors';
import {Button} from './platform/ui';
import {Modal} from './settings_wizards';

const KIND: [CarriedKind, string, string][] = [['CLASSES', 'classe', 'classes'], ['PRICES', 'prix', 'prix'], ['ARRIVALS', 'règle d’arrivée en cours d’année', 'règles d’arrivée en cours d’année'], ['DISCOUNTS', 'réduction', 'réductions'],
  ['ADMISSION', 'condition d’inscription', 'conditions d’inscription'], ['PROGRAMMES', 'programme de cours', 'programmes de cours'], ['CRITERIA', 'règle de délibération', 'règles de délibération']];
/** « 12 classes », « 1 prix »… : only what there is. */
export const carriedWords = (n: Partial<Record<CarriedKind, number>>) => KIND.filter(([k]) => n[k]).map(([k, one, many]) => `${n[k]} ${n[k]! > 1 ? many : one}`);

/** The year whose settings are taken over: the closest one before. */
export const yearBefore = (years: AcademicYear[], y: AcademicYear) =>
  years.filter(o => o.id !== y.id && o.start_date < y.start_date).sort((a, b) => b.start_date.localeCompare(a.start_date))[0];

const LEFT: Record<string, (y: string, before: string) => string> = {
  PRICES: () => 'Vérifier les prix, puis les mettre « Actif » : Paramètres › Tarifs & barèmes.',
  ARRIVALS: () => 'Avant d’inscrire les élèves : vérifier la règle de l’élève qui arrive en cours d’année, puis « Valider et activer » : Paramètres › Tarifs & barèmes › Arrivée en cours d’année.',
  CALENDAR: y => `Ensuite, mettre les dates des périodes et des examens de ${y} : Pédagogie › Calendrier.`,
  TEACHERS: () => 'Puis dire quel enseignant donne chaque cours, et les titulaires : Pédagogie › Enseignants.',
  ACTIVATE: (y, before) => `À la rentrée : clôturer ${before}, puis activer ${y}.`,
};

const QUESTIONS = [
  {kind: 'PRICES', title: (y: string) => `Les prix de ${y}`, answers: [['SAME', 'Les mêmes prix', 'Les mois à payer sont préparés tout de suite.'],
    ['TO_CONFIRM', 'Les prix vont changer', 'Ils sont repris « en attente ». Rien n’est demandé aux familles avant votre vérification.']]},
  {kind: 'ARRIVALS', title: () => 'L’élève qui arrive en cours d’année', answers: [['SAME', 'La même règle', 'La part du mois d’arrivée et les mois d’avant se calculent comme cette année.'],
    ['TO_CONFIRM', 'La règle va changer', 'Elle est reprise en brouillon : vous la modifiez, puis vous l’activez.']]},
] as const;
type Answer = 'SAME' | 'TO_CONFIRM';

export function CarryOverYear({token, year, before, onDone, onClose}: {token: string; year: AcademicYear; before: AcademicYear; onDone: () => Promise<void>; onClose: () => void}) {
  const [found, setFound] = useState<Record<CarriedKind, number>>(); const [done, setDone] = useState<CarriedOver>();
  const [said, setSaid] = useState<Partial<Record<CarriedKind, Answer>>>({}); const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  useEffect(() => { yearToCarryOver(token, before.id).then(setFound, e => setError(friendlyError(e))); }, [token, before.id]);
  const words = found && carriedWords(found), asked = QUESTIONS.filter(q => found?.[q.kind]);
  const go = async () => {
    setBusy(true); setError('');
    try { setDone(await carryOverYear(token, year.id, before.id, {prices: said.PRICES ?? 'TO_CONFIRM', arrivals: said.ARRIVALS ?? 'TO_CONFIRM'})); await onDone(); }
    catch (e) { setError(friendlyError(e)); }
    setBusy(false);
  };
  const taken = done && carriedWords(done.carried);
  return <Modal title={`Préparer ${year.label}`} subtitle={`À partir des réglages de ${before.label}.`} onClose={onClose}
    footer={done ? <Button variant="primary" onClick={onClose}>Terminer</Button>
      : <><Button variant="quiet" onClick={onClose}>Plus tard</Button><Button variant="primary" disabled={busy || !words?.length || asked.some(q => !said[q.kind])} onClick={() => void go()}>{busy ? 'Reprise en cours…' : 'Reprendre ces réglages'}</Button></>}>
    {error && <p className="error" role="alert">{error}</p>}
    {done ? <>
      <p className="sw-ok" role="status">{taken!.length ? `${year.label} est préparée : ${taken!.join(', ')}.` : 'Tout était déjà repris : rien n’a été ajouté en double.'}</p>
      <section className="ny-left"><h4>Ce qui reste à faire</h4><ol>{done.left.map(k => <li key={k}>{LEFT[k]?.(year.label, before.label)}</li>)}</ol></section>
    </> : !found ? !error && <p role="status">Lecture des réglages de {before.label}…</p>
      : !words!.length ? <p>{before.label} n’a encore aucun réglage à reprendre.</p> : <>
      <div className="sw-preview"><b>Ce qui sera repris</b><ul>{words!.map(w => <li key={w}>{w}</li>)}</ul></div>
      <p className="sw-hint">Les élèves, les paiements et les cotes restent dans {before.label}. Ce que {year.label} a déjà n’est pas changé.</p>
      {asked.map(q => <fieldset key={q.kind} className="ny-prices"><legend>{q.title(year.label)}</legend>
        {q.answers.map(([v, name, what]) =>
          <label key={name} className={said[q.kind] === v ? 'on' : ''}><input type="radio" name={`ny-${q.kind}`} checked={said[q.kind] === v} onChange={() => setSaid(x => ({...x, [q.kind]: v}))}/><span><b>{name}</b><small>{what}</small></span></label>)}
      </fieldset>)}
    </>}
  </Modal>;
}
