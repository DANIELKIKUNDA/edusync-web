import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {toast} from 'sonner';
import {addDayOff, addLegalHolidays, attendanceCallers, attendanceDay, attendanceRegister, attendanceReport, attendanceSettings, classCall, correctCall, entrustCalls, justifyAbsence, makeCall, saveSchoolDays, takeCallsBack, withdrawDayOff, withdrawExcuse} from './api';
import {MOMENT_LABEL, REASONS, dayWithUnsent, expected, findPupils, forToday, his, howComputed, isoDay, longDay, many, monthName, percent, sheetWithUnsent, shift, shiftMonth, shortDay, toCallFirst, toJustify, unsentOf, weekOf, whatHappened,
  type AttendanceReport, type ClassCall, type DayCalls, type DayClass, type ExcuseReason, type Mark, type Moment, type MonthRegister, type Numbered, type SchoolDaysSettings, type Unsent} from './attendance';
import {listOutbox, subscribeOutbox} from './offline/outbox';
import {Modal} from './platform/account';
import {friendlyError} from './platform/errors';
import {useLive} from './platform/live';
import {useBackLayer} from './platform/mobile_back';
import {NavGlyph} from './platform/nav_icons';
import {Button, EmptyState, Skeleton} from './platform/ui';
import './attendance.css';

/* Présences, étape 1 (owner, 2026-12-24). Everybody is present: the titular touches only the absent and the late ones, then
   « Appel terminé ». Same screen without network. The direction sees the missing calls, the names and the rates. */

const NOTHING: Unsent = {calls: [], corrections: [], excuses: []};
const today = () => isoDay(new Date());

/** Calls and corrections waiting on this phone; `sent` runs when the server received some. */
function useUnsent(sent: () => void): Unsent {
  const [unsent, setUnsent] = useState(NOTHING); const count = useRef(0), told = useRef(sent); told.current = sent;
  useEffect(() => subscribeOutbox(() => { void listOutbox().then(rows => {
    const u = unsentOf(rows), n = u.calls.length + u.corrections.length + u.excuses.length;
    setUnsent(u); if (n < count.current) told.current(); count.current = n;
  }).catch(() => undefined); }), []);
  return unsent;
}
const Failed = ({text, retry}: {text: string; retry: () => void}) => <div className="sc-error" role="alert"><NavGlyph g="alert" size={18}/>
  <div><b>Présences indisponibles</b><small>{text}</small></div><Button onClick={retry}>Réessayer</Button></div>;

type View = 'call' | 'report' | 'register' | 'days';
export function AttendanceArea({token, follows, configures}: {token: string; follows: boolean; configures: boolean}) {
  const [view, setView] = useState<View>('call');
  const views: [View, string][] = [['call', 'Appel'], ['report', follows ? 'Absents et retards' : 'Ma semaine'], ['register', 'Registre du mois'], ...(configures ? [['days', 'Jours d’école'] as [View, string]] : [])];
  return <div className="at">
    <div className="pg-chips at-views" role="group" aria-label="Présences">{views.map(([k, l]) => <button key={k} type="button" aria-pressed={view === k} onClick={() => setView(k)}>{l}</button>)}</div>
    {view === 'call' && <Calls token={token} onDays={configures ? () => setView('days') : undefined}/>}
    {view === 'report' && <Report token={token}/>}
    {view === 'register' && <Register token={token}/>}
    {view === 'days' && <SchoolDays token={token}/>}
  </div>;
}

function Stepper({label, onBack, onNext, back, next}: {label: string; onBack: () => void; onNext?: () => void; back: string; next: string}) {
  return <div className="at-step"><button type="button" aria-label={back} onClick={onBack}>‹</button><b aria-live="polite">{label}</b>
    <button type="button" aria-label={next} disabled={!onNext} onClick={onNext}>›</button></div>;
}
const Closed = ({why, back}: {why: string; back: string | null}) => <div className="at-closed" role="status"><NavGlyph g="calendar" size={22}/>
  <div><b>{why} : pas d’appel</b>{back && <small>Prochain jour de classe : {longDay(back)}.</small>}</div></div>;

