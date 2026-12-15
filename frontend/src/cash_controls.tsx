import {CashMovementDetails} from './cash_movement_details';
// N3-B — cash-desk integrity copied from the Desktop golden master (app/db/operations.py: record_expense, reverse_payment,
// close_cash_day, reopen_cash_day, daily_financial_report; app/services/documents.py: cash journal and daily report PDFs).
// Web transposition (owner decision 2026-10-15): individual sessions stay; the school's day is closed globally by the
// superior authority (GESTIONNAIRE); a cashier corrects only his own payment while his session is open.
import {previewPdf} from './document_io';
import React, {useEffect, useState} from 'react';
import {createPortal} from 'react-dom';
import {toast} from 'sonner';
import {cashDayPdf, cashExpense, cashExpenseSources, type ExpenseSource, closeSchoolCashDay, reopenSchoolCashDay, reversePayment, schoolCashDay, type SchoolCashDay,
  checkoutBalance, checkoutSearch, reassignPayment, type CheckoutCharge, type CheckoutPerson} from './api';
import {friendlyError} from './platform/errors';
import {confirmAction, promptText} from './platform/dialogs';
import {formatMoney} from './platform/format';
import {useLive} from './platform/live';
import {schoolCurrency} from './school_currency';

const money = (v: string | number, c: string) => formatMoney(String(v), c);

export function CashExpenseForm({token, onDone}: {token: string; onDone: () => Promise<void> | void}) {
  const [category, setCategory] = useState(''); const [amount, setAmount] = useState(''); const [currency, setCurrency] = useState<'CDF' | 'USD'>(schoolCurrency);
  const [reason, setReason] = useState(''); const [reference, setReference] = useState(''); const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  const [sources, setSources] = useState<ExpenseSource[]>([]); const [source, setSource] = useState('');
  useEffect(() => { cashExpenseSources(token).then(setSources).catch(() => setSources([])); }, [token]);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!category.trim() || reason.trim().length < 3) { setError('Catégorie et motif de dépense obligatoires (motif : 3 caractères au moins).'); return; }
    if (!/^\d+([.,]\d{1,2})?$/.test(amount.trim()) || Number(amount.replace(',', '.')) <= 0) { setError('Montant en chiffres, supérieur à zéro.'); return; }
    const from = sources.find(x => x.id === source)?.label;
    if (!await confirmAction({title: 'Enregistrer cette dépense ?', message: `${money(amount.replace(',', '.'), currency)} sortiront de votre caisse${from ? `, pris dans « ${from} »` : ''}. Une dépense enregistrée ne se supprime pas.`, confirmLabel: 'Enregistrer'})) return;
    try {
      setBusy(true); setError('');
      const res: any = await cashExpense(token, {category: category.trim(), amount: amount.replace(',', '.'), currency, reason: reason.trim(), reference: reference.trim() || null, fee_type_id: source || null});
      toast.success(res?.offline_queued ? 'Hors connexion : dépense enregistrée sur cet appareil, envoyée automatiquement' : 'Dépense enregistrée'); setCategory(''); setAmount(''); setReason(''); setReference(''); setSource(''); await onDone();
    } catch (err) { setError(friendlyError(err)); } finally { setBusy(false); }
  }
  return <form className="cashExpenseBox compact" onSubmit={submit} noValidate>
    <b>Dépense de caisse</b>
    {error && <div className="error" role="alert">{error}</div>}
    <div className="cashExpenseGrid">
      <label>Catégorie<input value={category} maxLength={80} onChange={e => setCategory(e.target.value)} placeholder="Fournitures, transport…"/></label>
      <label>Montant<input inputMode="decimal" value={amount} onChange={e => setAmount(e.target.value)}/></label>
      <label>Devise<select value={currency} onChange={e => setCurrency(e.target.value as 'CDF' | 'USD')}><option value="CDF">FC</option><option value="USD">USD</option></select></label>
      <label>Pris dans les frais de<select value={source} onChange={e => setSource(e.target.value)}><option value="">Non précisé</option>
        {sources.map(x => <option key={x.id} value={x.id}>{x.label}</option>)}</select></label>
      <label>Motif<input value={reason} maxLength={500} onChange={e => setReason(e.target.value)}/></label>
      <label>Référence (facultatif)<input value={reference} maxLength={80} onChange={e => setReference(e.target.value)}/></label>
    </div>
    <button className="softBtn" disabled={busy}>{busy ? 'Enregistrement…' : 'Enregistrer la dépense'}</button>
  </form>;
}

