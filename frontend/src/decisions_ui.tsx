// N3-C — financial decisions copied from the Desktop golden master (app/db/financial_decisions.py): creation with scope,
// nature, value, priority, cumulative flag, period and effective dates; cancellation with reason; the pupil's financial
// view (status per charge, decisions applied in order, planned responsibility). Superior authority: GESTIONNAIRE.
import React, {useEffect, useState} from 'react';
import {toast} from 'sonner';
import {CheckoutPerson, checkoutSearch, setChargeResponsibility, studentFinanceView, type OperatorCharge} from './api';
import {friendlyError} from './platform/errors';
import {formatMoney} from './platform/format';
import {openStudentAccountPdf} from './reports_ui';
import {DecisionWizard} from './decision_wizard';

export const KIND_LABEL: Record<string, string> = {DISCOUNT: 'Réduction', EXEMPTION: 'Exonération', INDIVIDUAL_FREE: 'Gratuité individuelle',
  COLLECTIVE_EXEMPTION: 'Exonération collective', DIRECTION_EXCEPTION: 'Exception de la direction', THIRD_PARTY_COVERAGE: 'Prise en charge par un tiers',
  REDUCTION: 'Réduction (ancienne)', SPONSORSHIP: 'Parrainage (ancien)', OTHER: 'Autre (ancien)'};
const STATUS_LABEL: Record<string, string> = {NEUTRALISEE: 'Neutralisé', EXONEREE: 'Exonéré', SOLDEE: 'Soldé', PARTIELLE: 'Partiel', A_REGLER: 'À régler'};
const money = (v: string | number, c: string) => formatMoney(String(v), c);

function Finder({token, onChoose}: {token: string; onChoose: (p: CheckoutPerson) => void}) {
  const [q, setQ] = useState(''); const [hits, setHits] = useState<CheckoutPerson[]>([]);
  useEffect(() => { if (q.trim().length < 2) { setHits([]); return; } const t = window.setTimeout(() => checkoutSearch(token, q).then(x => setHits(x.items)).catch(() => setHits([])), 200); return () => window.clearTimeout(t); }, [q, token]);
  return <div className="decisionFinder"><input aria-label="Rechercher un élève" placeholder="Nom ou matricule de l’élève…" value={q} onChange={e => setQ(e.target.value)}/>
    {hits.length > 0 && <div className="checkoutHits">{hits.map(p => <button key={p.enrollment_id} onClick={() => { onChoose(p); setQ(''); setHits([]); }}><b>{p.last_name} {p.middle_name} {p.first_name}</b><span>{p.matricule} · {p.class_label}</span></button>)}</div>}</div>;
}