// ------------------------------------------------------------------------------------------------ the calls of the day
function Calls({token, onDays}: {token: string; onDays?: () => void}) {
  const [day, setDay] = useState(today()); const [data, setData] = useState<DayCalls | null>(null); const [error, setError] = useState('');
  const [open, setOpen] = useState<null | {id: string; moment: Moment}>(null);
  const [replacing, setReplacing] = useState<DayClass | null>(null);
  const load = useCallback(() => { attendanceDay(token, day === today() ? undefined : day).then(d => { setData(forToday(d, day)); setError(''); }).catch(e => setError(friendlyError(e))); }, [token, day]);
  useEffect(() => { setData(null); load(); }, [load]);
  useLive(['pedagogy'], load);
  const unsent = useUnsent(load);
  useBackLayer(!!open, () => setOpen(null));
  // never the calls of one day under the date of another (day just changed, or a late answer)
  const shown = useMemo(() => data && data.day === day ? dayWithUnsent(data, unsent) : null, [data, day, unsent]);
  if (open) return <CallSheet token={token} classId={open.id} day={day} moment={open.moment} onClose={() => { setOpen(null); load(); }}/>;
  const s = shown?.summary;
  return <>
    <Stepper label={day === today() ? `Aujourd’hui, ${longDay(day)}` : longDay(day)} back="Jour précédent" next="Jour suivant" onBack={() => setDay(d => shift(d, -1))}
      onNext={day < today() ? () => setDay(d => shift(d, 1)) : undefined}/>
    {error && !shown && <Failed text={error} retry={load}/>}
    {!error && !shown && <Skeleton lines={5}/>}
    {shown?.closed && <Closed why={shown.closed} back={shown.back_on}/>}
    {shown && !shown.closed && !shown.classes.length && <EmptyState icon="users" title="Aucune classe pour vous" text="L’appel est fait par le titulaire de la classe. Demandez à la direction de vous nommer titulaire (Pédagogie › Enseignants)."/>}
    {shown && s && !shown.closed && shown.classes.length > 1 && <div className="pg-summary" aria-label="Résumé du jour">
      <div className={s.done === s.wanted ? 'pg-ok' : 'pg-warn'}><b>{s.done}/{s.wanted}</b><small>appels faits</small></div>
      <div><b>{s.present}</b><small>{s.present > 1 ? 'présents' : 'présent'}</small></div>
      <div className={s.absent ? 'pg-warn' : ''}><b>{s.absent}</b><small>{s.absent > 1 ? 'absents' : 'absent'}</small></div>
      <div><b>{s.late}</b><small>en retard</small></div></div>}
    {shown && !shown.closed && <ul className="at-classes">{toCallFirst(shown.classes).map(c => <ClassLine key={c.class_id} c={c} onReplace={c.may_entrust && day === today() ? () => setReplacing(c) : undefined} onOpen={moment => { setOpen({id: c.class_id, moment}); window.scrollTo({top: 0}); }}/>)}</ul>}
    {shown && onDays && <button type="button" className="at-link" onClick={onDays}>Jour férié, congé ou école fermée ? Réglez les jours d’école</button>}
    {replacing && <CoverSheet token={token} c={replacing} onClose={() => setReplacing(null)} onDone={() => { setReplacing(null); load(); }}/>}
  </>;
}

function ClassLine({c, onOpen, onReplace}: {c: DayClass; onOpen: (m: Moment) => void; onReplace?: () => void}) {
  const two = c.moments.length > 1;
  return <li className={c.moments.every(m => c.calls[m]) ? 'at-done' : ''}>
    <span className="at-name"><b>{c.label}</b><small>{many(c.pupils, 'élève')}{c.titular ? ` · titulaire : ${c.mine ? 'vous' : c.titular}` : ' · sans titulaire'}</small>
      {c.cover && <small className="at-cover">{c.cover.mine ? 'Vous remplacez le titulaire' : `Remplacé par ${c.cover.name ?? 'un collègue'}`} jusqu’au {longDay(c.cover.until)}</small>}</span>
    <span className="at-moments">{c.moments.map(m => { const x = c.calls[m]; const name = two ? `${MOMENT_LABEL[m]} : ` : '';
      return <span key={m} className="at-moment">
        <small>{name}{x ? `${x.absent || x.late ? [x.absent && many(x.absent, 'absent'), x.late && `${x.late} en retard`].filter(Boolean).join(', ') : 'tous présents'}${x.unsent ? ' · gardé sur ce téléphone' : ''}` : 'appel pas encore fait'}</small>
        {(x || c.may_call) && <Button variant={x ? 'secondary' : 'primary'} aria-label={`${x ? 'Voir l’appel' : 'Faire l’appel'}${two ? ` (${MOMENT_LABEL[m].toLowerCase()})` : ''} — ${c.label}`} onClick={() => onOpen(m)}>{x ? 'Voir l’appel' : 'Faire l’appel'}</Button>}
      </span>; })}
      {onReplace && <button type="button" className="at-link" aria-label={`${c.cover ? 'Changer le remplaçant' : 'Titulaire absent ?'} — ${c.label}`} onClick={onReplace}>{c.cover ? 'Changer ou retirer le remplaçant' : c.titular ? 'Titulaire absent ? Confier l’appel' : 'Confier l’appel à un enseignant'}</button>}</span>
  </li>;
}

/** The titular is absent: the direction gives his calls to a colleague, today or for several days. */
function CoverSheet({token, c, onClose, onDone}: {token: string; c: DayClass; onClose: () => void; onDone: () => void}) {
  const [people, setPeople] = useState<{membership_id: string; name: string}[] | null>(null), [who, setWho] = useState(''), [until, setUntil] = useState(today()), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  useEffect(() => { attendanceCallers(token).then(r => setPeople(r.people)).catch(e => setError(friendlyError(e))); }, [token]);
  async function run(work: () => Promise<unknown>, ok: string) { setBusy(true); try { await work(); toast.success(ok); onDone(); } catch (e) { toast.error(friendlyError(e)); setBusy(false); } }
  const name = people?.find(p => p.membership_id === who)?.name;
  return <Modal title={`Confier l’appel — ${c.label}`} subtitle={c.titular ? `Titulaire : ${c.titular}` : 'Sans titulaire'} onClose={onClose}><form className="at-fix" noValidate onSubmit={e => { e.preventDefault();
    void run(() => entrustCalls(token, {class_id: c.class_id, membership_id: who, starts_on: today(), ends_on: until}), `${name} fait l’appel de ${c.label}`); }}>
    {error && <p role="alert">{error}</p>}{!people && !error && <Skeleton lines={3}/>}
    {people && <><label>Qui fait l’appel ?<select value={who} onChange={e => setWho(e.target.value)}><option value="">Choisir…</option>{people.filter(p => p.name !== c.titular).map(p => <option key={p.membership_id} value={p.membership_id}>{p.name}</option>)}</select></label>
      <div className="at-choices" role="group" aria-label="Durée">{([['Aujourd’hui', today()], ['Une semaine', shift(today(), 6)]] as const).map(([l, d]) => <button key={l} type="button" aria-pressed={until === d} onClick={() => setUntil(d)}>{l}</button>)}</div>
      <label>Jusqu’au<input type="date" min={today()} value={until} onChange={e => setUntil(e.target.value)}/></label>
      <Button type="submit" variant="primary" disabled={busy || !who || !until}>Confier l’appel</Button>
      {c.cover && <Button variant="secondary" disabled={busy} onClick={() => void run(() => takeCallsBack(token, c.cover!.id, c.class_id), 'Remplacement retiré')}>Retirer {c.cover.name ?? 'le remplaçant'}</Button>}</>}
  </form></Modal>;
}

