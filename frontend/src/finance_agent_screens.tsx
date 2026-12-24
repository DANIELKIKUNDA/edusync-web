import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {toast} from 'sonner';
import {agentFamilies, agentToday, recordFamilyAnswer} from './api';
import {CONTACTS_PATH, isoDay, promiseDates, shortDay, withUnsent, type AgentFamilies, type AgentFamily, type AgentList, type AgentTask, type AnswerInput, type Outcome} from './finance_agent';
import {hasFinance} from './finance_module';
import {setFinanceTarget} from './finance_nav';
import {listOutbox, subscribeOutbox} from './offline/outbox';
import {Modal} from './platform/account';
import {friendlyError} from './platform/errors';
import {useLive} from './platform/live';
import {NavGlyph} from './platform/nav_icons';
import {openReceiptQueue} from './receipt_nav';
import {internationalDigits} from './unpaid_actions';
import {openUnpaid} from './unpaid_nav';
import './finance_agent.css';

const money = (v: string, c: string) => `${Number(v || 0).toLocaleString('fr-FR')} ${c === 'CDF' ? 'FC' : c}`;

/* « À faire aujourd'hui » (owner, 2026-12-23): five things at the most, each with the button that opens its screen. */
export function TodayCard({token, permissions, onOpenFinance}: {token: string; permissions: string[]; onOpenFinance: () => void}) {
  const concerned = hasFinance() && permissions.some(p => p.startsWith('finance.'));
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const load = useCallback(() => { if (concerned) agentToday(token).then(r => setTasks(r.tasks)).catch(() => {/* the home page never breaks for it */}); }, [token, concerned]);
  useEffect(load, [load]);
  useLive(['finance'], load);
  if (!tasks.length) return null;
  const open = (t: AgentTask) => {
    if (t.target === 'cash') setFinanceTarget('cash');
    else if (t.target === 'receipts') openReceiptQueue();
    else openUnpaid(t.target === 'unpaid' ? {} : {view: t.target});
    onOpenFinance();
  };
  return <section className="ag-today" aria-label="À faire aujourd’hui">
    <h3><NavGlyph g="checkCircle" size={18}/>À faire aujourd’hui</h3>
    <ul>{tasks.map(t => <li key={t.code} className={`ag-${t.tone}`}>
      <span><b>{t.title}</b><small>{t.text}</small></span>
      <button type="button" className="es-btn" onClick={() => open(t)}>{t.action}</button>
    </li>)}</ul>
  </section>;
}

const TABS: [AgentList, string, string][] = [['call', 'À contacter', 'Aucune famille à contacter. Tout est en ordre ou attend sa date.'],
  ['waiting', 'Ont promis', 'Aucune promesse en cours.'], ['dispute', 'Contestent', 'Aucune famille ne conteste.']];
const PAGE = 20;

