// « Préparer la nouvelle année » (owner, 2026-12-28): the settings of the year before are taken over in one gesture. What is taken
// over is counted before; one single question, the prices; then what is left to do, in the order a school does it.
import React, {useEffect, useState} from 'react';
import {carryOverYear, yearToCarryOver, type AcademicYear, type CarriedKind, type CarriedOver} from './api';
import {friendlyError} from './platform/errors';
import {Button} from './platform/ui';
import {Modal} from './settings_wizards';

const KIND: [CarriedKind, string, string][] = [['CLASSES', 'classe', 'classes'], ['PRICES', 'prix', 'prix'], ['DISCOUNTS', 'réduction', 'réductions'],
  ['ADMISSION', 'condition d’inscription', 'conditions d’inscription'], ['PROGRAMMES', 'programme de cours', 'programmes de cours'], ['CRITERIA', 'règle de délibération', 'règles de délibération']];
/** « 12 classes », « 1 prix »… : only what there is. */
export const carriedWords = (n: Partial<Record<CarriedKind, number>>) => KIND.filter(([k]) => n[k]).map(([k, one, many]) => `${n[k]} ${n[k]! > 1 ? many : one}`);

/** The year whose settings are taken over: the closest one before. */
export const yearBefore = (years: AcademicYear[], y: AcademicYear) =>
  years.filter(o => o.id !== y.id && o.start_date < y.start_date).sort((a, b) => b.start_date.localeCompare(a.start_date))[0];

const LEFT: Record<string, (y: string, before: string) => string> = {
  PRICES: () => 'Vérifier les prix, puis les mettre « Actif » : Paramètres › Tarifs & barèmes.',
  CALENDAR: y => `Ensuite, mettre les dates des périodes et des examens de ${y} : Pédagogie › Calendrier.`,
  TEACHERS: () => 'Puis dire quel enseignant donne chaque cours, et les titulaires : Pédagogie › Enseignants.',
  ACTIVATE: (y, before) => `À la rentrée : clôturer ${before}, puis activer ${y}.`,
};

export function CarryOverYear({token, year, before, onDone, onClose}: {token: string; year: AcademicYear; before: AcademicYear; onDone: () => Promise<void>; onClose: () => void}) {
  const [found, setFound] = useState<Record<CarriedKind, number>>(); const [done, setDone] = useState<CarriedOver>();
  const [same, setSame] = useState<boolean>(); const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  useEffect(() => { yearToCarryOver(token, before.id).then(setFound, e => setError(friendlyError(e))); }, [token, before.id]);
  const words = found && carriedWords(found), ask = !!found?.PRICES;
  const go = async () => {
    setBusy(true); setError('');
    try { setDone(await carryOverYear(token, year.id, before.id, same ? 'SAME' : 'TO_CONFIRM')); await onDone(); }
    catch (e) { setError(friendlyError(e)); }
    setBusy(false);
  };
  const taken = done && carriedWords(done.carried);
  return <Modal title={`Préparer ${year.label}`} subtitle={`À partir des réglages de ${before.label}.`} onClose={onClose}
    footer={done ? <Button variant="primary" onClick={onClose}>Terminer</Button>
      : <><Button variant="quiet" onClick={onClose}>Plus tard</Button><Button variant="primary" disabled={busy || !words?.length || (ask && same === undefined)} onClick={() => void go()}>{busy ? 'Reprise en cours…' : 'Reprendre ces réglages'}</Button></>}>
    {error && <p className="error" role="alert">{error}</p>}
    {done ? <>
      <p className="sw-ok" role="status">{taken!.length ? `${year.label} est préparée : ${taken!.join(', ')}.` : 'Tout était déjà repris : rien n’a été ajouté en double.'}</p>
      <section className="ny-left"><h4>Ce qui reste à faire</h4><ol>{done.left.map(k => <li key={k}>{LEFT[k]?.(year.label, before.label)}</li>)}</ol></section>
    </> : !found ? !error && <p role="status">Lecture des réglages de {before.label}…</p>
      : !words!.length ? <p>{before.label} n’a encore aucun réglage à reprendre.</p> : <>
      <div className="sw-preview"><b>Ce qui sera repris</b><ul>{words!.map(w => <li key={w}>{w}</li>)}</ul></div>
      <p className="sw-hint">Les élèves, les paiements et les cotes restent dans {before.label}. Ce que {year.label} a déjà n’est pas changé.</p>
      {ask && <fieldset className="ny-prices"><legend>Les prix de {year.label}</legend>
        {([[true, 'Les mêmes prix', 'Les mois à payer sont préparés tout de suite.'], [false, 'Les prix vont changer', 'Ils sont repris « en attente ». Rien n’est demandé aux familles avant votre vérification.']] as const).map(([v, name, what]) =>
          <label key={name} className={same === v ? 'on' : ''}><input type="radio" name="ny-prices" checked={same === v} onChange={() => setSame(v)}/><span><b>{name}</b><small>{what}</small></span></label>)}
      </fieldset>}
    </>}
  </Modal>;
}