// ------------------------------------------------------------------------------------------------ one call
const BIG_CLASS = 20;        // beyond, looking for the absent is faster than reading the list
const wayKey = (classId: string) => `edusync.call.way.${classId}`;       // remembered class by class
function readWay(classId: string): string { try { return localStorage.getItem(wayKey(classId)) || ''; } catch { return ''; } }
const draftKey = (c: string, d: string, m: string) => `edusync.call.${c}.${d}.${m}`;
function readDraft(k: string): Record<string, Mark> { try { return JSON.parse(localStorage.getItem(k) || '{}') || {}; } catch { return {}; } }
function writeDraft(k: string, v: Record<string, Mark> | null) { try { if (v) localStorage.setItem(k, JSON.stringify(v)); else localStorage.removeItem(k); } catch { /* private mode */ } }

function CallSheet({token, classId, day, moment, onClose}: {token: string; classId: string; day: string; moment: Moment; onClose: () => void}) {
  const key = draftKey(classId, day, moment);
  const [data, setData] = useState<ClassCall | null>(null), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<Record<string, Mark>>(() => readDraft(key)), [fixing, setFixing] = useState<null | {id: string; name: string; from: Mark}>(null);
  const [way, setWay] = useState(() => readWay(classId)), [query, setQuery] = useState(''); const search = useRef<HTMLInputElement>(null);
  const sendKey = useRef(crypto.randomUUID());
  const load = useCallback(() => { classCall(token, classId, day === today() ? undefined : day).then(d => { setData(forToday(d, day)); setError(''); }).catch(e => setError(friendlyError(e))); }, [token, classId, day]);
  useEffect(load, [load]);
  const unsent = useUnsent(load);
  const sheet = useMemo(() => data && sheetWithUnsent(data, unsent), [data, unsent]);
  const back = <button type="button" className="at-back" onClick={onClose}>‹ Toutes les classes</button>;
  if (error && !sheet) return <>{back}<Failed text={error} retry={load}/></>;
  if (!sheet) return <>{back}<Skeleton lines={7}/></>;
  const done = sheet.calls[moment];
  const pupils: Numbered[] = (done ? sheet.pupils.filter(p => done.marks[p.student_id]) : sheet.pupils.filter(p => !p.left)).map((p, i) => ({...p, n: i + 1}));
  const markOf = (id: string): Mark => done ? done.marks[id] : draft[id] ?? expected(sheet, moment, id);
  const put = (ids: string[], mark: Mark) => setDraft(d => { const n = {...d}; for (const id of ids) n[id] = mark; writeDraft(key, n); return n; });
  const touch = (id: string, mark: Mark) => put([id], markOf(id) === mark ? 'PRESENT' : mark);
  const quick = way ? way === 'quick' : pupils.length > BIG_CLASS;
  const choose = (w: string) => { setWay(w); setQuery(''); try { localStorage.setItem(wayKey(classId), w); } catch { /* private mode */ } };
  const found = findPupils(pupils, query), byNumber = /^[\d\s,;.]+$/.test(query.trim());
  const marked = pupils.filter(p => markOf(p.student_id) !== 'PRESENT');
  /** Marked from the search: the field empties and waits for the next one. */
  const noted = (ids: string[], mark: Mark) => { if (ids.length === 1) touch(ids[0], mark); else put(ids, mark); setQuery(''); search.current?.focus(); };
  const absent = pupils.filter(p => markOf(p.student_id) === 'ABSENT').length, late = pupils.filter(p => markOf(p.student_id) === 'LATE').length;
  const may = sheet.may_call && !sheet.closed && !sheet.too_late;
  async function finish() {
    setBusy(true);
    const ids = (m: Mark) => pupils.filter(p => markOf(p.student_id) === m).map(p => p.student_id);
    try {
      const r = await makeCall(token, {class_id: classId, day, moment, pupils: pupils.map(p => p.student_id), absent: ids('ABSENT'), late: ids('LATE')}, sendKey.current);
      writeDraft(key, null);
      toast.success(r.offline_queued ? 'Appel gardé sur ce téléphone, envoyé au retour du réseau.' : `Appel terminé : ${sheet!.class.label}`);
      onClose();
    } catch (e) { toast.error(friendlyError(e)); load(); setBusy(false); }
  }
  async function justify(id: string, name: string, reason: ExcuseReason, note: string, until: string) {
    setFixing(null);
    try {
      const r = await justifyAbsence(token, {class_id: classId, student_id: id, starts_on: day, ends_on: until, reason, note});
      toast.success(r.offline_queued ? 'Justification gardée sur ce téléphone.' : `Absence justifiée : ${name}`); if (!r.offline_queued) load();
    } catch (e) { toast.error(friendlyError(e)); }
  }
  async function unjustify(id: string, excuse: string) {
    setFixing(null);
    try { await withdrawExcuse(token, excuse, classId, id); toast.success('Justification retirée'); load(); } catch (e) { toast.error(friendlyError(e)); }
  }
  async function fix(id: string, status: Mark, reason: string) {
    setFixing(null);
    try {
      const r = await correctCall(token, {class_id: classId, day, moment, student_id: id, status, reason});
      toast.success(r.offline_queued ? 'Correction gardée sur ce téléphone.' : 'Appel corrigé'); if (!r.offline_queued) load();
    } catch (e) { toast.error(friendlyError(e)); }
  }
  const choices: [Mark, string][] = moment === 'ENTRY' ? [['ABSENT', 'Absent'], ['LATE', 'Retard']] : [['ABSENT', 'Absent']];
  const row = (p: Numbered, onMark: (id: string, m: Mark) => void = touch) => { const mark = markOf(p.student_id), excuse = sheet.excused[p.student_id];
    const state = mark === 'ABSENT' && excuse ? 'Justifié' : SAY[mark];
    return <li key={p.student_id} className={`at-${mark.toLowerCase()}`}>
      <span className="at-who"><i>{p.n}</i><b>{p.name}</b>{p.left && <small>a quitté la classe</small>}{excuse && mark === 'ABSENT' && <small className="at-why">{excuse.reason}{excuse.until > day ? `, jusqu’au ${shortDay(excuse.until)}` : ''}</small>}</span>
      {done ? may ? <button type="button" className="at-state" aria-label={`${mark === 'ABSENT' && !excuse ? 'Justifier ou corriger' : 'Corriger'} ${p.name}`} onClick={() => setFixing({id: p.student_id, name: p.name, from: mark})}>{state}</button>
        : <span className="at-state">{state}</span>
        : <span className="at-marks" role="group" aria-label={p.name}>{choices.map(([m, l]) => <button key={m} type="button" aria-pressed={mark === m} onClick={() => onMark(p.student_id, m)}>{l}</button>)}</span>}
    </li>; };
  return <section className="at-sheet" aria-label={`Appel — ${sheet.class.label}`}>
    {back}
    <header><h3>{sheet.class.label}{sheet.moments.length > 1 ? ` · ${MOMENT_LABEL[moment].toLowerCase()}` : ''}</h3><small>{longDay(day)}</small></header>
    {sheet.closed ? <Closed why={sheet.closed} back={sheet.back_on}/> : <p className="at-help">{done
      ? <>Appel fait{done.by ? ` par ${done.by}` : ''}{done.at ? ` à ${done.at.slice(11, 16)}` : ''}{done.unsent ? ' · gardé sur ce téléphone, envoyé au retour du réseau' : ''}.{may ? ' Touchez un élève pour corriger ou justifier.' : ''}</>
      : sheet.too_late ? 'Plus de 7 jours : demandez au directeur de discipline ou au directeur des études de faire cet appel.'
        : may ? quick ? 'Tous les élèves sont présents. Cherchez seulement les absents et les retards.' : 'Tous les élèves sont présents. Touchez seulement les absents et les retards.' : 'L’appel n’est pas encore fait.'}</p>}
    {!sheet.closed && (done || may) && <div className="pg-chips" role="group" aria-label="Façon de faire l’appel">
      <button type="button" aria-pressed={quick} onClick={() => choose('quick')}>{done ? 'Absents et retards' : 'Chercher les absents'}</button>
      <button type="button" aria-pressed={!quick} onClick={() => choose('list')}>Toute la liste ({pupils.length})</button></div>}
    {!sheet.closed && (done || may) && quick && <div className={done ? 'at-quick' : 'at-quick at-calling'}>
      <label>{done ? 'Chercher un élève' : 'Qui est absent ou en retard ?'}<input ref={search} type="search" autoComplete="off" autoCorrect="off" enterKeyHint="search" data-focus-top value={query} onChange={e => setQuery(e.target.value)} placeholder="Nom, ou numéros : 3 12 45"/></label>
      {!done && byNumber && found.length > 1 && <Button variant="primary" onClick={() => noted(found.map(p => p.student_id), 'ABSENT')}>Noter ces {found.length} élèves absents</Button>}
      {query.trim() && !found.length && <p className="at-help" role="status">Aucun élève trouvé.</p>}
      {found.length > 0 && <ol className="at-pupils" aria-label="Élèves trouvés">{found.map(p => row(p, done ? undefined : (id, m) => noted([id], m)))}</ol>}
      {query.trim() && <Button variant="secondary" onClick={() => { setQuery(''); search.current?.focus(); }}>Effacer la recherche</Button>}
      {!query.trim() && (marked.length ? <ol className="at-pupils" aria-label="Absents et retards">{marked.map(p => row(p))}</ol> : <p className="at-help" role="status">{done ? 'Tous présents et à l’heure.' : 'Personne n’est noté absent.'}</p>)}
    </div>}
    {!sheet.closed && (done || may) && !quick && <ol className="at-pupils">{pupils.map(p => row(p))}</ol>}
    {!sheet.closed && !done && may && pupils.length > 0 && !query.trim() && <div className="at-bar" role="region" aria-label="Terminer l’appel">
      <span>{many(pupils.length - absent, 'présent')}{late > 0 && `, dont ${late} en retard`} · {many(absent, 'absent')}</span>
      <Button variant="primary" disabled={busy} onClick={() => void finish()}>{busy ? 'Enregistrement…' : absent + late ? 'Appel terminé' : 'Tous présents, appel terminé'}</Button></div>}
    {fixing && <FixSheet pupil={fixing} moment={moment} day={day} excuse={sheet.excused[fixing.id]} onClose={() => setFixing(null)} onFix={(m, why) => void fix(fixing.id, m, why)}
      onJustify={(r, note, until) => void justify(fixing.id, fixing.name, r, note, until)} onUnjustify={x => void unjustify(fixing.id, x)}/>}
  </section>;
}
const SAY: Record<Mark, string> = {PRESENT: 'Présent', ABSENT: 'Absent', LATE: 'En retard'};