/** Counter-operation of a payment: append-only, type and reason required (Desktop reverse_payment). */
export function useReversal(token: string, onDone: () => Promise<void> | void, only?: 'REAFFECTATION'): [(paymentId: string, reference: string) => void, React.ReactNode] {
  const [target, setTarget] = useState<{id: string; ref: string} | null>(null);
  const [kind, setKind] = useState<'ANNULATION' | 'REMBOURSEMENT' | 'REAFFECTATION'>('ANNULATION');
  // 12/12/2026: « Mauvais élève » — the payment moves to the right pupil, same date and cash desk (the day's totals do not move)
  const [q, setQ] = useState(''); const [found, setFound] = useState<CheckoutPerson[]>([]); const [pupil, setPupil] = useState<CheckoutPerson | null>(null);
  const [charges, setCharges] = useState<CheckoutCharge[]>([]); const [picked, setPicked] = useState<string[]>([]); const [reason, setReason] = useState(''); const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  async function submit() {
    if (!target) return;
    if (kind === 'REAFFECTATION') {
      if (!pupil || !picked.length) { setError('Choisissez le bon élève et les frais que ce paiement règle.'); return; }
      if (reason.trim().length < 5) { setError('Écrivez le motif en quelques mots.'); return; }
      try { setBusy(true); setError(''); const out = await reassignPayment(token, target.id, {to_enrollment_id: pupil.enrollment_id, charge_ids: picked, reason: reason.trim()});
        toast.success(`Corrigé : nouveau reçu ${out.new_receipt} pour ${pupil.last_name} ${pupil.first_name}, daté du ${new Date(out.business_date).toLocaleDateString('fr-FR')}. Les totaux de cette journée ne changent pas.`);
        setTarget(null); await onDone(); }
      catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
      return;
    }
    if (reason.trim().length < 3) { setError('Le motif est obligatoire (3 caractères au moins).'); return; }
    try { setBusy(true); setError(''); const out = await reversePayment(token, target.id, {reversal_type: kind, reason: reason.trim()});
      // Owner 2026-12-06: without network the counter-operation is PREPARED on this device and executed by the server on return.
      if (out?.offline_queued) toast.info(kind === 'REMBOURSEMENT' ? 'Remboursement préparé sur cet appareil' : 'Annulation préparée sur cet appareil', {description: 'Elle sera exécutée au retour du réseau ; le serveur vérifie vos droits et le reçu.'});
      else toast.success(kind === 'REMBOURSEMENT' ? 'Remboursement enregistré' : 'Annulation enregistrée'); setTarget(null); await onDone(); }
    catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }
  const node = target ? createPortal(<div className="es-modal-backdrop" onMouseDown={e => e.currentTarget === e.target && setTarget(null)}>
    <div className="es-modal" role="dialog" aria-modal="true" aria-label={`Contre-opération sur le reçu ${target.ref}`}>
      <div className="es-modal-head"><div><h2>{only ? 'Mauvais élève · ' : 'Contre-opération · reçu '}{target.ref}</h2><p>Le paiement reste dans l’historique ; les frais qu’il réglait redeviennent payables.</p></div></div>
      {error && <div className="error" role="alert">{error}</div>}
      <fieldset className="reversalKind" disabled={busy}><legend>Type</legend>
        {!only && <label className="checkField"><input type="radio" name="rk" checked={kind === 'ANNULATION'} onChange={() => setKind('ANNULATION')}/> Annulation (erreur de saisie)</label>}
        {!only && <label className="checkField"><input type="radio" name="rk" checked={kind === 'REMBOURSEMENT'} onChange={() => setKind('REMBOURSEMENT')}/> Remboursement (argent rendu)</label>}
        <label className="checkField"><input type="radio" name="rk" checked={kind === 'REAFFECTATION'} onChange={() => setKind('REAFFECTATION')}/> Mauvais élève : corriger l’élève (même date, même caisse)</label>
      </fieldset>
      {kind === 'REAFFECTATION' && <div className="reassign">
        <p className="es-hint">L’argent a bien été reçu ce jour-là, mais pour un autre élève. Le paiement passe au bon élève avec <b>sa date et sa caisse</b> : les totaux de cette journée ne changent pas.</p>
        {!pupil ? <><label>Le bon élève<input value={q} placeholder="Nom ou matricule" onChange={e => { setQ(e.target.value); if (e.target.value.trim().length >= 2) void checkoutSearch(token, e.target.value.trim()).then(r => setFound(r.items.slice(0, 8))).catch(() => setFound([])); }}/></label>
          <ul className="reassign-list">{found.map(p => <li key={p.enrollment_id}><button type="button" onClick={() => { setPupil(p); setPicked([]); void checkoutBalance(token, p.enrollment_id).then(r => setCharges(r.items.filter(c => Number(c.remaining) > 0))).catch(() => setCharges([])); }}>
            <b>{p.last_name} {p.middle_name} {p.first_name}</b><small>{p.class_label} · {p.matricule}</small></button></li>)}</ul></>
          : <><p className="reassign-pupil"><b>{pupil.last_name} {pupil.first_name}</b> · {pupil.class_label} <button type="button" className="es-btn es-btn-ghost" onClick={() => { setPupil(null); setCharges([]); }}>Changer</button></p>
            <fieldset className="reassign-charges"><legend>Ce que ce paiement règle</legend>
              {charges.length ? charges.map(c => <label key={c.id} className="checkField"><input type="checkbox" checked={picked.includes(c.id)}
                onChange={e => setPicked(x => e.target.checked ? [...x, c.id] : x.filter(i => i !== c.id))}/> {c.label} — reste {Number(c.remaining).toLocaleString('fr-FR')} {c.currency === 'USD' ? '$' : 'FC'}</label>)
                : <small>Cet élève ne doit rien.</small>}</fieldset></>}
      </div>}
      <label className="reversalReason">Motif (obligatoire)<textarea value={reason} maxLength={500} rows={3} onChange={e => setReason(e.target.value)} disabled={busy}/></label>
      <div className="es-modal-foot"><button className="es-btn es-btn-ghost" onClick={() => setTarget(null)}>Retour</button>
        <button className="es-btn es-btn-primary" disabled={busy} onClick={() => void submit()}>{busy ? 'Validation…' : 'Valider la contre-opération'}</button></div>
    </div></div>, document.body) : null;
  return [(id, ref) => { setTarget({id, ref}); setKind(only ?? 'ANNULATION'); setReason(''); setError(''); setQ(''); setFound([]); setPupil(null); setCharges([]); setPicked([]); }, node];
}

