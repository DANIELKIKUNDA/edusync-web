// Présences, étape 1 — l'appel (owner, 2026-12-24): types, days, and the calls still waiting on this phone. No screen here.
export type Moment = 'ENTRY' | 'EXIT';
export type Mark = 'PRESENT' | 'ABSENT' | 'LATE';
export type Figures = {rolls: number; called: number; present: number; absent: number; late: number;
  presence_rate: number | null; absence_rate: number | null; late_rate: number | null; average: number | null; average_enrolled: number | null};
export type Cover = {id: string; name: string | null; mine: boolean; until: string};
export type Excused = {id: string; reason: string; until: string; unsent?: boolean};
export type CallState = {absent: number; late: number; called: number; by: string | null; at: string; unsent?: boolean};
export type DayClass = {class_id: string; label: string; section_label: string; titular: string | null; mine: boolean; pupils: number; may_call: boolean; may_entrust: boolean; cover: Cover | null;
  moments: Moment[]; calls: Partial<Record<Moment, CallState>>};
type Dated = {day: string; today: string; closed: string | null; back_on: string | null; calendar: Record<string, string | null>};
export type DayCalls = Dated & {follows: boolean; may_configure: boolean; classes: DayClass[]; summary: Figures & {wanted: number; done: number}};
export type SheetCall = {by: string | null; at: string; marks: Record<string, Mark>; unsent?: boolean};
export type SheetPupil = {student_id: string; name: string; gender: string | null; left?: boolean};
export type ClassCall = Dated & {class: {id: string; label: string; titular: string | null}; moments: Moment[]; may_call: boolean; too_late: boolean;
  pupils: SheetPupil[]; excused: Record<string, Excused>; calls: Partial<Record<Moment, SheetCall>>};
export type CallInput = {class_id: string; day: string; moment: Moment; pupils: string[]; absent: string[]; late: string[]};
export type CorrectionInput = {class_id: string; day: string; moment: Moment; student_id: string; status: Mark; reason: string};
export type ExcuseReason = 'SICK' | 'BEREAVEMENT' | 'FAMILY' | 'PERMISSION' | 'FEES' | 'OTHER';
export type ExcuseInput = {class_id: string; student_id: string; starts_on: string; ends_on: string; reason: ExcuseReason; note: string};
export type ReportPupil = {student_id: string; name: string; absent_days: string[]; late_days: string[]; left_early: string[]; justified: Record<string, string>};
export type ReportClass = Figures & {class_id: string; label: string; section_label: string; titular: string | null; missing_calls: number; may_justify: boolean; unjustified: number; pupils: ReportPupil[]};
export type AttendanceReport = {since: string; until: string; today: string; school_days: number; closed: string | null; summary: Figures & {missing_calls: number; unjustified: number}; classes: ReportClass[]};
export type MonthRegister = {class: {id: string; label: string; titular: string | null}; month: string; today: string; columns: {day: string; moment: Moment}[];
  pupils: (Figures & {student_id: string; name: string; arrived: string | null; from_class: boolean; left: {day: string; why: string} | null; marks: (Mark | 'JUSTIFIED' | null)[]})[]; figures: Figures; since_start: Figures; twice: boolean; missing_calls: number; before_arrival: number; not_counted: number; months: (Figures & {month: string; since_start: Figures})[]; year: Figures};
export type SchoolDaysSettings = {saturday: boolean; twice: string[]; may_twice: string[]; days_off: {id: string; label: string; starts_on: string; ends_on: string}[];
  year_start: string; year_end: string; holidays_to_add: {label: string; day: string}[]; may_configure: boolean};

export const CALLS_PATH = '/api/v1/pedagogy/attendance/calls';
export const CORRECTIONS_PATH = '/api/v1/pedagogy/attendance/corrections';
export const EXCUSES_PATH = '/api/v1/pedagogy/attendance/excuses';
export const REASONS: [ExcuseReason, string][] = [['SICK', 'Maladie'], ['BEREAVEMENT', 'Deuil'], ['FAMILY', 'Raison familiale'], ['PERMISSION', 'Permission de la direction'], ['FEES', 'Renvoi pour frais'], ['OTHER', 'Autre motif']];
export const MOMENT_LABEL: Record<Moment, string> = {ENTRY: 'Entrée', EXIT: 'Sortie'};

