import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {toast} from 'sonner';
import {addDayOff, addLegalHolidays, attendanceDay, attendanceRegister, attendanceReport, attendanceSettings, classCall, correctCall, makeCall, saveSchoolDays, withdrawDayOff} from './api';
import {MOMENT_LABEL, dayWithUnsent, forToday, isoDay, longDay, many, monthName, percent, sheetWithUnsent, shift, shiftMonth, shortDay, toCallFirst, unsentOf, weekOf, whatHappened,
  type AttendanceReport, type ClassCall, type DayCalls, type DayClass, type Mark, type Moment, type MonthRegister, type SchoolDaysSettings, type Unsent} from './attendance';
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

const NOTHING: Unsent = {calls: [], corrections: []};
const today = () => isoDay(new Date());

/** Calls and corrections waiting on this phone; `sent` runs when the server received some. */
function useUnsent(sent: () => void): Unsent {
  const [unsent, setUnsent] = useState(NOTHING); const count = useRef(0), told = useRef(sent); told.current = sent;
  useEffect(() => subscribeOutbox(() => { void listOutbox().then(rows => {
    const u = unsentOf(rows), n = u.calls.length + u.corrections.length;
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
  const load = useCallback(() => { attendanceDay(token, day === today() ? undefined : day).then(d => { setData(forToday(d, day)); setError(''); }).catch(e => setError(friendlyError(e))); }, [token, day]);
  useEffect(() => { setData(null); load(); }, [load]);
  useLive(['pedagogy'], load);
  const unsent = useUnsent(load);
  useBackLayer(!!open, () => setOpen(null));
  const shown = useMemo(() => data && dayWithUnsent(data, unsent), [data, unsent]);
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
    {shown && !shown.closed && <ul className="at-classes">{toCallFirst(shown.classes).map(c => <ClassLine key={c.class_id} c={c} onOpen={moment => { setOpen({id: c.class_id, moment}); window.scrollTo({top: 0}); }}/>)}</ul>}
    {shown && onDays && <button type="button" className="at-link" onClick={onDays}>Jour férié, congé ou école fermée ? Réglez les jours d’école</button>}
  </>;
}

function ClassLine({c, onOpen}: {c: DayClass; onOpen: (m: Moment) => void}) {
  const two = c.moments.length > 1;
  return <li className={c.moments.every(m => c.calls[m]) ? 'at-done' : ''}>
    <span className="at-name"><b>{c.label}</b><small>{many(c.pupils, 'élève')}{c.titular ? ` · titulaire : ${c.mine ? 'vous' : c.titular}` : ' · sans titulaire'}</small></span>
    <span className="at-moments">{c.moments.map(m => { const x = c.calls[m]; const name = two ? `${MOMENT_LABEL[m]} : ` : '';
      return <span key={m} className="at-moment">
        <small>{name}{x ? `${x.absent || x.late ? [x.absent && many(x.absent, 'absent'), x.late && `${x.late} en retard`].filter(Boolean).join(', ') : 'tous présents'}${x.unsent ? ' · gardé sur ce téléphone' : ''}` : 'appel pas encore fait'}</small>
        {(x || c.may_call) && <Button variant={x ? 'secondary' : 'primary'} aria-label={`${x ? 'Voir l’appel' : 'Faire l’appel'}${two ? ` (${MOMENT_LABEL[m].toLowerCase()})` : ''} — ${c.label}`} onClick={() => onOpen(m)}>{x ? 'Voir l’appel' : 'Faire l’appel'}</Button>}
      </span>; })}</span>
  </li>;
}

// ------------------------------------------------------------------------------------------------ one call
const draftKey = (c: string, d: string, m: string) => `edusync.call.${c}.${d}.${m}`;
function readDraft(k: string): Record<string, Mark> { try { return JSON.parse(localStorage.getItem(k) || '{}') || {}; } catch { return {}; } }
function writeDraft(k: string, v: Record<string, Mark> | null) { try { if (v) localStorage.setItem(k, JSON.stringify(v)); else localStorage.removeItem(k); } catch { /* private mode */ } }

function CallSheet({token, classId, day, moment, onClose}: {token: string; classId: string; day: string; moment: Moment; onClose: () => void}) {
  const key = draftKey(classId, day, moment);
  const [data, setData] = useState<ClassCall | null>(null), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<Record<string, Mark>>(() => readDraft(key)), [fixing, setFixing] = useState<null | {id: string; name: string; from: Mark}>(null);
  const sendKey = useRef(crypto.randomUUID());
  const load = useCallback(() => { classCall(token, classId, day === today() ? undefined : day).then(d => { setData(forToday(d, day)); setError(''); }).catch(e => setError(friendlyError(e))); }, [token, classId, day]);
  useEffect(load, [load]);
  const unsent = useUnsent(load);
  const sheet = useMemo(() => data && sheetWithUnsent(data, unsent), [data, unsent]);
  const touch = (id: string, mark: Mark) => setDraft(d => { const n = {...d}; if (n[id] === mark) delete n[id]; else n[id] = mark; writeDraft(key, n); return n; });
  const back = <button type="button" className="at-back" onClick={onClose}>‹ Toutes les classes</button>;
  if (error && !sheet) return <>{back}<Failed text={error} retry={load}/></>;
  if (!sheet) return <>{back}<Skeleton lines={7}/></>;
  const done = sheet.calls[moment];
  const pupils = done ? sheet.pupils.filter(p => done.marks[p.student_id]) : sheet.pupils.filter(p => !p.left);
  const markOf = (id: string): Mark => done ? done.marks[id] : draft[id] ?? 'PRESENT';
  const absent = pupils.filter(p => markOf(p.student_id) === 'ABSENT').length, late = pupils.filter(p => markOf(p.student_id) === 'LATE').length;
  const may = sheet.may_call && !sheet.closed && !sheet.too_late;
  async function finish() {
    setBusy(true);
    const ids = (m: Mark) => pupils.filter(p => draft[p.student_id] === m).map(p => p.student_id);
    try {
      const r = await makeCall(token, {class_id: classId, day, moment, pupils: pupils.map(p => p.student_id), absent: ids('ABSENT'), late: ids('LATE')}, sendKey.current);
      writeDraft(key, null);
      toast.success(r.offline_queued ? 'Appel gardé sur ce téléphone, envoyé au retour du réseau.' : `Appel terminé : ${sheet!.class.label}`);
      onClose();
    } catch (e) { toast.error(friendlyError(e)); load(); setBusy(false); }
  }
  async function fix(id: string, status: Mark, reason: string) {
    setFixing(null);
    try {
      const r = await correctCall(token, {class_id: classId, day, moment, student_id: id, status, reason});
      toast.success(r.offline_queued ? 'Correction gardée sur ce téléphone.' : 'Appel corrigé'); if (!r.offline_queued) load();
    } catch (e) { toast.error(friendlyError(e)); }
  }
  const choices: [Mark, string][] = moment === 'ENTRY' ? [['ABSENT', 'Absent'], ['LATE', 'Retard']] : [['ABSENT', 'Absent']];
  return <section className="at-sheet" aria-label={`Appel — ${sheet.class.label}`}>
    {back}
    <header><h3>{sheet.class.label}{sheet.moments.length > 1 ? ` · ${MOMENT_LABEL[moment].toLowerCase()}` : ''}</h3><small>{longDay(day)}</small></header>
    {sheet.closed ? <Closed why={sheet.closed} back={sheet.back_on}/> : <p className="at-help">{done
      ? <>Appel fait{done.by ? ` par ${done.by}` : ''}{done.at ? ` à ${done.at.slice(11, 16)}` : ''}{done.unsent ? ' · gardé sur ce téléphone, envoyé au retour du réseau' : ''}.{may ? ' Touchez un élève pour corriger.' : ''}</>
      : sheet.too_late ? 'Plus de 7 jours : demandez au directeur de discipline ou au directeur des études de faire cet appel.'
        : may ? 'Tous les élèves sont présents. Touchez seulement les absents et les retards.' : 'L’appel n’est pas encore fait.'}</p>}
    {!sheet.closed && (done || may) && <ol className="at-pupils">{pupils.map((p, i) => { const mark = markOf(p.student_id);
      return <li key={p.student_id} className={`at-${mark.toLowerCase()}`}>
        <span className="at-who"><i>{i + 1}</i><b>{p.name}</b>{p.left && <small>a quitté la classe</small>}</span>
        {done ? may ? <button type="button" className="at-state" aria-label={`Corriger ${p.name}`} onClick={() => setFixing({id: p.student_id, name: p.name, from: mark})}>{SAY[mark]}</button>
          : <span className="at-state">{SAY[mark]}</span>
          : <span className="at-marks" role="group" aria-label={p.name}>{choices.map(([m, l]) => <button key={m} type="button" aria-pressed={mark === m} onClick={() => touch(p.student_id, m)}>{l}</button>)}</span>}
      </li>; })}</ol>}
    {!sheet.closed && !done && may && pupils.length > 0 && <div className="at-bar" role="region" aria-label="Terminer l’appel">
      <span>{many(pupils.length - absent, 'présent')}{late > 0 && `, dont ${late} en retard`} · {many(absent, 'absent')}</span>
      <Button variant="primary" disabled={busy} onClick={() => void finish()}>{busy ? 'Enregistrement…' : absent + late ? 'Appel terminé' : 'Tous présents, appel terminé'}</Button></div>}
    {fixing && <FixSheet pupil={fixing} moment={moment} onClose={() => setFixing(null)} onFix={(m, why) => void fix(fixing.id, m, why)}/>}
  </section>;
}
const SAY: Record<Mark, string> = {PRESENT: 'Présent', ABSENT: 'Absent', LATE: 'En retard'};

/** The reason is already written: one touch corrects. */
function FixSheet({pupil, moment, onClose, onFix}: {pupil: {name: string; from: Mark}; moment: Moment; onClose: () => void; onFix: (m: Mark, why: string) => void}) {
  const all: [Mark, string, string][] = [['LATE', 'Il est arrivé en retard', 'Arrivé en retard'], ['PRESENT', 'Il était présent (erreur)', 'Erreur : élève présent'],
    ['ABSENT', 'Il était absent (erreur)', 'Erreur : élève absent']];
  return <Modal title={`Corriger — ${pupil.name}`} subtitle={`Noté : ${SAY[pupil.from].toLowerCase()}`} onClose={onClose}>
    <div className="at-fix">{all.filter(([m]) => m !== pupil.from && (moment === 'ENTRY' || m !== 'LATE')).map(([m, l, why]) => <button key={m} type="button" className="es-btn" onClick={() => onFix(m, why)}>{l}</button>)}
      <p>L’ancien état reste dans l’historique, avec votre nom.</p></div>
  </Modal>;
}

// ------------------------------------------------------------------------------------------------ absent and late pupils
function Report({token}: {token: string}) {
  const [span, setSpan] = useState<'day' | 'week'>('day'), [day, setDay] = useState(today()), [only, setOnly] = useState<'all' | 'absent' | 'late'>('all');
  const [data, setData] = useState<AttendanceReport | null>(null), [error, setError] = useState('');
  const range = span === 'day' ? {since: day, until: day} : weekOf(day);
  const load = useCallback(() => { attendanceReport(token, range.since, range.until).then(d => { setData(d); setError(''); }).catch(e => setError(friendlyError(e))); }, [token, range.since, range.until]);
  useEffect(() => { setData(null); load(); }, [load]);
  useLive(['pedagogy'], load);
  const step = span === 'day' ? 1 : 7; const s = data?.summary;
  const classes = (data?.classes ?? []).map(c => ({...c, pupils: c.pupils.filter(p => only === 'all' || (only === 'late' ? p.late_days.length : p.absent_days.length + p.left_early.length))}));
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
      <div className="pg-chips" role="group" aria-label="Qui montrer">{([['all', 'Absents et retards'], ['absent', 'Absents'], ['late', 'Retards']] as const).map(([k, l]) =>
        <button key={k} type="button" aria-pressed={only === k} onClick={() => setOnly(k)}>{l}</button>)}</div>
      {classes.length === 0 && <EmptyState icon="users" title="Aucune classe" text="Aucune classe avec des élèves dans votre périmètre."/>}
      <ul className="at-report">{classes.map(c => <li key={c.class_id}>
        <div className="at-report-head"><b>{c.label}</b><small>{c.rolls ? `${percent(c.presence_rate)} de présence · ${percent(c.absence_rate)} d’absence · ${percent(c.late_rate)} de retard` : 'Aucun appel'}
          {c.rolls > 0 && c.missing_calls > 0 ? ` · ${many(c.missing_calls, 'appel')} pas ${c.missing_calls > 1 ? 'faits' : 'fait'}` : ''}</small></div>
        {c.pupils.length > 0 ? <ul>{c.pupils.map(p => <li key={p.student_id}><b>{p.name}</b><small>{whatHappened(p, span === 'day')}</small></li>)}</ul>
          : c.rolls > 0 && <p>{only === 'late' ? 'Aucun retard.' : only === 'absent' ? 'Aucun absent.' : 'Tous présents et à l’heure.'}</p>}
      </li>)}</ul></>}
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
  return <>
    {classes && classes.length > 1 && <label className="pt-field"><span>Classe</span><select value={classId} onChange={e => setClassId(e.target.value)}>{classes.map(c => <option key={c.class_id} value={c.class_id}>{c.label}</option>)}</select></label>}
    <Stepper label={monthName(month)} back="Mois précédent" next="Mois suivant" onBack={() => setMonth(m => shiftMonth(m, -1))} onNext={month < today().slice(0, 7) ? () => setMonth(m => shiftMonth(m, 1)) : undefined}/>
    {error && !data && <Failed text={error} retry={load}/>}{!error && !data && <Skeleton lines={6}/>}
    {data && f && <>
      <div className="pg-summary" aria-label="Moyennes">
        <div className="pg-ok"><b>{percent(f.presence_rate)}</b><small>moyenne du mois</small></div>
        <div><b>{percent(data.year.presence_rate)}</b><small>moyenne générale de l’année</small></div>
        <div><b>{f.average_present?.toLocaleString('fr-FR') ?? '—'}</b><small>présents par appel</small></div>
        <div><b>{f.rolls}</b><small>{f.rolls > 1 ? 'appels faits ce mois' : 'appel fait ce mois'}</small></div></div>
      {data.columns.length === 0 ? <EmptyState icon="calendar" title="Aucun appel ce mois" text="Le registre se remplit tout seul avec les appels."/> : <>
        <div className="at-table" tabIndex={0} role="region" aria-label={`Registre de ${data.class.label}, défilement horizontal`}><table data-keep-table>
          <thead><tr><th scope="col">Élève</th>{data.columns.map((c, i) => <th key={i} scope="col">{Number(c.day.slice(8))}{c.moment === 'EXIT' ? <small>sortie</small> : null}</th>)}<th scope="col">Abs.</th><th scope="col">Ret.</th><th scope="col">Prés.</th></tr></thead>
          <tbody>{data.pupils.map(p => <tr key={p.student_id}><th scope="row">{p.name}</th>{p.marks.map((m, i) => <td key={i} className={m ? `at-${m.toLowerCase()}` : ''}>{m === 'ABSENT' ? 'A' : m === 'LATE' ? 'R' : m ? '·' : ''}</td>)}
            <td>{p.absent}</td><td>{p.late}</td><td>{percent(p.presence_rate)}</td></tr>)}</tbody></table></div>
        <p className="at-help">A : absent · R : en retard · point : présent. Un élève en retard compte comme présent.</p></>}
      {data.months.length > 0 && <section className="at-months" aria-label="Moyenne de chaque mois"><h3>Moyenne de chaque mois</h3><ul>{data.months.map(m => <li key={m.month}><span>{monthName(m.month)}</span><b>{percent(m.presence_rate)}</b></li>)}
        <li className="at-total"><span>Moyenne générale</span><b>{percent(data.year.presence_rate)}</b></li></ul></section>}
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
  const s = shown.summary, mine = shown.classes.filter(c => c.mine && c.may_call), waiting = mine.filter(c => c.moments.some(m => !c.calls[m]));
  if (!shown.follows) return <section className="at-home" aria-label="Appel du jour"><span><b>{waiting.length ? `Appel à faire : ${waiting.map(c => c.label).join(', ')}` : 'Appel du jour terminé'}</b>
    <small>{waiting.length ? 'Touchez seulement les absents et les retards.' : `${many(s.absent, 'absent')}, ${s.late} en retard`}</small></span><Button variant={waiting.length ? 'primary' : 'secondary'} onClick={go}>{waiting.length ? 'Faire l’appel' : 'Voir l’appel'}</Button></section>;
  return <section className="at-home" aria-label="Appel du jour"><span><b>Appels du jour : {s.done} sur {s.wanted}</b><small>{s.done ? `${many(s.absent, 'absent')}, ${s.late} en retard` : 'Aucune classe n’a encore fait l’appel.'}</small></span><Button onClick={go}>Voir les présences</Button></section>;
}
