// Confirmation de paiement (propriétaire, 30/11/2026 : « fais-le de manière très professionnelle, d'excellents patterns »).
// Modèle des caisses professionnelles (Square, Shopify POS, M-Pesa) : un récapitulatif monte du bas — qui, quoi, combien,
// comment —, le mode se change d'un toucher, en espèces la caissière tape ce que le parent donne et l'écran affiche en
// grand la monnaie à rendre ; Mobile Money / banque demandent la référence ici. Rien n'est enregistré avant « Confirmer ».
// Clavier : Entrée confirme, Échap annule (ordinateur : recherche → Entrée → Entrée → Entrée).
import React, {useEffect, useMemo, useRef, useState} from 'react';
import {NavGlyph} from './platform/nav_icons';
import './checkout_confirm.css';

export type ConfirmLine = {label: string; detail?: string; amount: number};
export type ConfirmRequest = {
  who: string; whoDetail?: string; lines: ConfirmLine[]; amount: number; currency: string;
  /** Part above what is owed, kept as an advance (fonds anticipé). */ advance?: number;
  modes: string[]; mode: string; reference: string; busy?: boolean;
};
const MODE_LABEL: Record<string, string> = {CASH: 'Espèces', MOBILE_MONEY: 'Mobile Money', BANQUE: 'Banque', AUTRE: 'Autre'};
const MODE_ICON: Record<string, string> = {CASH: 'finance', MOBILE_MONEY: 'phone', BANQUE: 'school', AUTRE: 'more'};
export const fmt = (v: number, cur: string) => `${new Intl.NumberFormat('fr-FR', {maximumFractionDigits: cur === 'USD' ? 2 : 0}).format(v || 0)} ${cur === 'CDF' ? 'FC' : cur}`;
const num = (s: string) => Number(String(s).replace(/\s/g, '').replace(',', '.')) || 0;

/** Pure rule (tested): what the cashier gives back, and whether the payment can be confirmed. */
export function tenderState(amount: number, mode: string, tendered: string, reference: string) {
  const cash = mode === 'CASH';
  const given = cash ? (tendered.trim() === '' ? amount : num(tendered)) : amount;
  const change = cash ? Math.max(0, Math.round((given - amount) * 100) / 100) : 0;
  const short = cash && given < amount;
  const needsRef = !cash && !reference.trim();
  return {given, change, short, needsRef, ok: amount > 0 && !short && !needsRef};
}

