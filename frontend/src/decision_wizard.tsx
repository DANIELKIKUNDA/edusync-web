// « Nouvelle décision » en parcours guidé (propriétaire, 01/12/2026 : « cette interface est très mal organisée… pas sur
// une seule page… quand je choisis minerval je ne vois pas où sont les mois »). Modèles : remises Stripe / Shopify,
// assistants pas à pas (GOV.UK « une question par page », Material 3 stepper) :
//   1. Que voulez-vous faire ?  (trois grandes cartes, mots simples)
//   2. Sur quels mois ?         (chaque frais avec ses mois en pastilles ; « toute l'année » ; « tous les frais »)
//   3. Combien ?                (seulement pour une réduction / une prise en charge ; 25 · 50 · 75 % d'un toucher)
//   4. Pourquoi ?               (motifs proposés d'un toucher ; options avancées repliées)
//   5. Récapitulatif en une phrase, avec ce que la famille ne paiera plus — rien n'est enregistré avant « Enregistrer ».
import React, {useEffect, useMemo, useState} from 'react';
import {toast} from 'sonner';
import {createDecision, type OperatorCharge} from './api';
import {friendlyError} from './platform/errors';
import {formatMoney} from './platform/format';
import {NavGlyph} from './platform/nav_icons';
import {DateInput} from './platform/date_input';
import {NATURES, OTHER_NATURES, REASONS, alreadyPaid, groupCharges, natureOf, relief, selectable, targets, touched, valueError, type Choice} from './decision_wizard_logic';
import './decision_wizard.css';
import {shownMessage} from './platform/errors';

type Step = 'nature' | 'what' | 'value' | 'why' | 'recap';
const STATUS: Record<string, string> = {SOLDEE: 'payé', PARTIELLE: 'en partie payé', A_REGLER: 'à payer', EXONEREE: 'déjà gratuit', NEUTRALISEE: 'annulé'};

