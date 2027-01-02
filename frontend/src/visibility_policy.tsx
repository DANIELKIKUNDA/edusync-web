import React, {useEffect, useState} from 'react';
import {toast} from 'sonner';
import {getVisibilityPolicy, putVisibilityPolicy, type VisibilityPolicy} from './api';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {keptToast, wasKept} from './offline/kept';
import {Button, Skeleton} from './platform/ui';
import {useEntryKey} from './platform/entry_key';
import './visibility_policy.css';

/* « Qui voit quoi dans mon école » (owner, 2026-12-12: « chaque école a sa propre politique… tout dépend de l'école »).
   One screen: a ready model in one touch, then one choice per public. The server applies it. */
const TEMPLATE_TEXT: Record<string, [string, string]> = {
  DISCRET: ['Discret', 'Personne ne voit l’argent ; le préfet voit seulement qui est en ordre.'],
  COLLABORATIF: ['Collaboratif', 'Le titulaire voit qui est en ordre dans sa classe ; le préfet voit aussi les mois de retard.'],
  TRANSPARENT: ['Transparent', 'Le titulaire voit les montants dus ; le préfet a toute la finance.'],
};

export function VisibilityPolicyPanel({token}: {token: string}) {
  const [data, setData] = useState<VisibilityPolicy | null>(null); const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  const entry = useEntryKey(token, !!data);
  useEffect(() => { getVisibilityPolicy(token).then(setData).catch(e => setError(friendlyError(e))); }, [entry]);
  async function save(body: {template?: string; levels?: Record<string, number>}) {
    setBusy(true);
    try {
      const out = await putVisibilityPolicy(token, body);
      // robot hors connexion (nuit du 31/12): without network the choice is kept on the device — the server applies it at the
      // return of the network, not « dès maintenant », and the answer is not yet the new policy (the screen keeps what it shows)
      if (wasKept(out)) { keptToast('Réglage « Qui voit quoi »'); return; }
      setData(out); toast.success('Réglage enregistré : il s’applique dès maintenant.');
    }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  if (error) return <div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/><div><b>Réglage indisponible</b><small>{error}</small></div></div>;
  if (!data) return <Skeleton lines={6}/>;
  const current = (code: string) => data.audiences.every(a => a.chosen && a.level === data.templates.find(t => t.code === code)!.levels[a.code]);
  return <div className="vp">
    <p className="vp-intro">Choisissez ce que chacun voit des <b>paiements des élèves</b>. Chacun ne voit que <b>sa classe</b> ou <b>sa section</b>.
      Le serveur applique ce choix : un montant non ouvert n’est jamais envoyé.</p>
    {!data.audiences.some(a => a.chosen) && <p className="vp-note"><NavGlyph g="info" size={16}/>Rien n’est encore choisi : chacun garde les droits de son rôle, comme aujourd’hui.</p>}
    <section aria-label="Modèles prêts" className="vp-templates">
      {data.templates.map(t => <button key={t.code} type="button" className={current(t.code) ? 'on' : ''} disabled={busy || !data.can_manage}
        onClick={() => void save({template: t.code})}><b>{TEMPLATE_TEXT[t.code]?.[0] ?? t.code}</b><small>{TEMPLATE_TEXT[t.code]?.[1]}</small>
        {current(t.code) && <span className="vp-badge"><NavGlyph g="check" size={14}/>Choisi</span>}</button>)}
    </section>
    <h4 className="vp-h">Ou réglez chaque public</h4>
    <ul className="vp-list">{data.audiences.map(a => <li key={a.code}>
      <div><b>{a.label}</b><small>{a.code === 'TITULAIRE' ? 'Sa classe' : a.code === 'ENSEIGNANT' ? 'Les classes où il enseigne' : 'Sa section'}{!a.chosen ? ' · pas encore choisi' : ''}</small></div>
      <select aria-label={`Ce que voit : ${a.label}`} value={a.level} disabled={busy || !data.can_manage}
        onChange={e => void save({levels: {[a.code]: Number(e.target.value)}})}>
        {data.levels.filter(l => l.level <= a.max).map(l => <option key={l.level} value={l.level}>{l.label}</option>)}
      </select></li>)}</ul>
    <p className="vp-foot">« Finance complète » = les droits financiers de son rôle, réglables dans Accès & rôles. Chaque changement est gardé dans l’historique.</p>
  </div>;
}