/** The reason is already written: one touch corrects. An absence is justified in the same place. */
function FixSheet({pupil, moment, day, excuse, onClose, onFix, onJustify, onUnjustify}: {pupil: {name: string; from: Mark}; moment: Moment; day: string; excuse?: {id: string; reason: string}; onClose: () => void;
  onFix: (m: Mark, why: string) => void; onJustify: (r: ExcuseReason, note: string, until: string) => void; onUnjustify: (id: string) => void}) {
  const all: [Mark, string, string][] = [['LATE', 'Il est arrivé en retard', 'Arrivé en retard'], ['PRESENT', 'Il était présent (erreur)', 'Erreur : élève présent'],
    ['ABSENT', 'Il était absent (erreur)', 'Erreur : élève absent']];
  return <Modal title={pupil.name} subtitle={`Noté : ${SAY[pupil.from].toLowerCase()}${excuse && pupil.from === 'ABSENT' ? ` · justifié : ${excuse.reason}` : ''}`} onClose={onClose}>
    {pupil.from === 'ABSENT' && !excuse && <JustifyForm from={day} to={day} onSave={onJustify}/>}
    <div className="at-fix">{pupil.from === 'ABSENT' && <h4>Corriger l’appel</h4>}
      {all.filter(([m]) => m !== pupil.from && (moment === 'ENTRY' || m !== 'LATE')).map(([m, l, why]) => <button key={m} type="button" className="es-btn" onClick={() => onFix(m, why)}>{l}</button>)}
      {excuse?.id && pupil.from === 'ABSENT' && <button type="button" className="es-btn" onClick={() => onUnjustify(excuse.id)}>Retirer la justification</button>}
      <p>L’ancien état reste dans l’historique, avec votre nom.</p></div>
  </Modal>;
}