export function DecisionWizard({token, who, whoDetail, enrollmentId, charges, onClose, onDone}: {
  token: string; who: string; whoDetail: string; enrollmentId: string; charges: OperatorCharge[]; onClose: () => void; onDone: () => Promise<void>}) {
  const groups = useMemo(() => groupCharges(charges), [charges]);
  const currency = (charges[0]?.currency === 'USD' ? 'USD' : 'CDF') as 'CDF' | 'USD';
  const money = (v: number) => formatMoney(String(v), currency);
  const [step, setStep] = useState<Step>('nature');
  const [kind, setKind] = useState('');
  const [more, setMore] = useState(false);
  const [choice, setChoice] = useState<Choice>({all: false, wholeFees: [], months: []});
  const [valueType, setValueType] = useState<'PERCENT' | 'FIXED'>('PERCENT');
  const [value, setValue] = useState('');
  const [reason, setReason] = useState('');
  const [advanced, setAdvanced] = useState(false);
  const [cumulative, setCumulative] = useState(true);
  const [priority, setPriority] = useState('100');
  const [effective, setEffective] = useState('');
  const [reference, setReference] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const nature = natureOf(kind);
  const full = nature.full;
  const steps: Step[] = full ? ['nature', 'what', 'why', 'recap'] : ['nature', 'what', 'value', 'why', 'recap'];
  const at = steps.indexOf(step);
  const list = targets(choice, groups);
  const hit = touched(choice, groups);
  const cut = relief(hit, full, valueType, value);
  const paid = alreadyPaid(hit);
  const before = charges.reduce((s, c) => s + Number(c.remaining || 0), 0);

  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === 'Escape' && !busy) onClose(); }; window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k); }, [busy, onClose]);
  useEffect(() => { setError(''); }, [step]);

  function next() {
    if (step === 'nature' && !kind) return setError('Choisissez ce que vous voulez faire.');
    if (step === 'what' && !list.length) return setError('Touchez au moins un mois, « Toute l’année » ou « Tous les frais ».');
    if (step === 'value') { const e = valueError(full, valueType, value); if (e) return setError(e); }
    if (step === 'why' && reason.trim().length < 3) return setError('Écrivez le motif, ou touchez un motif proposé.');
    setStep(steps[at + 1]);
  }
  const back = () => at > 0 ? setStep(steps[at - 1]) : onClose();

  const toggleMonth = (id: string) => setChoice(c => ({...c, all: false, months: c.months.includes(id) ? c.months.filter(x => x !== id) : [...c.months, id]}));
  const toggleFee = (key: string) => setChoice(c => ({...c, all: false, wholeFees: c.wholeFees.includes(key) ? c.wholeFees.filter(x => x !== key) : [...c.wholeFees, key],
    months: c.months.filter(id => !groups.find(g => g.key === key)?.months.some(m => m.id === id))}));

  async function save() {
    setBusy(true); setError(''); let done = 0, queued = 0;
    try {
      for (const t of list) {
        try {
          const saved = await createDecision(token, {enrollment_id: enrollmentId, decision_type: kind, scope_type: t.scope_type, scope_ref: t.scope_ref,
            value_type: full ? 'PERCENT' : valueType, amount: full ? '100' : value.replace(',', '.'), currency, priority: Number(priority) || 100, cumulative,
            period_start: null, period_end: null, effective_date: effective || null, reason: reason.trim(), reference: reference.trim() || null});
          done++; if ((saved as {offline_queued?: boolean})?.offline_queued) queued++;
        } catch (e) { throw new Error(`${t.label} : ${friendlyError(e)}${done ? ` (${done} déjà enregistrée${done > 1 ? 's' : ''})` : ''}`); }
      }
      // Offline (owner 2026-12-06): recorded on the device and applied locally; the server validates it when the network is back.
      if (queued) toast.info(queued > 1 ? `${queued} décisions enregistrées sur cet appareil` : 'Décision enregistrée sur cet appareil',
        {description: 'En attente de validation : elle sera vérifiée et appliquée par le serveur dès le retour du réseau.'});
      else toast.success(done > 1 ? `${done} décisions enregistrées` : 'Décision enregistrée');
      await onDone();
    } catch (e) { setError(shownMessage(e)); } finally { setBusy(false); }
  }

  const verb = kind === 'EXEMPTION' || full ? 'ne paiera pas' : kind === 'THIRD_PARTY_COVERAGE' ? 'sera aidé pour' : 'paiera moins pour';
  const valueText = full ? '' : valueType === 'PERCENT' ? ` (${value.replace('.', ',')} %)` : ` (${money(Number(value.replace(',', '.')) || 0)} ${list.length > 1 ? 'par mois choisi' : ''})`;

  return <div className="dw-backdrop" onMouseDown={e => { if (e.target === e.currentTarget && !busy) onClose(); }}>
    <div className="dw-sheet" role="dialog" aria-modal="true" aria-labelledby="dw-title">
      <header className="dw-head">
        {at > 0 ? <button type="button" className="dw-icon" onClick={back} aria-label="Étape précédente" disabled={busy}><span aria-hidden="true" className="dw-back">‹</span></button> : <span/>}
        <div><small>{who} · {whoDetail}</small><h4 id="dw-title">Nouvelle décision</h4></div>
        <button type="button" className="dw-icon" onClick={onClose} aria-label="Fermer" disabled={busy}><NavGlyph g="close" size={18}/></button>
      </header>
      <ol className="dw-steps" aria-label={`Étape ${at + 1} sur ${steps.length}`}>{steps.map((s, i) => <li key={s} className={i < at ? 'done' : i === at ? 'on' : ''}/>)}</ol>

      <div className="dw-body">
        {step === 'nature' && <section>
          <h5>Que voulez-vous faire ?</h5>
          <div className="dw-cards">{(more ? [...NATURES, ...OTHER_NATURES] : NATURES).map(n => <button type="button" key={n.kind} className={`dw-card${kind === n.kind ? ' on' : ''}`} aria-pressed={kind === n.kind}
            onClick={() => { setKind(n.kind); setError(''); setStep('what'); }}>
            <span className="dw-ico"><NavGlyph g={n.icon} size={22}/></span><span><b>{n.title}</b><small>{n.hint}</small></span></button>)}</div>
          {!more && <button type="button" className="dw-link" onClick={() => setMore(true)}>Autres décisions…</button>}
        </section>}

        {step === 'what' && <section>
          <h5>{full ? 'Quels mois ne seront pas payés ?' : 'Sur quels mois ?'}</h5>
          <p className="dw-hint">Touchez les mois. Pour un frais entier, touchez « Toute l’année ».</p>
          {groups.length === 0 && <p className="dw-empty">Aucun frais n’est encore créé pour cet élève : appliquez d’abord les tarifs.</p>}
          {groups.map(g => { const whole = choice.all || choice.wholeFees.includes(g.key); const once = g.months.length === 1 && !g.months[0].period_label;
            return <div className="dw-fee" key={g.key}>
              <div className="dw-fee-head"><b>{g.label}</b>{g.code && !once && <button type="button" className={`dw-chip whole${whole ? ' on' : ''}`} aria-pressed={whole} onClick={() => toggleFee(g.key)}>Toute l’année</button>}</div>
              <div className="dw-months">{g.months.map(m => { const on = whole || choice.months.includes(m.id); const ok = selectable(m);
                return <button type="button" key={m.id} disabled={!ok || whole} className={`dw-month${on && ok ? ' on' : ''} st-${m.status}`} aria-pressed={on && ok} onClick={() => toggleMonth(m.id)}>
                  <b>{once ? 'Ce frais' : m.period_label || m.label}</b><small>{formatMoney(m.net, m.currency)} · {STATUS[m.status] ?? ''}</small></button>; })}</div>
            </div>; })}
          {groups.length > 1 && <button type="button" className={`dw-chip all${choice.all ? ' on' : ''}`} aria-pressed={choice.all} onClick={() => setChoice(c => ({all: !c.all, wholeFees: [], months: []}))}>Tous les frais, toute l’année</button>}
          {list.length > 0 && <p className="dw-count">{list.length === 1 ? list[0].label : `${list.length} choix : ${list.map(t => t.label).join(', ')}`}</p>}
        </section>}

        {step === 'value' && <section>
          <h5>{kind === 'THIRD_PARTY_COVERAGE' ? 'Quelle part est prise en charge ?' : 'De combien ?'}</h5>
          <div className="dw-seg" role="radiogroup" aria-label="Type de valeur">
            <button type="button" role="radio" aria-checked={valueType === 'PERCENT'} className={valueType === 'PERCENT' ? 'on' : ''} onClick={() => setValueType('PERCENT')}>En pourcentage</button>
            <button type="button" role="radio" aria-checked={valueType === 'FIXED'} className={valueType === 'FIXED' ? 'on' : ''} onClick={() => setValueType('FIXED')}>En francs</button></div>
          {valueType === 'PERCENT' && <div className="dw-quick">{['25', '50', '75'].map(p => <button type="button" key={p} className={`dw-chip${value === p ? ' on' : ''}`} onClick={() => setValue(p)}>{p} %</button>)}</div>}
          <label className="dw-field">{valueType === 'PERCENT' ? 'Pourcentage' : `Montant${list.length > 1 ? ' par mois choisi' : ''}`}
            <span className="dw-input"><input inputMode="decimal" autoFocus value={value} onChange={e => setValue(e.target.value)} placeholder={valueType === 'PERCENT' ? '50' : '20000'}/><i>{valueType === 'PERCENT' ? '%' : currency === 'CDF' ? 'FC' : currency}</i></span></label>
          {!valueError(full, valueType, value) && <p className="dw-count">La famille paiera {money(cut)} de moins.</p>}
        </section>}

        {step === 'why' && <section>
          <h5>Pourquoi ?</h5>
          <div className="dw-quick">{(REASONS[kind] ?? REASONS.EXEMPTION).map(r => <button type="button" key={r} className={`dw-chip${reason === r ? ' on' : ''}`} onClick={() => setReason(r)}>{r}</button>)}</div>
          <label className="dw-field">Motif (gardé dans l’historique)<textarea rows={3} maxLength={500} value={reason} onChange={e => setReason(e.target.value)} placeholder="Ex. inscrit le 05/10/2026 : septembre n’est pas dû"/></label>
          <button type="button" className="dw-link" aria-expanded={advanced} onClick={() => setAdvanced(a => !a)}>{advanced ? 'Masquer les options avancées' : 'Options avancées (rarement utiles)'}</button>
          {advanced && <div className="dw-advanced">
            <label className="dw-field">Référence (n° de lettre, de bourse…)<input maxLength={120} value={reference} onChange={e => setReference(e.target.value)}/></label>
            <label className="dw-field">Seulement pour les mois à partir du<DateInput value={effective} onChange={e => setEffective(e.target.value)}/><small>Vide : tous les mois choisis.</small></label>
            <label className="dw-check"><input type="checkbox" checked={cumulative} onChange={e => setCumulative(e.target.checked)}/> S’ajoute aux autres décisions de cet élève</label>
            <label className="dw-field">Ordre d’application (plus petit = d’abord)<input inputMode="numeric" value={priority} onChange={e => setPriority(e.target.value)}/></label>
          </div>}
        </section>}

        {step === 'recap' && <section>
          <h5>Vérifiez avant d’enregistrer</h5>
          <div className="dw-recap">
            <p><b>{who}</b> {verb} : <b>{list.map(t => t.label).join(', ')}</b>{valueText}.</p>
            <dl><div><dt>La famille paiera en moins</dt><dd>{money(cut)}</dd></div>
              <div><dt>Reste à payer cette année</dt><dd>{money(before)} → <b>{money(Math.max(0, before - cut))}</b></dd></div>
              <div><dt>Motif</dt><dd>{reason}</dd></div></dl>
            {paid.length > 0 && <p className="dw-warn"><NavGlyph g="info" size={16}/> Déjà payé : {paid.map(c => c.period_label || c.label).join(', ')}. L’argent déjà reçu deviendra un avoir pour la famille.</p>}
          </div>
        </section>}

        {error && <p className="dw-error" role="alert">{error}</p>}
      </div>

      <footer className="dw-foot">
        <button type="button" className="dw-ghost" onClick={back} disabled={busy}>{at > 0 ? 'Retour' : 'Annuler'}</button>
        {step === 'recap' ? <button type="button" className="dw-primary" onClick={() => void save()} disabled={busy}>{busy ? 'Enregistrement…' : 'Enregistrer la décision'}</button>
          : step !== 'nature' && <button type="button" className="dw-primary" onClick={next}>Continuer</button>}
      </footer>
    </div>
  </div>;
}
