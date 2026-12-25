import React, {useEffect, useState} from 'react';
import {toast} from 'sonner';
import {changeStudentClass, listClasses, type SchoolClass, type SchoolingStudent} from './api';
import {ClassSelect} from './class_select';
import {Modal} from './platform/account';
import {DateInput} from './platform/date_input';
import {friendlyError} from './platform/errors';
import {feesOfChange, feesDone} from './class_change_fees';

/* « Changer de classe » (11/12/2026 — the server could, no screen did; found while reading every backend case). A pupil
   moves to another class of the same year: his marks of the courses the new class also teaches follow him (converted if
   the maximum differs, traced « CHGT_CLASSE »). One screen: the new class, the date (today, pre-filled), a reason. */
export function ClassChangeDialog({token, student, onClose, onDone}: {token: string; student: SchoolingStudent; onClose: () => void; onDone: () => void | Promise<void>}) {
  const [classes, setClasses] = useState<SchoolClass[] | null>(null);
  const [classId, setClassId] = useState(''); const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [reason, setReason] = useState(''); const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  useEffect(() => { listClasses(token, student.academic_year_id || undefined)
    .then(cs => setClasses(cs.filter(c => c.id !== student.class_id && c.enabled !== false && (!student.academic_year_id || c.academic_year_id === student.academic_year_id))))
    .catch(e => setError(friendlyError(e))); }, [token, student.id]);
  async function go() {
    if (!classId) { setError('Choisissez la nouvelle classe.'); return; }
    if (reason.trim().length < 3) { setError('Écrivez le motif en quelques mots.'); return; }
    setBusy(true); setError('');
    try { const r = await changeStudentClass(token, student.id, {class_id: classId, effective_date: date, reason: reason.trim()});
      toast.success(r?.offline_queued ? 'Changement gardé sur l’appareil : il sera fait au retour du réseau.'
        : `Classe changée : les cotes des cours de la nouvelle classe suivent l’élève. ${feesDone(r?.fees)}`.trim());
      await onDone(); }
    catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }
  return <Modal title={`Changer de classe — ${student.last_name} ${student.first_name}`} subtitle={student.class_label ? `Aujourd’hui en ${student.class_label}` : undefined} onClose={onClose}>
    <div className="es-form">
      <label>Nouvelle classe *</label>
      {classes ? <ClassSelect classes={classes} value={classId} onChange={setClassId} ariaLabel="Nouvelle classe"/> : <p className="es-hint">Chargement des classes…</p>}
      <label htmlFor="cc-date">À partir du *</label>
      <DateInput id="cc-date" value={date} onChange={e => setDate(e.target.value)} aria-label="Date du changement"/>
      <label htmlFor="cc-reason">Motif *</label>
      <textarea id="cc-reason" rows={3} maxLength={700} value={reason} onChange={e => setReason(e.target.value)} placeholder="Ex. : changement d’option demandé par les parents"/>
      <p className="es-hint">Les cotes des cours que la nouvelle classe enseigne aussi suivent l’élève ; les autres restent dans l’historique de l’ancienne classe.</p>
      <p className="es-hint" data-testid="cc-fees">{feesOfChange(date)}</p>
      {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
      <div className="es-modal-foot"><button type="button" className="es-btn es-btn-ghost" onClick={onClose}>Annuler</button>
        <button type="button" className="es-btn es-btn-primary" disabled={busy} onClick={() => void go()}>{busy ? 'Changement…' : 'Changer de classe'}</button></div>
    </div>
  </Modal>;
}