export function PaymentConfirmSheet({req, onConfirm, onCancel}: {req: ConfirmRequest; onConfirm: (mode: string, reference: string) => void; onCancel: () => void}) {
  const [mode, setMode] = useState(req.mode);
  const [reference, setReference] = useState(req.reference);
  const [tendered, setTendered] = useState('');
  const st = useMemo(() => tenderState(req.amount, mode, tendered, reference), [req.amount, mode, tendered, reference]);
  const first = useRef<HTMLInputElement | null>(null);
  const confirmBtn = useRef<HTMLButtonElement | null>(null);
  useEffect(() => { const t = window.setTimeout(() => (first.current ?? confirmBtn.current)?.focus(), 60); return () => window.clearTimeout(t); }, [mode]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); onCancel(); } };
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k);
  }, [onCancel]);
  const submit = (e?: React.FormEvent) => { e?.preventDefault(); if (st.ok && !req.busy) onConfirm(mode, reference.trim()); };
  const cur = req.currency;
  return <div className="pcBackdrop" onMouseDown={e => { if (e.target === e.currentTarget && !req.busy) onCancel(); }}>
    <form className="pcSheet" role="dialog" aria-modal="true" aria-labelledby="pc-title" onSubmit={submit}>
      <div className="pcHandle" aria-hidden="true"/>
      <header className="pcHead">
        <div><span className="pcEyebrow">Confirmer le paiement</span><h3 id="pc-title">{req.who}</h3>{req.whoDetail && <small>{req.whoDetail}</small>}</div>
        <button type="button" className="pcClose" onClick={onCancel} disabled={req.busy} aria-label="Annuler, ne rien encaisser"><NavGlyph g="close" size={20}/></button>
      </header>
      <ul className="pcLines" aria-label="Ce qui est payé">{req.lines.map((l, i) => <li key={i}><span>{l.label}{l.detail && <small>{l.detail}</small>}</span><b>{fmt(l.amount, cur)}</b></li>)}
        {!!req.advance && req.advance > 0 && <li className="pcAdvance"><span>Avance (fonds anticipé)<small>au-delà de ce qui est dû</small></span><b>{fmt(req.advance, cur)}</b></li>}
      </ul>
      <div className="pcTotal"><span>À encaisser</span><strong>{fmt(req.amount, cur)}</strong></div>
      {req.modes.length > 1 && <fieldset className="pcModes"><legend>Mode de paiement</legend>
        <div role="radiogroup">{req.modes.map(m => <button type="button" role="radio" aria-checked={mode === m} key={m} className={mode === m ? 'on' : ''} onClick={() => setMode(m)} disabled={req.busy}>
          <NavGlyph g={MODE_ICON[m] ?? 'finance'} size={18}/>{MODE_LABEL[m] ?? m}</button>)}</div></fieldset>}
      {mode === 'CASH' ? <div className="pcTender">
        <label htmlFor="pc-given">Montant reçu du parent</label>
        <div className="pcTenderRow"><input id="pc-given" ref={first} inputMode="decimal" autoComplete="off" placeholder={String(req.amount)} value={tendered}
          onChange={e => setTendered(e.target.value.replace(/[^0-9.,\s]/g, ''))} aria-describedby="pc-change"/><b>{cur === 'CDF' ? 'FC' : cur}</b></div>
        <div className="pcQuick" aria-label="Montants rapides">{quickNotes(req.amount, cur).map(v => <button type="button" key={v} onClick={() => setTendered(String(v))}>{fmt(v, cur)}</button>)}</div>
        <p id="pc-change" className={`pcChange${st.short ? ' short' : st.change > 0 ? ' give' : ''}`} aria-live="polite">
          {st.short ? <>Il manque <b>{fmt(req.amount - st.given, cur)}</b></> : st.change > 0 ? <>Rendre <b>{fmt(st.change, cur)}</b></> : <>Montant exact · rien à rendre</>}</p>
      </div> : <div className="pcTender">
        <label htmlFor="pc-ref">Référence de la transaction {MODE_LABEL[mode] ?? mode}</label>
        <input id="pc-ref" ref={first} autoComplete="off" maxLength={80} value={reference} onChange={e => setReference(e.target.value)} placeholder="Ex. MP2611301234" aria-invalid={st.needsRef}/>
        <p className="pcHint">Obligatoire : elle figure sur le reçu et permet le contrôle du soir.</p>
      </div>}
      <footer className="pcFoot">
        <button type="button" className="pcCancel" onClick={onCancel} disabled={req.busy}>Annuler</button>
        <button type="submit" ref={confirmBtn} className="pcConfirm" disabled={!st.ok || req.busy}>{req.busy ? 'Enregistrement…' : <>Confirmer · {fmt(req.amount, cur)}</>}</button>
      </footer>
    </form>
  </div>;
}

/** Notes the parent usually hands over, just above the amount (CDF: 5 000 / 10 000 / 20 000 notes; USD: 1/5/10/20/50/100). */
export function quickNotes(amount: number, cur: string): number[] {
  const steps = cur === 'USD' ? [5, 10, 20, 50, 100] : [5000, 10000, 20000, 50000, 100000];
  const out = new Set<number>([amount]);
  for (const s of steps) { const v = Math.ceil(amount / s) * s; if (v > amount) out.add(v); if (out.size >= 4) break; }
  return [...out].sort((a, b) => a - b).slice(0, 4);
}