export function StudentFinancePanel({token, can}: {token: string; can: (p: string) => boolean}) {
  const [person, setPerson] = useState<CheckoutPerson | null>(null); const [view, setView] = useState<Awaited<ReturnType<typeof studentFinanceView>> | null>(null);
  const [error, setError] = useState(''); const [form, setForm] = useState(false); const [resp, setResp] = useState<OperatorCharge | null>(null);
  async function load(p = person) { if (!p) return; try { setView(await studentFinanceView(token, p.student_id)); setError(''); } catch (e) { setError(friendlyError(e)); } }
  useEffect(() => { void load(); }, [person?.enrollment_id]);
  return <section className="decisionPanel">
    <div className="reportControls dense"><span className="controlHint">Une exonération ou réduction est une décision traçable, appliquée par ordre de priorité ; le tarif n’est jamais modifié.</span></div>
    <Finder token={token} onChoose={p => { setPerson(p); setForm(false); }}/>
    {error && <div className="error" role="alert">{error}</div>}
    {person && view && <>
      <div className="payerStrip"><div className="payerAvatar">{person.last_name[0]}{person.first_name[0]}</div><div><b>{person.last_name} {person.middle_name} {person.first_name}</b><span>{person.matricule} · {person.class_label}</span>
        <small>{Object.entries(view.summary).map(([c, s]) => `${c} : net ${money(s.net, c)} · réglé ${money(s.settled, c)} · reste ${money(s.remaining, c)}`).join(' — ')}</small></div>
        {can('students.account.export') && <button onClick={() => void openStudentAccountPdf(token, person.student_id)}>Relevé PDF</button>}{can('finance.decisions.create') && <button onClick={() => setForm(true)}>Nouvelle décision</button>}</div>
      {form && <DecisionWizard token={token} who={`${person.last_name} ${person.middle_name} ${person.first_name}`.replace(/\s+/g, ' ').trim()} whoDetail={person.class_label}
        enrollmentId={person.enrollment_id} charges={view.charges} onClose={() => setForm(false)} onDone={async () => { setForm(false); await load(); }}/>}
      <ul className="operatorCharges">{view.charges.map(c => <li key={c.id} className={`op-${c.status}`}>
        <div><b>{c.period_label || c.label}</b><small>{STATUS_LABEL[c.status]} · brut {money(c.gross, c.currency)} · net {money(c.net, c.currency)} · réglé {money(c.settled, c.currency)}</small>
          {c.decisions.map((d, i) => <small key={i}>↳ {KIND_LABEL[d.decision_kind] ?? d.decision_kind} ({d.value_type === 'PERCENT' ? `${Number(d.value_amount)} %` : money(d.value_amount, c.currency)}, priorité {d.priority}) : −{money(d.applied_amount, c.currency)}</small>)}
          {c.responsibility && <small>Prévu : {c.responsibility.responsibility_type === 'THIRD_PARTY' ? 'tiers' : c.responsibility.responsibility_type === 'PAYROLL_DEDUCTION' ? 'retenue sur salaire' : 'famille'} {money(c.responsibility.planned_amount, c.currency)}{c.responsibility.responsible_name ? ` · ${c.responsibility.responsible_name}` : ''}</small>}</div>
        <div className="opRight"><strong>{money(c.remaining, c.currency)}</strong>{can('finance.responsibility.set') && Number(c.remaining) > 0 && <button className="ghost" onClick={() => setResp(c)}>Responsabilité</button>}</div></li>)}</ul>
      {resp && <ResponsibilityForm token={token} charge={resp} onClose={() => setResp(null)} onDone={async () => { setResp(null); await load(); }}/>}
    </>}
  </section>;
}

function ResponsibilityForm({token, charge, onClose, onDone}: {token: string; charge: OperatorCharge; onClose: () => void; onDone: () => Promise<void>}) {
  const [type, setType] = useState('THIRD_PARTY'); const [amount, setAmount] = useState(String(Number(charge.remaining))); const [name, setName] = useState('');
  const [reason, setReason] = useState(''); const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (reason.trim().length < 3) { setError('Le motif est obligatoire.'); return; }
    if (Number(amount.replace(',', '.')) > Number(charge.remaining)) { setError('La responsabilité prévue ne peut pas dépasser le restant réel de ce frais.'); return; }
    try { setBusy(true); await setChargeResponsibility(token, charge.id, {responsibility_type: type, planned_amount: amount.replace(',', '.'), responsible_name: name.trim() || null, reason: reason.trim()}); toast.success('Responsabilité prévue enregistrée'); await onDone(); }
    catch (err) { setError(friendlyError(err)); } finally { setBusy(false); }
  }
  return <form className="benefitCard" onSubmit={submit} noValidate>
    {error && <div className="error" role="alert">{error}</div>}
    <fieldset disabled={busy}><legend>Qui réglera « {charge.period_label || charge.label} » ? (reste {money(charge.remaining, charge.currency)})</legend>
      <div className="benefitGrid">
        <label>Règlement prévu<select value={type} onChange={e => setType(e.target.value)}><option value="FAMILY_CASH">Famille, à la caisse</option><option value="PAYROLL_DEDUCTION">Retenue sur salaire</option><option value="THIRD_PARTY">Tiers (bourse, organisme)</option></select></label>
        <label>Montant prévu<input inputMode="decimal" value={amount} onChange={e => setAmount(e.target.value)}/></label>
        <label>Responsable (facultatif)<input value={name} maxLength={160} onChange={e => setName(e.target.value)}/></label>
        <label>Motif *<input value={reason} maxLength={500} onChange={e => setReason(e.target.value)}/></label>
      </div>
      <div className="formActions"><button type="button" className="ghost" onClick={onClose}>Annuler</button><button className="primaryBtn">{busy ? 'Enregistrement…' : 'Enregistrer'}</button></div>
    </fieldset>
  </form>;
}
