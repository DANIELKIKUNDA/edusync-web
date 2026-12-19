// « Retenues du mois » (owner, 2026-12-19): the agents' children pay through the salary. One screen, one month, every child
// already ticked; the manager only unticks an exception, then confirms once. Never a cash entry, never a receipt.
import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {explainHttpError, friendlyError} from './platform/errors';
import {confirmAction} from './platform/dialogs';
import {formatMoney} from './platform/format';
import {OnlineActionButton} from './platform/online_action';
import {useLive} from './platform/live';
import './payroll_month.css';

const API = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';
export type MonthItem = {staff_id: string; staff_name: string; employee_no: string; student_id: string; student_name: string; matricule?: string; class_label: string;
  charge_id: string; label: string; currency: string; balance: string; deducted: string; earlier: string[]};
export type MonthSheet = {month: number | null; months: {order: number; label: string; open: number; deducted: number; started: boolean; advance: boolean}[]; items: MonthItem[];
  children: number; family_payers: number};
type Done = {month_label: string; children: number; settlement_ids: string[]; currency_totals: Record<string, string>};

async function call<T>(token: string, path: string, body?: unknown, key?: string): Promise<T> {
  const r = await fetch(`${API}${path}`, {method: body ? 'POST' : 'GET', headers: {Authorization: `Bearer ${token}`, ...(body ? {'Content-Type': 'application/json', 'Idempotency-Key': key!} : {})},
    body: body ? JSON.stringify(body) : undefined});
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(explainHttpError(r.status, data));
  return data as T;
}
/** « 12 500,50 » → hundredths; null when it is not an amount. */
export function toCents(v: string): number | null {
  const t = v.replace(/[\s\u00a0\u202f]/g, '').replace(',', '.');
  return /^\d{1,14}(\.\d{1,2})?$/.test(t) ? Math.round(Number(t) * 100) : null;
}
const sumBy = (rows: {currency: string; cents: number}[]) => { const t: Record<string, number> = {}; rows.forEach(r => { t[r.currency] = (t[r.currency] ?? 0) + r.cents; }); return t; };
const moneyText = (t: Record<string, number>) => Object.entries(t).map(([c, v]) => formatMoney((v / 100).toFixed(2), c)).join(' + ') || '0';
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n > 1 ? many : one}`;

export function PayrollMonth({token, can, onOpenStaff}: {token: string; can: (p: string) => boolean; onOpenStaff?: (id: string) => void}) {
  const [sheet, setSheet] = useState<MonthSheet | null>(null); const [error, setError] = useState(''); const [loadError, setLoadError] = useState(''); const [busy, setBusy] = useState(false);
  const [off, setOff] = useState<Set<string>>(new Set()); const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [editing, setEditing] = useState<string | null>(null); const [done, setDone] = useState<Done | null>(null);
  const month = useRef<number | null>(null); const asked = useRef(0); const key = useRef({body: '', id: ''});
  const load = useCallback(async (m: number | null = month.current) => {
    const n = ++asked.current;
    try {
      const s = await call<MonthSheet>(token, `/personnel/payroll-deductions/sheet${m ? `?month=${m}` : ''}`);
      if (n !== asked.current) return;
      month.current = s.month; setSheet(s); setLoadError('');   // a refused confirmation stays on screen while the list refreshes
    } catch (e) { if (n === asked.current) setLoadError(friendlyError(e)); }
  }, [token]);
  useEffect(() => { void load(); }, [load]);
  useLive(['personnel', 'finance'], () => void load());
  const strip = useRef<HTMLDivElement>(null);   // in June the chosen month is far to the right on a phone
  useEffect(() => { const on = strip.current?.querySelector<HTMLElement>('[aria-pressed=true]'); if (on && strip.current) strip.current.scrollLeft = on.offsetLeft - strip.current.offsetLeft - 60; }, [sheet?.month]);
  function pick(m: number) { month.current = m; setOff(new Set()); setAmounts({}); setEditing(null); setDone(null); setError(''); void load(m); }

  const due = useMemo(() => (sheet?.items ?? []).filter(i => Number(i.balance) > 0), [sheet]);
  const settled = useMemo(() => (sheet?.items ?? []).filter(i => Number(i.balance) <= 0), [sheet]);
  const agents = useMemo(() => { const g = new Map<string, MonthItem[]>(); due.forEach(i => g.set(i.staff_id, [...(g.get(i.staff_id) ?? []), i])); return [...g.values()]; }, [due]);
  const valueOf = (i: MonthItem) => amounts[i.charge_id] ?? String(Number(i.balance));
  const problem = (i: MonthItem) => { const c = toCents(valueOf(i)); return c === null || c <= 0 ? 'Écrivez un montant' : c > Math.round(Number(i.balance) * 100) ? `Maximum ${formatMoney(i.balance, i.currency)}` : ''; };
  const chosen = due.filter(i => !off.has(i.charge_id)); const invalid = chosen.filter(i => problem(i));
  const totals = moneyText(sumBy(chosen.map(i => ({currency: i.currency, cents: toCents(valueOf(i)) ?? 0}))));
  const kids = new Set(chosen.map(i => i.student_id)).size; const current = sheet?.months.find(m => m.order === sheet.month);
  const mayConfirm = can('personnel.payroll_deduction.confirm');
  const toggle = (ids: string[], on: boolean) => setOff(o => { const n = new Set(o); ids.forEach(id => on ? n.delete(id) : n.add(id)); return n; });

  async function confirm() {
    if (!sheet?.month || !current || !chosen.length || invalid.length) return;
    const left = new Set(due.map(i => i.student_id)).size - kids;
    if (!await confirmAction({title: `Confirmer les retenues de ${current.label} ?`, confirmLabel: 'Oui, confirmer',
      message: `${plural(kids, 'enfant')} · ${totals}. Confirmez seulement si cet argent a vraiment été retenu sur les salaires.${left ? ` ${plural(left, 'enfant')} ne ser${left > 1 ? 'ont' : 'a'} pas touché${left > 1 ? 's' : ''}.` : ''}`})) return;
    const body = {month: sheet.month, items: chosen.map(i => ({charge_id: i.charge_id, amount: (toCents(valueOf(i))! / 100).toFixed(2)}))};
    const text = JSON.stringify(body); if (key.current.body !== text) key.current = {body: text, id: crypto.randomUUID()};   // a retry after a cut never deducts twice
    setBusy(true); setError('');
    try { const r = await call<Done>(token, '/personnel/payroll-deductions/month', body, key.current.id); key.current = {body: '', id: ''}; setDone(r); setOff(new Set()); setAmounts({}); setEditing(null); await load(); }
    catch (e) { setError(friendlyError(e)); await load(); } finally { setBusy(false); }
  }
  async function undo() {
    if (!done || !await confirmAction({title: 'Annuler ces retenues ?', message: `${plural(done.children, 'enfant')} redeviendr${done.children > 1 ? 'ont' : 'a'} « à payer » pour ${done.month_label}.`, confirmLabel: 'Oui, annuler', danger: true})) return;
    setBusy(true); setError('');
    try { await call(token, '/personnel/payroll-deductions/cancel-month', {settlement_ids: done.settlement_ids, reason: `Retenues de ${done.month_label} annulées juste après confirmation`}, crypto.randomUUID()); setDone(null); await load(); }
    catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }

  if (!sheet) return loadError ? <div className="error" role="alert">{loadError} <button type="button" className="ghost" onClick={() => void load()}>Réessayer</button></div> : <div className="pm-card pm-wait" role="status">Chargement des enfants…</div>;
  return <section className="pm" aria-label="Retenues du mois">
    <div className="pm-card pm-head"><h3>Retenues du mois</h3>
      <p>Les enfants dont l’école retient les frais sur le salaire de leur parent. Après la paie, vérifiez la liste puis confirmez une seule fois.</p>
      {sheet.months.length > 0 && <div className="pm-months" ref={strip} role="group" aria-label="Mois à retenir">{sheet.months.map(m => <button type="button" key={m.order} aria-pressed={m.order === sheet.month} disabled={!m.started || busy} onClick={() => pick(m.order)}>
        <b>{m.label}</b><small>{!m.started ? 'à venir' : m.open ? `${m.open} à faire` : 'terminé ✓'}</small></button>)}</div>}</div>
    {(error || loadError) && <div className="error" role="alert">{error || loadError}</div>}
    {done && <div className="pm-card pm-done" role="status"><div><b>✓ {plural(done.children, 'enfant')} en ordre pour {done.month_label}</b>
      <small>{moneyText(Object.fromEntries(Object.entries(done.currency_totals).map(([c, v]) => [c, Math.round(Number(v) * 100)])))} retenus sur les salaires. La caisse n’a pas changé.</small></div>
      {can('personnel.payroll_deduction.cancel') && <OnlineActionButton type="button" className="pm-btn" disabled={busy} onClick={() => void undo()}>Annuler</OnlineActionButton>}</div>}
    {current?.advance && due.length > 0 && <p className="pm-note">{current.label} se paie d’avance, à l’inscription. Ne confirmez que s’il a vraiment été retenu sur le salaire.</p>}

    {!sheet.children ? <div className="pm-card pm-empty"><b>Aucun enfant en retenue sur salaire</b><p>Ouvrez la fiche d’un agent, onglet « Enfants », puis touchez « Retenir sur le salaire ».</p></div>
      : !due.length ? (!done && <div className="pm-card pm-empty"><b>{current ? `${current.label} est terminé` : 'Aucun mois à retenir'}</b><p>Il ne reste rien à retenir.</p></div>)
      : <>
        <div className="pm-list">{agents.map(rows => { const ids = rows.map(r => r.charge_id); const on = ids.filter(id => !off.has(id)).length;
          return <article className="pm-card pm-agent" key={rows[0].staff_id}>
            <div className="pm-agent-head"><div>{onOpenStaff ? <button type="button" className="pm-link" onClick={() => onOpenStaff(rows[0].staff_id)}>{rows[0].staff_name}</button> : <b>{rows[0].staff_name}</b>}<small>{rows[0].employee_no}</small></div>
              {ids.length > 1 && mayConfirm && <button type="button" className="pm-link" onClick={() => toggle(ids, on < ids.length)}>{on < ids.length ? 'Tout cocher' : 'Tout décocher'}</button>}</div>
            {rows.map(i => { const isOn = !off.has(i.charge_id); const bad = isOn ? problem(i) : '';
              return <div className={`pm-row ${isOn ? '' : 'off'}`} key={i.charge_id}>
                <label><input type="checkbox" checked={isOn} disabled={!mayConfirm || busy} onChange={e => toggle([i.charge_id], e.target.checked)} aria-label={`Retenir ${i.label} de ${i.student_name}`}/>
                  <span><b>{i.student_name}</b><small>{i.class_label} · {i.label}{i.earlier.length ? <em> · doit aussi {i.earlier.join(', ')}</em> : null}</small></span></label>
                {editing === i.charge_id && isOn ? <span className="pm-edit"><input autoFocus inputMode="decimal" value={valueOf(i)} aria-label={`Montant retenu pour ${i.student_name}`} aria-invalid={!!bad} onChange={e => setAmounts(a => ({...a, [i.charge_id]: e.target.value}))}/><small>{bad || `sur ${formatMoney(i.balance, i.currency)}`}</small></span>
                  : <span className="pm-amount"><b>{formatMoney((toCents(valueOf(i)) ?? 0) / 100 + '', i.currency)}</b>{isOn && mayConfirm && <button type="button" className="pm-link" onClick={() => setEditing(i.charge_id)} aria-label={`Changer le montant de ${i.student_name}`}>Changer</button>}</span>}
              </div>; })}
          </article>; })}</div>
        {mayConfirm ? <div className="pm-bar"><div><b>{plural(kids, 'enfant')} · {totals}</b><small>{invalid.length ? `Corrigez ${plural(invalid.length, 'montant')}` : 'Hors caisse, sans reçu'}</small></div>
          <OnlineActionButton type="button" className="pm-btn pm-main" disabled={busy || !chosen.length || invalid.length > 0} onClick={() => void confirm()}>{busy ? 'Enregistrement…' : `Confirmer ${current?.label ?? ''}`}</OnlineActionButton></div>
          : <p className="pm-note">Vous pouvez lire cette liste. La confirmation appartient au gestionnaire.</p>}
      </>}
    {settled.length > 0 && <details className="pm-card pm-settled"><summary>{plural(new Set(settled.map(i => i.student_id)).size, 'enfant')} déjà en ordre pour {current?.label}</summary>
      <ul>{settled.map(i => <li key={i.charge_id}><span><b>{i.student_name}</b><small>{i.class_label} · {i.staff_name}</small></span><small>{Number(i.deducted) > 0 ? `Retenu ${formatMoney(i.deducted, i.currency)}` : 'Déjà payé ou exonéré'}</small></li>)}</ul></details>}
    {sheet.family_payers > 0 && <p className="pm-foot">{plural(sheet.family_payers, 'autre enfant d’agent', 'autres enfants d’agents')} {sheet.family_payers > 1 ? 'paient' : 'paie'} à la caisse et n’{sheet.family_payers > 1 ? 'apparaissent' : 'apparaît'} pas ici.</p>}
  </section>;
}
