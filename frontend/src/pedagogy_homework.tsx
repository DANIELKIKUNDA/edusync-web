// « Devoirs » (owner, 2026-12-28): the teacher writes what is to be done at home, the parents of the class read it on their phone.
// Same gesture without network: it waits on this phone and leaves by itself. A mistake is withdrawn, then written again.
import React, {useEffect, useRef, useState} from 'react';
import {toast} from 'sonner';
import {giveHomework, getMyHomework, withdrawHomework, HOMEWORK_PATH, type HomeworkInput, type MyHomework} from './api';
import {isoDay, longDay, shift} from './attendance';
import {confirmAction} from './platform/dialogs';
import {friendlyError} from './platform/errors';
import {listOutbox, subscribeOutbox} from './offline/outbox';
import {Button} from './platform/ui';

type Given = MyHomework['items'][number] & {unsent?: boolean};
type Row = {status: string; path: string; body: string};

/** The next days of class proposed in one touch: never a Sunday. */
export function nextDays(today: string, n = 3): string[] {
  const out: string[] = [];
  for (let d = shift(today, 1); out.length < n; d = shift(d, 1)) if (new Date(`${d}T12:00:00`).getDay() !== 0) out.push(d);
  return out;
}
export const dayWord = (day: string, today: string) => day === shift(today, 1) ? 'demain' : longDay(day);

/** What waits on this phone shows at once: the homework written, the ones withdrawn. */
export function withUnsent(items: Given[], rows: Row[], label: (classId: string, course: string) => string, today: string): Given[] {
  const waiting = rows.filter(r => r.status === 'PENDING');
  const gone = new Set(waiting.map(r => new RegExp(`^${HOMEWORK_PATH}/([^/]+)/withdraw$`).exec(r.path)?.[1]));
  const written = waiting.filter(r => r.path === HOMEWORK_PATH).map((r, i) => { const b = JSON.parse(r.body) as HomeworkInput;
    return {...b, id: `unsent-${i}`, course_label: label(b.class_id, b.course_code), given_on: today, unsent: true}; });
  return [...written, ...items.filter(x => !gone.has(x.id))];
}

/** The homework of the teacher, shared by his classes; null as long as nobody can read it (school without the parents' portal). */
export function useHomework(token: string, label: (classId: string, course: string) => string) {
  const [data, setData] = useState<MyHomework | null>(null), [rows, setRows] = useState<Row[]>([]); const waiting = useRef(0);
  const load = () => { getMyHomework(token).then(setData).catch(() => undefined); };
  useEffect(load, [token]);
  useEffect(() => subscribeOutbox(() => { void listOutbox().then(all => {
    const mine = all.filter(r => r.path.startsWith(HOMEWORK_PATH)); setRows(mine);
    if (mine.length < waiting.current) load(); waiting.current = mine.length;
  }).catch(() => undefined); }), [token]);
  return data?.parents ? {items: withUnsent(data.items, rows, label, isoDay(new Date())), load} : null;
}

export function ClassHomework({token, cls, items, onChange}: {token: string; cls: {class_id: string; label: string; courses: {course_code: string; label: string}[]}; items: Given[]; onChange: () => void}) {
  const [open, setOpen] = useState(false); const today = isoDay(new Date());
  const mine = items.filter(x => x.class_id === cls.class_id), next = mine.filter(x => x.due_on > today).length;
  if (!open) return <Button onClick={() => setOpen(true)}>{next ? `Devoirs (${next} à faire)` : 'Donner un devoir'}</Button>;
  return <section className="hw" aria-label={`Devoirs — ${cls.label}`}>
    <Write token={token} cls={cls} today={today} onDone={onChange}/>
    {mine.length > 0 && <><h4>Devoirs donnés</h4><ul className="hw-list">{mine.map(x => <li key={x.id} className={x.due_on > today ? '' : 'over'}>
      <div><b>{x.course_label}</b><p>{x.body}</p><small>Pour {dayWord(x.due_on, today)}{x.unsent ? ' · pas encore envoyé' : ''}</small></div>
      {!x.unsent && x.due_on > today && <button type="button" className="hw-out" aria-label={`Retirer le devoir de ${x.course_label}`} onClick={() => void (async () => {
        if (!await confirmAction({title: 'Retirer ce devoir ?', message: 'Les parents ne le verront plus. Vous pourrez en écrire un autre.', confirmLabel: 'Retirer'})) return;
        try { await withdrawHomework(token, x.id); toast.success('Devoir retiré'); onChange(); } catch (e) { toast.error(friendlyError(e)); }
      })()}>Retirer</button>}</li>)}</ul></>}
    <Button variant="quiet" onClick={() => setOpen(false)}>Fermer les devoirs</Button>
  </section>;
}

function Write({token, cls, today, onDone}: {token: string; cls: {class_id: string; courses: {course_code: string; label: string}[]}; today: string; onDone: () => void}) {
  const days = nextDays(today);
  const [course, setCourse] = useState(cls.courses.length === 1 ? cls.courses[0].course_code : ''), [body, setBody] = useState(''), [due, setDue] = useState(days[0]);
  const [busy, setBusy] = useState(false), [error, setError] = useState(''); const key = useRef(crypto.randomUUID());
  const send = async () => {
    setBusy(true); setError('');
    try {
      const r = await giveHomework(token, {class_id: cls.class_id, course_code: course, body: body.trim(), due_on: due}, key.current);
      key.current = crypto.randomUUID(); setBody('');
      toast.success(r.offline_queued ? 'Devoir gardé sur ce téléphone, envoyé au retour du réseau.' : 'Devoir donné : les parents le voient.');
      if (!r.offline_queued) onDone();
    } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  };
  return <form className="hw-write" noValidate onSubmit={e => { e.preventDefault(); void send(); }}>
    <h4>Nouveau devoir</h4>
    {cls.courses.length > 1 && <label>Cours<select value={course} onChange={e => setCourse(e.target.value)}><option value="">— Choisir le cours —</option>
      {cls.courses.map(c => <option key={c.course_code} value={c.course_code}>{c.label}</option>)}</select></label>}
    <label>Ce qu’il faut faire<textarea rows={3} maxLength={500} value={body} onChange={e => setBody(e.target.value)} placeholder="Ex. : exercices 3 et 4, page 12"/></label>
    <div className="hw-days" role="group" aria-label="Pour quel jour ?"><span>Pour quel jour ?</span>
      {days.map(d => <button key={d} type="button" aria-pressed={due === d} onClick={() => setDue(d)}>{dayWord(d, today)}</button>)}
      <label>Autre jour<input type="date" min={shift(today, 1)} value={days.includes(due) ? '' : due} onChange={e => setDue(e.target.value || days[0])}/></label></div>
    {error && <p className="es-alert es-alert-bad" role="alert">{error}</p>}
    <Button type="submit" variant="primary" disabled={busy || !course || body.trim().length < 3}>{busy ? 'Envoi…' : 'Donner ce devoir'}</Button>
  </form>;
}
