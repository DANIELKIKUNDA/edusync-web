import React, {useState} from 'react';
import {toast} from 'sonner';
import {Modal} from './platform/account';
import {friendlyError} from './platform/errors';
import {internationalDigits} from './unpaid_actions';
import './finance_agent.css';

type Form = 'portal' | 'letter' | 'sms';
const LABEL: Record<Form, string> = {portal: 'Application des parents', letter: 'WhatsApp', sms: 'SMS court'};

/* The letter of the school, already written (owner, 2026-12-23): the person reads it again, changes it if needed, and sends it
   from his own phone, or straight to the parents' application. EduSync sends nothing by itself. */
export function LetterSheet({to, phone: number, message, onClose, onPortal, onSent}: {to: string; phone: string; message: {letter: string; sms: string; portal?: string}; onClose: () => void;
  onPortal?: (text: string) => Promise<void>; onSent?: () => void}) {
  const forms: Form[] = onPortal && message.portal ? ['portal', 'letter', 'sms'] : ['letter', 'sms'];
  const [form, setForm] = useState<Form>(forms[0]), [text, setText] = useState({letter: message.letter, sms: message.sms, portal: message.portal ?? ''}), [opened, setOpened] = useState(false), [busy, setBusy] = useState(false);
  const phone = internationalDigits(number), body = encodeURIComponent(text[form]);
  const copy = () => navigator.clipboard.writeText(text[form]).then(() => { toast.success('Message copié.'); setOpened(true); }).catch(() => toast.error('Copie impossible : sélectionnez le texte à la main.'));
  const send = async () => { setBusy(true); try { await onPortal!(text.portal); } catch (e) { toast.error(friendlyError(e)); setBusy(false); } };
  return <Modal title="Message à la famille" subtitle={to} onClose={onClose}>
    <div className="ag-sheet">
      <div className="ag-dates" role="radiogroup" aria-label="Forme du message">{forms.map(k =>
        <button key={k} type="button" role="radio" aria-checked={form === k} aria-pressed={form === k} onClick={() => setForm(k)}>{LABEL[k]}</button>)}</div>
      <label>Relisez avant d’envoyer<textarea className="ag-letter" rows={form === 'letter' ? 14 : 7} maxLength={form === 'portal' ? 600 : undefined} value={text[form]} onChange={e => setText(t => ({...t, [form]: e.target.value}))}/></label>
      {form === 'portal' ? <button type="button" className="es-btn es-btn-primary ag-save" disabled={busy || text.portal.trim().length < 3} onClick={() => void send()}>{busy ? 'Envoi…' : 'Envoyer au parent'}</button>
        : phone ? <a className="es-btn es-btn-primary ag-save" aria-disabled={!text[form].trim()} href={form === 'letter' ? `https://wa.me/${phone}?text=${body}` : `sms:+${phone}?body=${body}`} onClick={() => setOpened(true)}
          {...(form === 'letter' ? {target: '_blank', rel: 'noopener'} : {})}>{form === 'letter' ? 'Ouvrir dans WhatsApp' : 'Ouvrir dans les SMS'}</a>
          : <p className="ag-hint">Aucun numéro enregistré pour cette famille : copiez le message.</p>}
      {onSent && opened && form !== 'portal' && <button type="button" className="es-btn es-btn-primary" onClick={onSent}>C’est envoyé, noter la famille contactée</button>}
      <button type="button" className="es-btn" onClick={() => void copy()}>Copier le message</button>
      <p className="ag-hint">EduSync n’envoie rien seul : c’est vous qui appuyez sur « Envoyer ».</p>
    </div>
  </Modal>;
}