/** Why he is absent: one touch for the reason, the days are already filled. */
function JustifyForm({from, to, onSave}: {from: string; to: string; onSave: (r: ExcuseReason, note: string, until: string) => void}) {
  const [reason, setReason] = useState<ExcuseReason | ''>(''), [note, setNote] = useState(''), [until, setUntil] = useState(to);
  return <form className="at-fix" noValidate onSubmit={e => { e.preventDefault(); if (reason) onSave(reason, note.trim(), until || to); }}>
    <h4>Justifier l’absence</h4>
    <div className="at-choices" role="radiogroup" aria-label="Motif de l’absence">{REASONS.map(([k, l]) => <button key={k} type="button" role="radio" aria-checked={reason === k} onClick={() => setReason(k)}>{l}</button>)}</div>
    {reason && <><label>{reason === 'OTHER' ? 'Quel motif ?' : 'Précision (facultatif)'}<input value={note} maxLength={200} onChange={e => setNote(e.target.value)} placeholder="Ex. : billet du médecin"/></label>
      <label>Absent jusqu’au<input type="date" min={from} value={until} onChange={e => setUntil(e.target.value)}/></label>
      <Button type="submit" variant="primary" disabled={reason === 'OTHER' && note.trim().length < 3}>Justifier l’absence</Button></>}
  </form>;
}

