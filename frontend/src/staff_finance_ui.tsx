import {explainHttpError} from './platform/errors';
import {hasFinance} from './finance_module';
// N3-F — staff children finance copied from the Desktop golden master (app/db/staff_finance.py): finance mode, open
// charges, payroll deduction confirmed as a NON-CASH settlement (no payment, no receipt, no cash operation), cancellation
// with a reason. Superior authority: GESTIONNAIRE (owner decision 2026-10-15).
import React, {useEffect, useState} from 'react';
import {toast} from 'sonner';
import {friendlyError} from './platform/errors';
import {promptText} from './platform/dialogs';
import {formatMoney} from './platform/format';
import './payroll_month.css';

const API = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';  // same base as api.ts
const auth = (token: string) => ({'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json'});
// Server refusals go through the shared explainer (translated, remembered by friendlyError) — 2026-10-25.
async function detail(r: Response, fallback: string) { let body: unknown = null; try { body = await r.json(); } catch { /* non JSON */ } return r.status ? explainHttpError(r.status, body) : fallback; }
async function get<T>(token: string, path: string, fallback: string): Promise<T> { const r = await fetch(`${API}${path}`, {headers: auth(token)}); if (!r.ok) throw new Error(await detail(r, fallback)); return r.json(); }
async function send<T>(token: string, method: string, path: string, body: unknown, fallback: string): Promise<T> {
  const r = await fetch(`${API}${path}`, {method, headers: {...auth(token), 'Idempotency-Key': crypto.randomUUID()}, body: JSON.stringify(body)});
  if (!r.ok) throw new Error(await detail(r, fallback)); return r.json();
}
type Child = {link_id: string; student_id: string; matricule?: string; last_name: string; middle_name?: string; first_name?: string; finance_mode: 'PAYROLL_DEDUCTION' | 'SCHOOL_PAYMENT';
  enrollment_id: string | null; in_order: boolean; totals: Record<string, {expected: string; settled: string; payroll_deducted: string; balance: string}>;
  settlements: {id: string; amount: string; currency: string; period_label?: string | null; reference?: string | null; charge_label: string; cancelled: boolean}[]};
type OpenCharge = {charge_id: string; label: string; currency: string; balance: string};
const money = (v: string | number, c: string) => formatMoney(String(v), c);

export function StaffChildrenFinance({token, staffId, can}: {token: string; staffId: string; can: (p: string) => boolean}) {
  const [items, setItems] = useState<Child[] | null>(null); const [error, setError] = useState(''); const [open, setOpen] = useState<Child | null>(null);
  async function load() { try { setItems((await get<{items: Child[]}>(token, `/personnel/${staffId}/children/finance`, 'Enfants indisponibles')).items); setError(''); } catch (e) { setError(friendlyError(e)); } }
  useEffect(() => { void load(); }, [token, staffId]);
  async function setMode(c: Child, mode: 'PAYROLL' | 'FAMILY') {
    try { await send(token, 'PUT', `/personnel/children/${c.link_id}/finance-mode`, {responsibility_mode: mode}, 'Mode refusé'); toast.success(mode === 'PAYROLL' ? 'Frais retenus sur le salaire' : 'Frais payés à la caisse'); await load(); }
    catch (e) { setError(friendlyError(e)); }
  }
  async function cancel(id: string) {
    const reason = await promptText({title: 'Annuler cette retenue', label: 'Motif d’annulation (obligatoire)', required: true, minLength: 3, confirmLabel: 'Annuler la retenue'});
    if (!reason) return;
    try { await send(token, 'POST', `/personnel/payroll-deductions/${id}/cancel`, {reason}, 'Annulation refusée'); toast.success('Retenue annulée ; le frais redevient dû'); await load(); }
    catch (e) { setError(friendlyError(e)); }
  }
  if (!items) return error ? <div className="error" role="alert">{error}</div> : null;
  if (!items.length) return <div className="personEmpty"><b>Aucun enfant lié</b><small>Le lien doit rester explicite ; il n’est jamais déduit d’un nom de responsable.</small></div>;
  // Without the finance module: who the children are, and nothing about money.
  if (!hasFinance()) return <div className="staffChildren">{items.map(c => <article key={c.link_id} className="sc-card"><div className="sc-head"><div>
    <b>{[c.last_name, c.middle_name, c.first_name].filter(Boolean).join(' ')}</b><small>{c.matricule}</small></div></div></article>)}</div>;
  return <div className="staffChildren">
    {error && <div className="error" role="alert">{error}</div>}
    {items.map(c => { const payroll = c.finance_mode === 'PAYROLL_DEDUCTION'; return <article key={c.link_id} className="sc-card">
      <div className="sc-head"><div><b>{[c.last_name, c.middle_name, c.first_name].filter(Boolean).join(' ')}</b><small>{c.matricule} · {payroll ? 'Frais retenus sur le salaire' : 'Frais payés à la caisse'}</small></div>
        <span className={`sc-state ${c.in_order ? 'ok' : ''}`}>{c.in_order ? 'En ordre' : 'Reste à payer'}</span></div>
      {Object.entries(c.totals).map(([cur, t]) => <dl className="sc-facts" key={cur}>{([['À payer', t.expected], ['Déjà réglé', t.settled], ['Dont sur salaire', t.payroll_deducted], ['Reste', t.balance]] as const).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{money(v, cur)}</dd></div>)}</dl>)}
      {c.settlements.length > 0 && <ul className="sc-list" aria-label="Retenues déjà confirmées">{c.settlements.map(s => <li key={s.id} className={s.cancelled ? 'off' : ''}><span><b>{s.charge_label}</b><small>{[s.cancelled ? 'Retenue annulée' : 'Retenu sur le salaire', s.period_label && s.period_label !== s.charge_label ? `paie de ${s.period_label}` : '', s.reference].filter(Boolean).join(' · ')}</small></span>
        <span className="sc-end"><b>{money(s.amount, s.currency)}</b>{!s.cancelled && can('personnel.payroll_deduction.cancel') && <button type="button" className="pm-link" aria-label={`Annuler la retenue de ${s.charge_label}`} onClick={() => void cancel(s.id)}>Annuler</button>}</span></li>)}</ul>}
      {open?.link_id === c.link_id ? <DeductionForm token={token} staffId={staffId} child={c} onClose={() => setOpen(null)} onDone={async () => { setOpen(null); await load(); }}/>
        : <div className="sc-actions">{payroll && c.enrollment_id && !c.in_order && can('personnel.payroll_deduction.confirm') && <button type="button" className="pm-btn pm-main" onClick={() => setOpen(c)}>Confirmer une retenue</button>}
          {can('personnel.staff_children.finance_mode') && <button type="button" className="pm-btn" onClick={() => void setMode(c, payroll ? 'FAMILY' : 'PAYROLL')}>{payroll ? 'Faire payer à la caisse' : 'Retenir sur le salaire'}</button>}</div>}
    </article>; })}
  </div>;
}