const at = (iso: string) => new Date(`${iso}T12:00:00`);
export const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const shift = (iso: string, n: number) => { const d = at(iso); d.setDate(d.getDate() + n); return isoDay(d); };
export const longDay = (iso: string) => at(iso).toLocaleDateString('fr-FR', {weekday: 'long', day: 'numeric', month: 'long'});
export const shortDay = (iso: string) => at(iso).toLocaleDateString('fr-FR', {weekday: 'short', day: 'numeric'});
export const monthName = (month: string) => at(`${month}-01`).toLocaleDateString('fr-FR', {month: 'long', year: 'numeric'});
export const shiftMonth = (month: string, n: number) => { const d = at(`${month}-01`); d.setMonth(d.getMonth() + n); return isoDay(d).slice(0, 7); };
/** Monday to Saturday of the week of that day. */
export const weekOf = (iso: string) => { const monday = shift(iso, -((at(iso).getDay() + 6) % 7)); return {since: monday, until: shift(monday, 5)}; };
export const percent = (x: number | null) => x === null ? '—' : `${x.toLocaleString('fr-FR', {maximumFractionDigits: 1})} %`;
export const many = (n: number, one: string, more = `${one}s`) => `${n} ${n > 1 ? more : one}`;

/** The phone opens yesterday's copy without network: the pupils stay, yesterday's calls do not pass for today's. */
export function forToday<T extends DayCalls | ClassCall>(data: T, today: string): T {
  if (data.day === today || data.day !== data.today) return data;       // fresh, or a past day asked on purpose
  const known = today in data.calendar;
  const next = Object.keys(data.calendar).sort().find(d => d > today && data.calendar[d] === null) ?? null;
  const closed = known ? data.calendar[today] : null;
  const base = {...data, day: today, today, closed, back_on: closed ? next : null};
  return ('classes' in data ? {...base, classes: data.classes.map(c => ({...c, calls: {}}))} : {...base, calls: {}, excused: Object.fromEntries(Object.entries(data.excused).filter(([, e]) => e.until >= today))}) as T;
}

export type Unsent = {calls: CallInput[]; corrections: CorrectionInput[]; excuses: ExcuseInput[]};
export function unsentOf(rows: {status: string; path: string; body: string}[]): Unsent {
  const pick = <T,>(path: string) => rows.filter(r => r.status === 'PENDING' && r.path === path).map(r => JSON.parse(r.body) as T);
  return {calls: pick<CallInput>(CALLS_PATH), corrections: pick<CorrectionInput>(CORRECTIONS_PATH), excuses: pick<ExcuseInput>(EXCUSES_PATH)};
}

/** A call made without network shows at once in the list of the day. */
export function dayWithUnsent(data: DayCalls, u: Unsent): DayCalls {
  const classes = data.classes.map(c => {
    const mine = u.calls.filter(x => x.class_id === c.class_id && x.day === data.day && !c.calls[x.moment]);
    if (!mine.length) return c;
    const calls = {...c.calls};
    for (const x of mine) calls[x.moment] = {absent: x.absent.length, late: x.late.length, called: x.pupils.length, by: null, at: '', unsent: true};
    return {...c, calls};
  });
  const states = classes.flatMap(c => c.moments.map(m => c.calls[m]).filter(Boolean) as CallState[]);
  const sum = (k: 'absent' | 'late' | 'called') => states.reduce((n, s) => n + s[k], 0);
  return {...data, classes, summary: {...data.summary, wanted: data.closed ? 0 : classes.reduce((n, c) => n + c.moments.length, 0),
    done: data.closed ? 0 : states.length, absent: sum('absent'), late: sum('late'), called: sum('called'), present: sum('called') - sum('absent')}};
}

export function sheetWithUnsent(data: ClassCall, u: Unsent): ClassCall {
  const calls = {...data.calls}; const here = (x: {class_id: string; day: string}) => x.class_id === data.class.id && x.day === data.day;
  for (const x of u.calls.filter(here)) if (!calls[x.moment]) calls[x.moment] = {by: null, at: '', unsent: true,
    marks: Object.fromEntries(x.pupils.map(p => [p, x.absent.includes(p) ? 'ABSENT' : x.late.includes(p) ? 'LATE' : 'PRESENT']))};
  for (const x of u.corrections.filter(here)) { const c = calls[x.moment]; if (c) calls[x.moment] = {...c, unsent: true, marks: {...c.marks, [x.student_id]: x.status}}; }
  const excused = {...data.excused};
  for (const x of u.excuses) if (x.class_id === data.class.id && x.starts_on <= data.day && x.ends_on >= data.day) excused[x.student_id] = {id: '', reason: reasonText(x), until: x.ends_on, unsent: true};
  return {...data, calls, excused};
}
export const reasonText = (x: ExcuseInput) => { const label = REASONS.find(r => r[0] === x.reason)![1]; return x.reason === 'OTHER' && x.note ? x.note : x.note ? `${label} (${x.note})` : label; };