// ------------------------------------------------------------------------------------------------ absent and late pupils
function Report({token}: {token: string}) {
  const [span, setSpan] = useState<'day' | 'week'>('day'), [day, setDay] = useState(today()), [only, setOnly] = useState<'all' | 'absent' | 'late' | 'why'>('all');
  const [data, setData] = useState<AttendanceReport | null>(null), [error, setError] = useState('');
  const [why, setWhy] = useState<null | {class_id: string; id: string; name: string; from: string; to: string}>(null);
  const range = span === 'day' ? {since: day, until: day} : weekOf(day);
  const load = useCallback(() => { attendanceReport(token, range.since, range.until).then(d => { setData(d); setError(''); }).catch(e => setError(friendlyError(e))); }, [token, range.since, range.until]);
  useEffect(() => { setData(null); load(); }, [load]);
  useLive(['pedagogy'], load);
  async function justify(reason: ExcuseReason, note: string, until: string) {
    const w = why!; setWhy(null);
    try { const r = await justifyAbsence(token, {class_id: w.class_id, student_id: w.id, starts_on: w.from, ends_on: until, reason, note});
      toast.success(r.offline_queued ? 'Justification gardée sur ce téléphone.' : `Absence justifiée : ${w.name}`); load(); } catch (e) { toast.error(friendlyError(e)); }
  }
  const step = span === 'day' ? 1 : 7; const s = data?.summary;
  const classes = (data?.classes ?? []).map(c => ({...c, pupils: c.pupils.filter(p => only === 'all' || (only === 'late' ? p.late_days.length : only === 'why' ? toJustify(p) : p.absent_days.length + p.left_early.length))}));
  return <>
    <div className="pg-chips" role="group" aria-label="Durée">
      <button type="button" aria-pressed={span === 'day'} onClick={() => setSpan('day')}>Le jour</button><button type="button" aria-pressed={span === 'week'} onClick={() => setSpan('week')}>La semaine</button></div>
    <Stepper label={span === 'day' ? longDay(day) : `Du ${shortDay(range.since)} au ${longDay(range.until)}`} back={span === 'day' ? 'Jour précédent' : 'Semaine précédente'} next={span === 'day' ? 'Jour suivant' : 'Semaine suivante'}
      onBack={() => setDay(d => shift(d, -step))} onNext={range.until < today() ? () => setDay(d => { const n = shift(d, step); return n > today() ? today() : n; }) : undefined}/>
    {error && !data && <Failed text={error} retry={load}/>}{!error && !data && <Skeleton lines={6}/>}
    {data?.closed && <Closed why={data.closed} back={null}/>}
    {data && s && !data.closed && <>
      <div className="pg-summary" aria-label="Résumé">
        <div><b>{percent(s.presence_rate)}</b><small>de présence</small></div>
        <div className={s.absent ? 'pg-warn' : ''}><b>{percent(s.absence_rate)}</b><small>{many(s.absent, 'absence')}</small></div>
        <div className={s.late ? 'pg-warn' : ''}><b>{percent(s.late_rate)}</b><small>{many(s.late, 'retard')}</small></div>
        <div className={s.missing_calls ? 'pg-warn' : 'pg-ok'}><b>{s.missing_calls}</b><small>{s.missing_calls > 1 ? 'appels pas faits' : 'appel pas fait'}</small></div></div>
      <div className="pg-chips" role="group" aria-label="Qui montrer">{([['all', 'Absents et retards'], ['absent', 'Absents'], ['late', 'Retards'], ['why', `Non justifiés (${s.unjustified})`]] as const).map(([k, l]) =>
        <button key={k} type="button" aria-pressed={only === k} onClick={() => setOnly(k)}>{l}</button>)}</div>
      {only === 'why' && <p className="es-hint" data-testid="at-conduct">Une absence non justifiée après 3 jours d’école retire des points de conduite, selon le barème de l’école. Justifiée plus tard, les points reviennent, tant que la période n’est pas clôturée.</p>}
      {classes.length === 0 && <EmptyState icon="users" title="Aucune classe" text="Aucune classe avec des élèves dans votre périmètre."/>}
      <ul className="at-report">{classes.map(c => <li key={c.class_id}>
        <div className="at-report-head"><b>{c.label}</b><small>{c.rolls ? `${percent(c.presence_rate)} de présence · ${percent(c.absence_rate)} d’absence · ${percent(c.late_rate)} de retard` : 'Aucun appel'}
          {c.rolls > 0 && c.missing_calls > 0 ? ` · ${many(c.missing_calls, 'appel')} pas ${c.missing_calls > 1 ? 'faits' : 'fait'}` : ''}</small></div>
        {c.pupils.length > 0 ? <ul>{c.pupils.map(p => <li key={p.student_id}><b>{p.name}</b><small>{whatHappened(p, span === 'day')}</small>
          {c.may_justify && toJustify(p) && <Button size="sm" variant="secondary" aria-label={`Justifier ${p.name}`} onClick={() => setWhy({class_id: c.class_id, id: p.student_id, name: p.name, ...toJustify(p)!})}>Justifier</Button>}</li>)}</ul>
          : c.rolls > 0 && <p>{only === 'late' ? 'Aucun retard.' : only === 'absent' ? 'Aucun absent.' : only === 'why' ? 'Toutes les absences sont justifiées.' : 'Tous présents et à l’heure.'}</p>}
      </li>)}</ul></>}
    {why && <Modal title={why.name} subtitle={why.from === why.to ? `Absent ${longDay(why.from)}` : `Absent entre ${shortDay(why.from)} et ${longDay(why.to)}`} onClose={() => setWhy(null)}><JustifyForm from={why.from} to={why.to} onSave={(r, note, until) => void justify(r, note, until)}/></Modal>}
  </>;
}

