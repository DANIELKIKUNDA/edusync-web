import React, {useState} from 'react';
import {REASONS, isoDay, shift, type ExcuseReason} from './attendance';
import {Button} from './platform/ui';

/** Why the pupil is absent, in one touch. */
export function JustifyForm({from, to, onSave}: {from: string; to: string; onSave: (r: ExcuseReason, note: string, until: string) => void}) {
  const [reason, setReason] = useState<ExcuseReason | ''>(''), [note, setNote] = useState(''), [until, setUntil] = useState(to);
  return <form className="at-fix" noValidate onSubmit={e => { e.preventDefault(); if (reason) onSave(reason, note.trim(), until || to); }}>
    <h4>Justifier l’absence</h4>
    <div className="at-choices" role="radiogroup" aria-label="Motif de l’absence">{REASONS.map(([k, l]) => <button key={k} type="button" role="radio" aria-checked={reason === k} onClick={() => setReason(k)}>{l}</button>)}</div>
    {reason && <><label>{reason === 'OTHER' ? 'Quel motif ?' : 'Précision (facultatif)'}<input value={note} maxLength={200} onChange={e => setNote(e.target.value)} placeholder="Ex. : billet du médecin"/></label>
      <label>Absent jusqu’au<input type="date" min={from} value={until} onChange={e => setUntil(e.target.value)}/></label>
      <Button type="submit" variant="primary" disabled={reason === 'OTHER' && note.trim().length < 3}>Justifier l’absence</Button></>}
  </form>;
}