/** Before the teacher touches anything: everybody is present, except who is already excused that day or was absent this morning. */
export function expected(data: ClassCall, moment: Moment, student: string): Mark {
  return data.excused[student] || (moment === 'EXIT' && data.calls.ENTRY?.marks[student] === 'ABSENT') ? 'ABSENT' : 'PRESENT';
}

/** The quick call: « 12 », « 3 12 45 » (the numbers of the list) or the first letters of any name. */
export type Numbered = SheetPupil & {n: number};
const plain = (t: string) => t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
export function findPupils(pupils: Numbered[], query: string): Numbered[] {
  const words = plain(query).split(/[\s,;.]+/).filter(Boolean);
  if (!words.length) return [];
  if (words.every(w => /^\d+$/.test(w))) return [...new Set(words.map(Number))].map(n => pupils.find(p => p.n === n)).filter((p): p is Numbered => !!p);
  return pupils.filter(p => { const names = plain(p.name).split(/[\s'-]+/); return words.every(w => names.some(x => x.startsWith(w))); }).slice(0, 8);
}

/** What to do first: the calls still missing, his own classes before the others. */
export const his = (c: DayClass) => c.mine || !!c.cover?.mine;
export function toCallFirst(classes: DayClass[]): DayClass[] {
  const missing = (c: DayClass) => c.may_call && c.moments.some(m => !c.calls[m]) ? 0 : 1;
  return classes.map((c, i) => ({c, i})).sort((a, b) => missing(a.c) - missing(b.c) || Number(his(b.c)) - Number(his(a.c)) || a.i - b.i).map(x => x.c);
}

/** The calculation as the teacher writes it: « 800 − 60 absences = 740 présences ; 740 ÷ 20 jours = 37 ». */
export function howComputed(f: Figures, twice: boolean): string {
  const n = (x: number) => x.toLocaleString('fr-FR');
  return `${n(f.called)} présences possibles − ${many(f.absent, 'absence')} = ${many(f.present, 'présence')} ; ${n(f.present)} ÷ ${many(f.rolls, twice ? 'appel' : 'jour')} = ${f.average ?? '—'}`;
}

/** « absent lun. 21, mar. 22 · en retard mer. 23 » — one day: no date needed. */
export function whatHappened(p: ReportPupil, oneDay: boolean): string {
  const say = (word: string, days: string[]) => days.length ? [oneDay ? word : `${word} ${days.map(shortDay).join(', ')}`] : [];
  const why = [...new Set(Object.values(p.justified))];
  return [...say('absent', p.absent_days), ...say('en retard', p.late_days), ...say('parti avant la sortie', p.left_early), ...(why.length ? [`justifié : ${why.join(', ')}`] : [])].join(' · ');
}
/** The days still without a reason, first and last. */
export function toJustify(p: ReportPupil): {from: string; to: string} | null {
  const days = [...p.absent_days, ...p.left_early].filter(d => !p.justified[d]).sort();
  return days.length ? {from: days[0], to: days[days.length - 1]} : null;
}

// ---- « Élèves à suivre » (owner, 2026-12-25)
export type How = 'CALL' | 'MESSAGE' | 'MEETING' | 'UNREACHABLE';
export type FamilyMessage = {letter: string; sms: string; portal?: string};
export type WatchedPupil = {student_id: string; name: string; class_id: string; class_label: string; signs: {code: string; text: string}[]; to_contact: boolean;
  contact: {on: string; how: string; note: string; by: string | null; unsent?: boolean} | null; may_contact: boolean; told_on?: string | null; justify: {from: string; to: string} | null;
  family: {name: string; phone: string; portal: boolean} | null; message: FamilyMessage | null};
export type WatchList = {today: string; items: WatchedPupil[]};
export type ContactInput = {class_id: string; student_id: string; how: How; note: string};
export const CONTACTS_PATH = '/api/v1/pedagogy/attendance/contacts';
export const HOW: [How, string][] = [['CALL', 'Je l’ai appelée'], ['MESSAGE', 'J’ai envoyé un message'], ['MEETING', 'Elle est venue à l’école'], ['UNREACHABLE', 'Personne n’a répondu']];
const DONE: Record<How, string> = {CALL: 'Appelée', MESSAGE: 'Message envoyé', MEETING: 'Reçue à l’école', UNREACHABLE: 'Injoignable'};

/** A contact noted without network moves the pupil at once. */
export function watchWithUnsent(data: WatchList, unsent: ContactInput[]): WatchList {
  return {...data, items: data.items.map(p => { const mine = unsent.filter(x => x.student_id === p.student_id).pop();
    return mine ? {...p, to_contact: false, contact: {on: data.today, how: DONE[mine.how], note: mine.note, by: null, unsent: true}} : p; })};
}