// ------------------------------------------------------------------------------------------------ the register of a month
function Register({token}: {token: string}) {
  const [classes, setClasses] = useState<DayClass[] | null>(null), [classId, setClassId] = useState(''), [month, setMonth] = useState(today().slice(0, 7));
  const [data, setData] = useState<MonthRegister | null>(null), [error, setError] = useState('');
  useEffect(() => { attendanceDay(token).then(d => { setClasses(d.classes); setClassId(d.classes[0]?.class_id ?? ''); }).catch(e => setError(friendlyError(e))); }, [token]);
  const load = useCallback(() => { if (classId) attendanceRegister(token, classId, month).then(d => { setData(d); setError(''); }).catch(e => setError(friendlyError(e))); }, [token, classId, month]);
  useEffect(() => { setData(null); load(); }, [load]);
  if (classes && !classes.length) return <EmptyState icon="users" title="Aucune classe pour vous" text="Le registre s’ouvre pour le titulaire de la classe et pour la direction."/>;
  const f = data?.figures;
  /** Where his marks stop: from the day he left, the line only says why. */
  const stops = (p: MonthRegister['pupils'][number]) => p.left ? data!.columns.filter(c => c.day < p.left!.day).length : data!.columns.length;
  return <>
    {classes && classes.length > 1 && <label className="pt-field"><span>Classe</span><select value={classId} onChange={e => setClassId(e.target.value)}>{classes.map(c => <option key={c.class_id} value={c.class_id}>{c.label}</option>)}</select></label>}
    <Stepper label={monthName(month)} back="Mois précédent" next="Mois suivant" onBack={() => setMonth(m => shiftMonth(m, -1))} onNext={month < today().slice(0, 7) ? () => setMonth(m => shiftMonth(m, 1)) : undefined}/>
    {error && !data && <Failed text={error} retry={load}/>}{!error && !data && <Skeleton lines={6}/>}
    {data && f && <>
      <div className="pg-summary" aria-label="Moyennes">
        <div className="pg-ok"><b>{f.average ?? '—'}{f.average_enrolled !== null && <i> sur {f.average_enrolled}</i>}</b><small>élèves présents en moyenne ce mois</small></div>
        <div><b>{data.since_start.average ?? '—'}{data.since_start.average_enrolled !== null && <i> sur {data.since_start.average_enrolled}</i>}</b><small>en moyenne depuis la rentrée</small></div></div>
      {f.rolls > 0 && <p className="at-help at-how"><b>Calcul du mois.</b> {howComputed(f, data.twice)}
        {data.before_arrival > 0 && `. Absences comptées avant l’arrivée des nouveaux élèves : ${data.before_arrival}`}
        {data.not_counted > 0 && `. ${many(data.not_counted, 'élève parti', 'élèves partis')} ce mois, pas ${data.not_counted > 1 ? 'comptés' : 'compté'}`}.</p>}
      {data.missing_calls > 0 && <p className="at-help" role="status">{many(data.missing_calls, 'appel')} pas {data.missing_calls > 1 ? 'faits' : 'fait'} ce mois : la moyenne compte seulement les jours où l’appel est fait.</p>}
      {data.columns.length === 0 ? <EmptyState icon="calendar" title="Aucun appel ce mois" text="Le registre se remplit tout seul avec les appels."/> : <>
        <div className="at-table" tabIndex={0} role="region" aria-label={`Registre de ${data.class.label}, défilement horizontal`}><table data-keep-table>
          <thead><tr><th scope="col">Élève</th>{data.columns.map((c, i) => <th key={i} scope="col">{Number(c.day.slice(8))}{c.moment === 'EXIT' ? <small>sortie</small> : null}</th>)}<th scope="col">Abs.</th><th scope="col">Ret.</th><th scope="col">Prés.</th></tr></thead>
          <tbody>{data.pupils.map(p => <tr key={p.student_id}><th scope="row">{p.name}{p.arrived && <small>{p.from_class ? 'autre classe jusqu’au' : 'arrivée :'} {shortDay(p.arrived)}</small>}</th>{p.marks.slice(0, stops(p)).map((m, i) => <td key={i} className={m ? `at-${m.toLowerCase()}` : ''}>{m === 'ABSENT' ? 'A' : m === 'JUSTIFIED' ? 'J' : m === 'LATE' ? 'R' : m ? '·' : ''}</td>)}
            {p.left ? <td colSpan={data.columns.length - stops(p) + 3} className="at-left">{p.left.why} le {shortDay(p.left.day)}</td> : <><td>{p.absent}</td><td>{p.late}</td><td>{p.present}</td></>}</tr>)}</tbody>
          <tfoot><tr><th scope="row">Total</th>{data.columns.length > 0 && <td colSpan={data.columns.length}/>}<td>{f.absent}</td><td>{f.late}</td><td>{f.present}</td></tr></tfoot></table></div>
        <p className="at-help">A : absent · J : absence justifiée · R : en retard · point : présent. Un élève en retard compte comme présent.</p></>}
      {data.months.length > 0 && <section className="at-months" aria-label="Moyenne de chaque mois"><h3>Moyenne de présence, mois par mois</h3>
        <table data-keep-table><thead><tr><th scope="col">Mois</th><th scope="col">Présences</th><th scope="col">{data.twice ? 'Appels' : 'Jours'}</th><th scope="col">Moyenne</th></tr></thead>
          <tbody>{data.months.map(m => <tr key={m.month}><th scope="row">{monthName(m.month)}</th><td>{m.present.toLocaleString('fr-FR')}</td><td>{m.rolls}</td><td><b>{m.average}</b></td></tr>)}</tbody>
          <tfoot><tr><th scope="row">Moyenne générale</th><td>{data.year.present.toLocaleString('fr-FR')}</td><td>{data.year.rolls}</td><td><b>{data.year.average}</b></td></tr></tfoot></table></section>}
    </>}
  </>;
}

// ------------------------------------------------------------------------------------------------ the days of the school
const SECTION: Record<string, string> = {MATERNELLE: 'Maternelle', PRIMAIRE: 'Primaire'};
function SchoolDays({token}: {token: string}) {
  const [data, setData] = useState<SchoolDaysSettings | null>(null), [error, setError] = useState(''), [busy, setBusy] = useState(false), [adding, setAdding] = useState(false);
  const load = useCallback(() => { attendanceSettings(token).then(d => { setData(d); setError(''); }).catch(e => setError(friendlyError(e))); }, [token]);
  useEffect(load, [load]);
  async function act(run: () => Promise<SchoolDaysSettings>, ok: string) {
    setBusy(true);
    try { setData(await run()); toast.success(ok); return true; } catch (e) { toast.error(friendlyError(e)); return false; } finally { setBusy(false); }
  }
  if (error && !data) return <Failed text={error} retry={load}/>;
  if (!data) return <Skeleton lines={6}/>;
  const choose = (saturday: boolean, twice: string[]) => void act(() => saveSchoolDays(token, saturday, twice), 'Réglage enregistré');
  return <>
    <section className="at-card"><h3>L’école travaille</h3><div className="at-choices" role="radiogroup" aria-label="Jours de classe">
      {([[false, 'Du lundi au vendredi'], [true, 'Du lundi au samedi']] as const).map(([v, l]) => <button key={l} type="button" role="radio" aria-checked={data.saturday === v} disabled={busy} onClick={() => data.saturday !== v && choose(v, data.twice)}>{l}</button>)}</div></section>
    <section className="at-card"><h3>Nombre d’appels par jour</h3>{data.may_twice.map(s => { const two = data.twice.includes(s);
      return <div key={s} className="at-choice"><span>{SECTION[s] ?? s}</span><div className="at-choices" role="radiogroup" aria-label={`Appels par jour — ${SECTION[s] ?? s}`}>
        <button type="button" role="radio" aria-checked={!two} disabled={busy} onClick={() => two && choose(data.saturday, data.twice.filter(x => x !== s))}>1 fois</button>
        <button type="button" role="radio" aria-checked={two} disabled={busy} onClick={() => !two && choose(data.saturday, [...data.twice, s])}>Entrée et sortie</button></div></div>; })}
      <p className="at-help">Au secondaire : un appel par jour.</p></section>
    <section className="at-card"><h3>Congés et jours sans classe</h3>
      {data.holidays_to_add.length > 0 && <div className="pg-callout"><NavGlyph g="calendar" size={18}/><div><b>{many(data.holidays_to_add.length, 'jour férié', 'jours fériés')} à ajouter</b>
        <small>{data.holidays_to_add.map(h => `${h.label} (${h.day.slice(8)}/${h.day.slice(5, 7)})`).join(', ')}</small></div>
        <Button variant="primary" disabled={busy} onClick={() => void act(() => addLegalHolidays(token), 'Jours fériés ajoutés')}>Ajouter les jours fériés</Button></div>}
      {data.days_off.length === 0 ? <p className="at-help">Aucun congé enregistré. Ajoutez le congé de Noël, celui de Pâques et les jours où l’école ferme.</p>
        : <ul className="at-off">{data.days_off.map(d => <li key={d.id}><span><b>{d.label}</b><small>{d.starts_on === d.ends_on ? longDay(d.starts_on) : `du ${longDay(d.starts_on)} au ${longDay(d.ends_on)}`}</small></span>
          <Button size="sm" variant="secondary" disabled={busy} aria-label={`Retirer ${d.label}`} onClick={() => void act(() => withdrawDayOff(token, d.id), `${d.label} retiré`)}>Retirer</Button></li>)}</ul>}
      <Button icon="plus" onClick={() => setAdding(true)}>Ajouter un congé</Button></section>
    {adding && <DayOffSheet data={data} busy={busy} onClose={() => setAdding(false)} onSave={async (l, a, b) => { if (await act(() => addDayOff(token, l, a, b), `${l} ajouté`)) setAdding(false); }}/>}
  </>;
}