/* « Familles à contacter »: one line per family, the most urgent first; the family's answer is noted here. */
export function FamiliesToContact({token, live, start = 'call'}: {token: string; live: number; start?: AgentList}) {
  const [data, setData] = useState<AgentFamilies | null>(null), [unsent, setUnsent] = useState<AnswerInput[]>([]);
  const [error, setError] = useState(''), [tab, setTab] = useState<AgentList>(start), [shown, setShown] = useState(PAGE), [noting, setNoting] = useState<AgentFamily | null>(null), [writing, setWriting] = useState<AgentFamily | null>(null);
  const load = useCallback(() => agentFamilies(token).then(d => { setData(d); setError(''); }).catch(e => setError(friendlyError(e))), [token]);
  useEffect(() => { void load(); }, [load, live]);
  const waiting = useRef(0);
  useEffect(() => subscribeOutbox(() => { void listOutbox().then(rows => {
    const mine = rows.filter(r => r.status === 'PENDING' && r.path === CONTACTS_PATH).map(r => JSON.parse(r.body) as AnswerInput);
    setUnsent(mine);
    if (mine.length < waiting.current) void load();             // sent: the server's list replaces ours
    waiting.current = mine.length;
  }).catch(() => undefined); }), [load]);
  const lists = useMemo(() => data && withUnsent(data, unsent), [data, unsent]);
  if (error && !lists) return <p className="recoveryFootnote" role="alert">{error}</p>;
  if (!lists) return <p className="recoveryFootnote" role="status">Chargement des familles…</p>;
  // families already tried today close the list « À contacter »: still visible, no longer in the way
  const rows = tab === 'call' ? [...lists.call, ...lists.tried] : lists[tab];
  return <section className="ag-families" aria-label="Familles à contacter">
    <div className="ag-tabs" role="tablist">{TABS.map(([k, l]) => <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => { setTab(k); setShown(PAGE); }}>{l}<b>{lists[k].length}</b></button>)}</div>
    {rows.length === 0 && <p className="ag-empty" role="status">{TABS.find(t => t[0] === tab)![2]}</p>}
    <ul className="ag-list">{rows.slice(0, shown).map(f => <FamilyRow key={f.family_id} f={f} onNote={lists.may_record ? () => setNoting(f) : undefined} onWrite={f.message ? () => setWriting(f) : undefined}/>)}</ul>
    {rows.length > shown && <button type="button" className="es-btn ag-more" onClick={() => setShown(n => n + PAGE)}>Voir la suite ({rows.length - shown})</button>}
    {writing && <LetterSheet family={writing} onClose={() => setWriting(null)}/>}
    {noting && <AnswerSheet token={token} family={noting} onClose={() => setNoting(null)} onDone={() => { setNoting(null); void load(); }}/>}
  </section>;
}

function FamilyRow({f, onNote, onWrite}: {f: AgentFamily; onNote?: () => void; onWrite?: () => void}) {
  const phone = internationalDigits(f.contact_phone);
  return <li className={f.promise_broken ? 'ag-broken' : ''}>
    <div className="ag-head"><b>{f.contact_name || f.family_name || 'Famille'}</b><strong>{f.amounts.map(a => money(a.remaining, a.currency)).join(' + ')}</strong></div>
    <p className="ag-kids">{f.children.map(c => `${c.name} (${c.class_label})`).join(' · ')}</p>
    {f.reasons.map((r, i) => <p key={r} className={i === 0 && f.answer ? 'ag-said' : 'ag-why'}>{r}</p>)}
    {f.unsent && <p className="ag-unsent">Noté sur cet appareil, envoyé au retour du réseau</p>}
    <div className="ag-acts">
      {phone ? <a className="es-btn" href={`tel:+${phone}`}><NavGlyph g="phone" size={16}/>Appeler</a> : <span className="ag-nophone">Aucun numéro enregistré</span>}
      {onWrite && <button type="button" className="es-btn" onClick={onWrite}><NavGlyph g="message" size={16}/>Écrire</button>}
      {onNote && <button type="button" className="es-btn es-btn-primary" onClick={onNote}>Noter la réponse</button>}
    </div>
  </li>;
}

/* The letter of the school, already written (owner, 2026-12-23): the person reads it again, changes it if needed, and sends it
   from his own phone. EduSync sends nothing by itself. */