function DeductionForm({token, staffId, child, onClose, onDone}: {token: string; staffId: string; child: Child; onClose: () => void; onDone: () => Promise<void>}) {
  const [rows, setRows] = useState<OpenCharge[]>([]); const [chosen, setChosen] = useState<Record<string, string>>({}); const [reference, setReference] = useState(''); const [period, setPeriod] = useState('');
  const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  useEffect(() => { get<{items: OpenCharge[]}>(token, `/personnel/${staffId}/children/${child.student_id}/open-charges`, 'Frais indisponibles').then(x => setRows(x.items)).catch(e => setError(friendlyError(e))); }, [token, staffId, child.student_id]);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const allocations = Object.entries(chosen).filter(([, v]) => Number(v.replace(',', '.')) > 0).map(([charge_id, v]) => ({charge_id, amount: v.replace(',', '.')}));
    if (!allocations.length) { setError('Cochez au moins un mois à retenir.'); return; }
    try { setBusy(true); setError(''); await send(token, 'POST', `/personnel/${staffId}/children/${child.student_id}/payroll-deductions`, {allocations, reference: reference.trim() || null, period_label: period.trim() || null}, 'Retenue refusée');
      toast.success('Retenue confirmée (règlement hors caisse, sans reçu)'); await onDone(); }
    catch (err) { setError(friendlyError(err)); } finally { setBusy(false); }
  }
  return <form className="sc-form" onSubmit={submit} noValidate aria-label="Confirmer une retenue">
    {error && <div className="error" role="alert">{error}</div>}
    <fieldset disabled={busy}><legend>Quels mois ont été retenus ?</legend>
      <p>Cochez seulement ce qui a été retenu sur le salaire. Aucune entrée de caisse ni reçu n’est créé.</p>
      <ul className="sc-list sc-pick">{rows.map(r => <li key={r.charge_id}><label><input type="checkbox" checked={r.charge_id in chosen} onChange={e => setChosen(c => { const n = {...c}; if (e.target.checked) n[r.charge_id] = String(Number(r.balance)); else delete n[r.charge_id]; return n; })}/><b>{r.label}</b></label>
        {r.charge_id in chosen ? <input className="sc-amount" aria-label={`Montant retenu pour ${r.label}`} inputMode="decimal" value={chosen[r.charge_id]} onChange={e => setChosen(c => ({...c, [r.charge_id]: e.target.value}))}/> : <span>{money(r.balance, r.currency)}</span>}</li>)}</ul>
      <div className="sc-fields">
        <label>Mois de paie (facultatif)<input value={period} maxLength={80} onChange={e => setPeriod(e.target.value)}/></label>
        <label>Référence de la paie (facultatif)<input value={reference} maxLength={120} onChange={e => setReference(e.target.value)}/></label>
      </div>
      <div className="sc-actions"><button className="pm-btn pm-main" disabled={!Object.keys(chosen).length}>{busy ? 'Enregistrement…' : 'Confirmer la retenue'}</button><button type="button" className="pm-btn" onClick={onClose}>Annuler</button></div>
    </fieldset>
  </form>;
}
