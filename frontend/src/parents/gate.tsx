import React, {useState} from 'react';
import {activate, Refused, signIn} from './api';

/* The door. With the paper of the school: everything is filled in, only the password is left to choose. */
export function Gate({paper, onIn}: {paper: {phone: string; code: string} | null; onIn: () => void}) {
  const [withCode, setWithCode] = useState(!!paper);
  const [phone, setPhone] = useState(paper?.phone ?? ''), [code, setCode] = useState(paper?.code ?? ''), [password, setPassword] = useState('');
  const [known, setKnown] = useState(false), [seen, setSeen] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('');

  async function go(forget_old = false) {
    if (!phone.trim()) { setError('Écrivez votre numéro de téléphone.'); return; }
    if (withCode && code.replace(/\D/g, '').length !== 8) { setError('Le code a 8 chiffres. Il est sur le papier de l’école.'); return; }
    if (!password) { setError(withCode && !known ? 'Choisissez un mot de passe.' : 'Écrivez votre mot de passe.'); return; }
    setBusy(true); setError('');
    try {
      await (withCode ? activate({phone, code, password, forget_old}) : signIn({phone, password}));
      onIn();
    } catch (e) {
      if (e instanceof Refused && e.code === 'ACCOUNT_EXISTS' && !known) { setKnown(true); setPassword(''); }
      setError((e as Error).message);
    } finally { setBusy(false); }
  }
  const swap = (v: boolean) => { setWithCode(v); setKnown(false); setPassword(''); setError(''); };

  return <main className="pp-gate"><div className="pp-brand"><img src="/icons/edusync-mark.svg" alt="" width={52} height={52}/><b>EduSync Parents</b><span>Suivez votre enfant à l’école</span></div>
    <form className="pp-box" onSubmit={e => { e.preventDefault(); void go(); }} noValidate>
      <h1>{!withCode ? 'Entrer' : known ? 'Ajouter cet enfant à votre compte' : 'Première entrée'}</h1>
      <label>Votre téléphone<input type="tel" inputMode="tel" autoComplete="username" value={phone} onChange={e => setPhone(e.target.value)} placeholder="081 234 56 78"/></label>
      {withCode && <label>Code donné par l’école<input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={e => setCode(e.target.value)} placeholder="8 chiffres" maxLength={12}/></label>}
      <label htmlFor="pp-password">{withCode && !known ? 'Choisissez un mot de passe' : 'Votre mot de passe'}</label>
      <div className="pp-secret"><input id="pp-password" type={seen ? 'text' : 'password'} autoComplete={withCode && !known ? 'new-password' : 'current-password'} value={password} onChange={e => setPassword(e.target.value)}/>
        <button type="button" onClick={() => setSeen(v => !v)} aria-pressed={seen}>{seen ? 'Cacher' : 'Voir'}</button></div>
      {withCode && !known && <small>Au moins 8 caractères. Vous l’utiliserez les prochaines fois ; ne le donnez à personne, même à votre enfant.</small>}
      {error && <p className="pp-error" role="alert">{error}</p>}
      <button className="pp-btn" disabled={busy}>{busy ? 'Un instant…' : 'Entrer'}</button>
      {known && <button type="button" className="pp-btn pp-soft" disabled={busy} onClick={() => void go(true)}>J’ai oublié l’ancien : garder celui que j’écris maintenant</button>}
    </form>
    {withCode ? <button type="button" className="pp-link" onClick={() => swap(false)}>J’ai déjà un mot de passe</button>
      : <><button type="button" className="pp-link" onClick={() => swap(true)}>J’ai un code de l’école</button>
        <p className="pp-note">Mot de passe oublié, ou pas encore de code ? Demandez un code au secrétariat de l’école.</p></>}
  </main>;
}