function LetterSheet({family, onClose}: {family: AgentFamily; onClose: () => void}) {
  const [form, setForm] = useState<'letter' | 'sms'>('letter'), [text, setText] = useState({letter: family.message!.letter, sms: family.message!.sms});
  const phone = internationalDigits(family.contact_phone), body = encodeURIComponent(text[form]);
  const copy = () => navigator.clipboard.writeText(text[form]).then(() => toast.success('Message copié.')).catch(() => toast.error('Copie impossible : sélectionnez le texte à la main.'));
  return <Modal title="Message à la famille" subtitle={family.contact_name || family.family_name} onClose={onClose}>
    <div className="ag-sheet">
      <div className="ag-dates" role="radiogroup" aria-label="Forme du message">{([['letter', 'WhatsApp'], ['sms', 'SMS court']] as const).map(([k, l]) =>
        <button key={k} type="button" role="radio" aria-checked={form === k} aria-pressed={form === k} onClick={() => setForm(k)}>{l}</button>)}</div>
      <label>Relisez avant d’envoyer<textarea className="ag-letter" rows={form === 'letter' ? 14 : 7} value={text[form]} onChange={e => setText(t => ({...t, [form]: e.target.value}))}/></label>
      {phone ? <a className="es-btn es-btn-primary ag-save" aria-disabled={!text[form].trim()} href={form === 'letter' ? `https://wa.me/${phone}?text=${body}` : `sms:+${phone}?body=${body}`}
        {...(form === 'letter' ? {target: '_blank', rel: 'noopener'} : {})}>{form === 'letter' ? 'Ouvrir dans WhatsApp' : 'Ouvrir dans les SMS'}</a>
        : <p className="ag-hint">Aucun numéro enregistré pour cette famille : copiez le message.</p>}
      <button type="button" className="es-btn" onClick={() => void copy()}>Copier le message</button>
      <p className="ag-hint">EduSync n’envoie rien seul : c’est vous qui appuyez sur « Envoyer ».</p>
    </div>
  </Modal>;
}

const CHOICES: [Outcome, string][] = [['PROMISE', 'A promis de payer'], ['UNREACHABLE', 'Injoignable'], ['DISPUTE', 'Conteste']];

function AnswerSheet({token, family, onClose, onDone}: {token: string; family: AgentFamily; onClose: () => void; onDone: () => void}) {
  const dates = useMemo(() => promiseDates(), []);
  const [outcome, setOutcome] = useState<Outcome>('PROMISE'), [day, setDay] = useState(dates[0].day), [note, setNote] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const key = useRef(crypto.randomUUID());                      // one answer per opened sheet, even when « Enregistrer » is pressed twice
  const ready = outcome === 'PROMISE' ? !!day : outcome === 'DISPUTE' ? !!note.trim() : true;
  const save = async () => {
    setBusy(true); setError('');
    try {
      const out = await recordFamilyAnswer(token, {family_id: family.family_id, outcome, promised_on: outcome === 'PROMISE' ? day : null, note: note.trim() || null}, key.current);
      toast.success(out.offline_queued ? 'Réponse notée sur cet appareil, envoyée au retour du réseau.' : outcome === 'PROMISE' ? `Promesse notée pour le ${shortDay(day)}.` : 'Réponse notée.');
      onDone();
    } catch (e) { setError(friendlyError(e)); setBusy(false); }
  };
  return <Modal title="Réponse de la famille" subtitle={family.contact_name || family.family_name} onClose={onClose}>
    <div className="ag-sheet">
      <div className="ag-choices" role="radiogroup" aria-label="Réponse">{CHOICES.map(([k, l]) => <button key={k} type="button" role="radio" aria-checked={outcome === k} onClick={() => setOutcome(k)}>{l}</button>)}</div>
      {outcome === 'PROMISE' && <><div className="ag-dates" role="group" aria-label="Dates rapides">{dates.map(d => <button key={d.day} type="button" aria-pressed={day === d.day} onClick={() => setDay(d.day)}>{d.label}<small>{shortDay(d.day)}</small></button>)}</div>
        <label>Date promise<input type="date" value={day} min={isoDay(new Date())} onChange={e => setDay(e.target.value)}/></label></>}
      {outcome === 'UNREACHABLE' && <p className="ag-hint">La famille reviendra dans la liste demain.</p>}
      <label>{outcome === 'DISPUTE' ? 'Que conteste la famille ?' : 'Remarque (facultatif)'}<textarea rows={2} maxLength={300} value={note} onChange={e => setNote(e.target.value)}/></label>
      {error && <p className="ag-error" role="alert">{error}</p>}
      <button type="button" className="es-btn es-btn-primary ag-save" disabled={!ready || busy} onClick={() => void save()}>{busy ? 'Enregistrement…' : 'Enregistrer'}</button>
    </div>
  </Modal>;
}
