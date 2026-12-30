import React, {useEffect, useRef, useState} from 'react';
import {EMPTY, firstWish, formula, missing, PROVINCES, Refused, send, STEPS, type Field, type Wish} from './request';

/* « Créer mon école » (owner, 2026-12-28): one thing at a time, on a phone. The request leaves; EduSync checks it, then the
   person receives by e-mail the link that opens the school. Nothing is created here. */
export function OpeningForm({onReady}: {onReady?: () => void}) {
  const [w, setW] = useState<Wish>(() => firstWish(window.location.search)), [step, setStep] = useState(0);
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({}), [error, setError] = useState(''), [busy, setBusy] = useState(false), [reference, setReference] = useState('');
  const title = useRef<HTMLHeadingElement>(null), moved = useRef(false);
  useEffect(() => { onReady?.(); }, []);
  useEffect(() => { if (moved.current) { title.current?.focus(); window.scrollTo(0, 0); } }, [step, reference]);
  const go = (n: number) => { moved.current = true; setErrors({}); setError(''); setStep(n); };
  const put = (k: Field, v: string | boolean) => { setW(x => ({...x, [k]: v})); if (errors[k]) setErrors(x => ({...x, [k]: undefined})); };

  async function next(e: React.FormEvent) {
    e.preventDefault(); if (busy) return;
    const wrong = missing(step, w); setErrors(wrong); setError('');
    const first = Object.keys(wrong)[0];
    if (first) { document.getElementById(`op-${first}`)?.focus(); return; }
    if (step < 2) { go(step + 1); return; }
    setBusy(true);
    try { const r = await send(w); moved.current = true; setReference(r); }
    catch (x) { setError(x instanceof Refused ? x.message : 'La demande n’est pas partie. Réessayez dans un instant.'); } finally { setBusy(false); }
  }
  const text = (k: Field, label: string, more: React.InputHTMLAttributes<HTMLInputElement> = {}, hint?: string) => <div className="op-field">
    <label htmlFor={`op-${k}`}>{label}</label>
    <input id={`op-${k}`} value={w[k] as string} onChange={e => put(k, e.target.value)} aria-invalid={!!errors[k]} aria-describedby={errors[k] || hint ? `op-${k}-say` : undefined} {...more}/>
    {(errors[k] || hint) && <small id={`op-${k}-say`} className={errors[k] ? 'op-bad' : ''}>{errors[k] || hint}</small>}</div>;
  const module = (k: 'finance' | 'pedagogy' | 'parents', name: string, what: string) => <label className="op-module">
    <input id={`op-${k}`} type="checkbox" checked={w[k]} onChange={e => put(k, e.target.checked)}/><span><b>{name}</b><small>{what}</small></span></label>;
  const chosen = formula(w);

  if (reference) return <Frame><div className="op-done">
    <span className="op-tick" aria-hidden="true"><svg viewBox="0 0 24 24" width="34" height="34" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"><path d="M5 13l4.5 4.5L19 7"/></svg></span>
    <h1 ref={title} tabIndex={-1}>Demande envoyée</h1>
    <p>Merci. Voici le numéro de votre demande :</p><p className="op-ref">{reference}</p>
    <ol className="op-after"><li>Nous lisons votre demande et nous pouvons vous appeler au <b>{w.phone}</b>.</li>
      <li>Quand elle est acceptée, un e‑mail arrive à <b>{w.email.trim()}</b> avec le lien pour entrer.</li>
      <li>Vous choisissez votre mot de passe, et votre école est ouverte.</li></ol>
    <p className="op-soft">Regardez aussi dans les courriers indésirables. Vous pouvez fermer cette page.</p>
    <div className="op-foot op-end"><a className="op-btn" href="/">Terminer</a></div>
    <button type="button" className="op-link op-again" onClick={() => { setW(EMPTY); setReference(''); go(0); }}>Demander une autre école</button></div></Frame>;

  return <Frame>
    <ol className="op-steps" aria-label="Étapes">{STEPS.map((s, i) => <li key={s} className={i < step ? 'op-past' : ''} aria-current={i === step ? 'step' : undefined}><i>{i + 1}</i><span>{s}</span></li>)}</ol>
    <form onSubmit={e => void next(e)} noValidate>
      <h1 ref={title} tabIndex={-1}>{['Parlez-nous de votre école', 'Qui êtes-vous\u00a0?', 'Que voulez-vous utiliser\u00a0?'][step]}</h1>
      {step === 0 && <>
        {text('school_name', 'Nom de l’école', {autoComplete: 'organization', maxLength: 160})}
        <div className="op-field"><label htmlFor="op-province">Province</label>
          <select id="op-province" value={w.province} onChange={e => put('province', e.target.value)} aria-invalid={!!errors.province} aria-describedby={errors.province ? 'op-province-say' : undefined}>
            <option value="">Choisir…</option>{PROVINCES.map(p => <option key={p}>{p}</option>)}</select>
          {errors.province && <small id="op-province-say" className="op-bad">{errors.province}</small>}</div>
        {text('city', 'Ville', {autoComplete: 'address-level2', maxLength: 120})}</>}
      {step === 1 && <>
        {text('person_name', 'Votre nom complet', {autoComplete: 'name', maxLength: 160})}
        {text('person_function', 'Votre fonction (si vous voulez)', {autoComplete: 'organization-title', maxLength: 120, placeholder: 'Promoteur, préfet, directeur…'})}
        {text('phone', 'Votre téléphone', {type: 'tel', inputMode: 'tel', autoComplete: 'tel', maxLength: 24, placeholder: '081 234 56 78'})}
        {text('email', 'Votre e-mail', {type: 'email', inputMode: 'email', autoComplete: 'email', maxLength: 320}, 'Le lien pour entrer dans votre école arrivera à cette adresse.')}
        <div className="op-trap" aria-hidden="true"><label>Site<input aria-hidden="true" tabIndex={-1} autoComplete="off" value={w.website} onChange={e => put('website', e.target.value)}/></label></div></>}
      {step === 2 && <>
        {module('finance', 'Finance', 'Frais, caisse, reçus, qui n’a pas payé')}
        {module('pedagogy', 'Pédagogie', 'Cotes, conduite, bulletins, délibérations')}
        {module('parents', 'Portail parents', 'Le parent suit son enfant sur son téléphone')}
        {errors.finance && <p className="op-bad" role="alert">{errors.finance}</p>}
        <div className="op-price" aria-live="polite">{chosen ? <><span>{chosen.name}</span><strong>{chosen.price} $ <small>par mois</small></strong><small>30 jours d’essai gratuit. Vous ne payez rien maintenant.</small></>
          : <span>Choisissez au moins Finance ou Pédagogie.</span>}</div></>}
      {error && <p className="op-bad op-alert" role="alert">{error}</p>}
      <div className="op-foot">{step > 0 && <button type="button" className="op-btn op-second" disabled={busy} onClick={() => go(step - 1)}>Retour</button>}
        <button className="op-btn" disabled={busy}>{busy ? 'Envoi…' : step < 2 ? 'Continuer' : 'Envoyer'}</button></div>
    </form>
    <a className="op-link" href="/">J’ai déjà un compte : me connecter</a>
  </Frame>;
}

function Frame({children}: {children: React.ReactNode}) {
  return <main className="op-page"><header><img src="/icons/edusync-mark.svg" alt="" width={44} height={44}/><b>EduSync</b><span>Créer mon école</span></header><section className="op-card">{children}</section></main>;
}