async function openPdf(token: string, kind: 'journal', day: string) {
  try { const b = await cashDayPdf(token, kind, day);
    previewPdf(b, 'Journal de caisse'); }
  catch (e) { toast.error(friendlyError(e)); }
}

export function SchoolDayPanel({token, can, day}: {token: string; can: (p: string) => boolean; day: string}) {
  const [query, setQuery] = useState('');
  const [direction, setDirection] = useState('');
  const [currency, setCurrency] = useState('');
  const [d, setD] = useState<SchoolCashDay | null>(null); const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  useLive(['finance'],()=>load());   // live: what another member records here appears without reloading (2026-11-01)
  async function load() { try { setD(await schoolCashDay(token, day)); setError(''); } catch (e) { setError(friendlyError(e)); } }
  useEffect(() => { void load(); }, [token, day]);
  const [askReversal, reversalDialog] = useReversal(token, load);   // hooks before any early return
  const today = new Date().toISOString().slice(0, 10);
  async function close() {
    if (!d) return;
    if (!await confirmAction({title: 'Clôturer la journée de l’école ?', message: 'Les totaux du jour sont figés par devise. Plus aucune caisse ne pourra être ouverte ni aucun encaissement fait aujourd’hui sans réouverture motivée.', confirmLabel: 'Clôturer la journée'})) return;
    try { setBusy(true); const out = await closeSchoolCashDay(token) as SchoolCashDay & {offline_queued?: boolean};
      if (out?.offline_queued) toast.info('Clôture de la journée préparée sur cet appareil', {description: 'Elle sera exécutée au retour du réseau, pour la journée d’aujourd’hui.'});
      else toast.success('Journée de caisse clôturée'); await load(); } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }
  async function reopen() {
    const reason = await promptText({title: 'Rouvrir la journée de caisse', label: 'Motif (obligatoire, 5 caractères au moins)', required: true, minLength: 5, confirmLabel: 'Rouvrir'});
    if (!reason) return;
    try { setBusy(true); await reopenSchoolCashDay(token, reason); toast.success('Journée rouverte'); await load(); } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }
  if (!d) return error ? <div className="error" role="alert">{error}</div> : null;
  const canReverse = can('finance.payments.reverse.supervisor');
  const normalize = (value: string) => value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('fr');
  const terms = normalize(query).trim().split(/\s+/).filter(Boolean);
  const operations = (d.operations ?? []).map(operation =>
    operation as typeof operation & {party?: string; class_label?: string; allocation_detail?: string});
  const filtered = operations.filter(operation => {
    if ((direction && operation.direction !== direction) || (currency && operation.currency !== currency)) return false;
    const searchable = normalize([operation.party, operation.reference, operation.user_name, operation.reason,
      operation.allocation_detail, operation.amount].join(' '));
    return terms.every(term => searchable.includes(term));
  });
  return <div className="schoolDay">
    <div className="cashHistoryHead compact"><div><b>Journée de caisse de l’école</b><span>{d.closed ? 'Clôturée' : 'Ouverte'} · {d.sessions} caisse(s), dont {d.open_sessions} ouverte(s){d.reopen_reason ? ` · rouverte : ${d.reopen_reason}` : ''}</span></div>
      <span className={`cashState ${d.closed ? 'closed' : 'open'}`}><i/>{d.closed ? 'CLÔTURÉE' : 'OUVERTE'}</span></div>
    {error && <div className="error" role="alert">{error}</div>}
    <div className="cashTableWrap mobileCards"><table className="cashSummaryTable"><thead><tr><th>Devise</th><th>Entrées</th><th>Sorties</th><th>Net</th></tr></thead>
      <tbody>{d.totals.map(t => <tr key={t.currency}><th data-label="Devise">{t.currency === 'CDF' ? 'FC' : t.currency}</th><td data-label="Entrées">{money(t.entries, t.currency)}</td><td data-label="Sorties">{money(t.outflows, t.currency)}</td><td data-label="Solde net"><b>{money(t.net, t.currency)}</b></td></tr>)}
        {d.totals.length === 0 && <tr><td colSpan={4}>Aucune opération ce jour.</td></tr>}</tbody></table></div>
    {!!d.by_fee?.length && <details className="dayFees" open><summary>Répartition par type de frais</summary>
      <div className="cashTableWrap mobileCards"><table className="cashSummaryTable"><thead><tr><th>Frais</th><th>Entrées</th><th>Sorties</th><th>Solde</th></tr></thead>
        <tbody>{d.by_fee.map((x, i) => <tr key={i}><th data-label="Frais">{x.fee}</th><td data-label="Entrées">{money(x.entries, x.currency)}</td><td data-label="Sorties">{money(x.outflows, x.currency)}</td><td data-label="Solde"><b>{money(x.balance, x.currency)}</b></td></tr>)}</tbody></table></div></details>}
    {d.details.length > 0 && <ul className="dayDetails">{d.details.map((x, i) => <li key={i}><span>{x.label} · {x.direction === 'ENTREE' ? 'entrée' : 'sortie'}</span><b>{money(x.amount, x.currency)}</b></li>)}</ul>}
    {!!d.operations?.length && <details className="dayOps"><summary>Opérations de la journée ({d.operations.length})</summary>
      <div className="reportControls">
        <label>Rechercher<input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Élève, reçu, frais ou montant"/></label>
        <label>Mouvement<select value={direction} onChange={event => setDirection(event.target.value)}>
          <option value="">Tous</option><option value="ENTREE">Entrées</option><option value="SORTIE">Sorties</option>
        </select></label>
        <label>Devise<select value={currency} onChange={event => setCurrency(event.target.value)}>
          <option value="">Toutes</option><option value="CDF">FC</option><option value="USD">USD</option>
        </select></label>
      </div>
      <p role="status">{filtered.length ? `${filtered.length} opération(s) affichée(s)` : 'Aucune opération ne correspond aux filtres.'}</p>
      <ul>{filtered.map((entry, index) => {
        return <li key={entry.payment_id ?? index}>
          <span><b>{entry.party || entry.reference || 'Mouvement de caisse'}</b><br/>
            <small>{entry.direction === 'ENTREE' ? 'Entrée' : 'Sortie'} · {entry.reference} · {entry.user_name || '—'}</small>
            {entry.reason && <><br/><small>{entry.reason}</small></>}
            {entry.allocation_detail && <><br/><small>{entry.direction === 'SORTIE' && 'Compte : '}{entry.allocation_detail}</small></>}
          </span>
          <b>{money(entry.amount, entry.currency)}</b>
          <CashMovementDetails createdAt={entry.created_at} reference={entry.reference} description={entry.direction === 'ENTREE' ? 'Entrée' : 'Sortie'}
            amount={entry.amount} currency={entry.currency} party={entry.party} classLabel={entry.class_label}
            cashier={entry.user_name} reason={entry.reason} allocation={entry.allocation_detail} reversed={entry.reversed}/>
          {entry.reversed ? <small>Contre-opération faite</small> : canReverse && entry.payment_id && !d.closed && d.day === today &&
            <button type="button" className="ghost" onClick={() => askReversal(entry.payment_id!, [entry.party, money(entry.amount, entry.currency), entry.reference].filter(Boolean).join(' · '))}>Annuler le paiement</button>}
        </li>;
      })}</ul></details>}
    <div className="dayActions">
      {can('finance.cash.journal.export') && <button className="softBtn" onClick={() => void openPdf(token, 'journal', d.day)}>Journal de caisse (PDF)</button>}
      {can('finance.cash.day.close') && !d.closed && d.day === today && <button className="collectBtn" disabled={busy} onClick={() => void close()}>Clôturer la journée</button>}
      {can('finance.cash.reopen') && d.closed && d.day === today && <button className="softBtn" disabled={busy} onClick={() => void reopen()}>Rouvrir la journée</button>}
    </div>
    {reversalDialog}
  </div>;
}