function DayOffSheet({data, busy, onClose, onSave}: {data: SchoolDaysSettings; busy: boolean; onClose: () => void; onSave: (label: string, from: string, to: string) => void}) {
  const y = Number(data.year_start.slice(0, 4)); const now = today();
  // the usual dates are written in advance; the school corrects them with its own calendar
  const usual: [string, string, string][] = [['Congé de Noël', `${y}-12-22`, `${y + 1}-01-09`], ['Congé de Pâques', '', ''], ['École fermée aujourd’hui', now, now]];
  const free = usual.filter(([l]) => !data.days_off.some(d => d.label === l && d.starts_on !== now));
  const [label, setLabel] = useState(''), [from, setFrom] = useState(''), [to, setTo] = useState('');
  return <Modal title="Ajouter un congé" subtitle="Pas d’appel pendant ces jours" onClose={onClose}><form className="at-fix" noValidate onSubmit={e => { e.preventDefault(); onSave(label, from, to || from); }}>
    <div className="at-choices" role="group" aria-label="Congés habituels">{free.map(([l, a, b]) => <button key={l} type="button" aria-pressed={label === l} onClick={() => { setLabel(l); setFrom(a); setTo(b); }}>{l}</button>)}</div>
    <label>Nom<input value={label} maxLength={80} onChange={e => setLabel(e.target.value)} placeholder="Ex. : Congé de détente"/></label>
    <div className="at-dates"><label>Premier jour<input type="date" min={data.year_start} max={data.year_end} value={from} onChange={e => { setFrom(e.target.value); if (!to || to < e.target.value) setTo(e.target.value); }}/></label>
      <label>Dernier jour<input type="date" min={from || data.year_start} max={data.year_end} value={to} onChange={e => setTo(e.target.value)}/></label></div>
    <Button type="submit" variant="primary" disabled={busy || label.trim().length < 3 || !from}>Enregistrer</Button></form></Modal>;
}

// ------------------------------------------------------------------------------------------------ home
/** Home: the titular sees « Faire l'appel » of his class, the direction how many calls are missing. Nothing on a day off. */
export function AttendanceTodayCard({token, permissions, onOpen}: {token: string; permissions: string[]; onOpen: () => void}) {
  const concerned = ['pedagogy.attendance.take', 'pedagogy.attendance.read'].some(c => permissions.includes(c));
  const [data, setData] = useState<DayCalls | null>(null);
  const load = useCallback(() => { if (concerned) attendanceDay(token).then(d => setData(forToday(d, today()))).catch(() => setData(null)); }, [token, concerned]);
  useEffect(load, [load]);
  useLive(['pedagogy'], load);
  const unsent = useUnsent(load);
  const shown = useMemo(() => data && dayWithUnsent(data, unsent), [data, unsent]);
  if (!shown || shown.closed || !shown.classes.length) return null;
  const go = () => { try { sessionStorage.setItem('edusync.pedagogy.tab', 'attendance'); } catch { /* private mode */ } onOpen(); };
  const s = shown.summary, mine = shown.classes.filter(c => his(c) && c.may_call), waiting = mine.filter(c => c.moments.some(m => !c.calls[m]));
  if (!shown.follows) return <section className="at-home" aria-label="Appel du jour"><span><b>{waiting.length ? `Appel à faire : ${waiting.map(c => c.label).join(', ')}` : 'Appel du jour terminé'}</b>
    <small>{waiting.length ? 'Touchez seulement les absents et les retards.' : `${many(s.absent, 'absent')}, ${s.late} en retard`}</small></span><Button variant={waiting.length ? 'primary' : 'secondary'} onClick={go}>{waiting.length ? 'Faire l’appel' : 'Voir l’appel'}</Button></section>;
  return <section className="at-home" aria-label="Appel du jour"><span><b>Appels du jour : {s.done} sur {s.wanted}</b><small>{s.done ? `${many(s.absent, 'absent')}, ${s.late} en retard` : 'Aucune classe n’a encore fait l’appel.'}</small></span><Button onClick={go}>Voir les présences</Button></section>;
}
