// The sentences of an answer, word for word those of backend/…/questions/domain/answer.py, analysis.py, period.py and refusals.py, for the figures
// kept on the device. contracts/QUESTION_ANSWERS.json holds questions, the copies, and what the server answers from the same figures:
// frontend/tests/questions_kept.test.ts checks that the device says the same. Money is counted in cents, in whole numbers.
import type {Answer, AnswerRow, AnswerScreen} from './questions';
import type {Fee, Question, ReadingTable, SchoolClass, Unclear} from './questions_reading';
import {plain} from './questions_words';

export const TRANCHE_SAID: Record<number, string> = {1: '1re tranche', 2: '2e tranche', 3: '3e tranche', 4: '4e tranche'};
const SHOWN = 30;
export const CUR: Record<string, string> = {CDF: 'FC', USD: 'USD'};
export type Period = {start: string; end: string; said: string};
type Amounts = Record<string, bigint>;
type ClassDue = {class_id: string; label: string; concerned: number; in_order: number; remaining: string; expected: string; collected: string};
type Unpaid = {class_id: string; enrollment_id: string; student_name: string; class_label: string; remaining: string};
export type DueReport = {classes: ClassDue[]; unpaid: Unpaid[]};
export type Pupil = {student_id: string; enrollment_id: string; class_label: string | null; name: string};
export type Charge = {fee_name: string; currency: string; net_amount: string; paid: string; balance: string; due_date: string | null};
export type Group = {female: number; male: number; total: number};
export type HeadcountRow = {section: string; label: string; active: Group; abandoned: Group; transferred: Group; deceased: Group; enrolled: Group};
type Missing = {name: string; absent_days: string[]; late_days: string[]};
export type AbsenceReport = {closed: string | null; classes: {class_id: string; label: string; called: number; present: number; absent: number; late: number; missing_calls: number; pupils: Missing[]}[]};
export type StockItem = {label: string; unit: string | null; quantity: string | number; low_threshold: string | number; out_of_stock: boolean};

export const row = (title: string, detail = '', value = '', share: number | null = null): AnswerRow => ({title, detail, value, share});
export const screen = (key: string, label: string, period_order: number | null = null, student_id: string | null = null): AnswerScreen => ({key, label, period_order, student_id, section: null});
type More = Partial<Pick<Answer, 'figures' | 'rows' | 'total_rows' | 'notes' | 'screen' | 'understood'>>;
export const answer = (sentence: string, more: More = {}): Answer => ({sentence, figures: [], rows: [], total_rows: 0, notes: [], screen: null, understood: true, lesson: false, documents: [], proposed: [], ...more});
export const lines = (all: AnswerRow[]) => ({rows: all.slice(0, SHOWN), total_rows: all.length});

// ------------------------------------------------------------------------------------------------------------ numbers and words
export function cents(v: string | number | null | undefined): bigint {
  const [whole, part = ''] = String(v ?? 0).split('.'), n = BigInt(whole.replace('-', '') || '0') * 100n + BigInt((part + '00').slice(0, 2));
  return whole.startsWith('-') ? -n : n;
}
const abs = (v: bigint) => v < 0n ? -v : v, sum = (all: bigint[]) => all.reduce((a, b) => a + b, 0n), add = (all: number[]) => all.reduce((a, b) => a + b, 0);
const spaced = (digits: string) => digits.replace(/\B(?=(\d{3})+$)/g, ' ');
export const number = (n: number) => spaced(String(n));
export const money = (v: bigint, currency: string) => `${v < 0n ? '-' : ''}${spaced(String(abs(v) / 100n))}${abs(v) % 100n ? ',' + String(abs(v) % 100n).padStart(2, '0') : ''} ${CUR[currency]}`;
const upper = (s: string) => s.slice(0, 1).toUpperCase() + s.slice(1);
const titled = (name: string) => name.split(' ').map(upper).join(' ');
const listed = (w: string[]) => w.length ? [w.slice(0, -1).join(', '), w[w.length - 1]].filter(Boolean).join(' et ') : '';
const byName = (a: string, b: string) => a < b ? -1 : a > b ? 1 : 0;
export const pupils = (n: number, gender: string | null = null) => {
  const [one, many] = gender === 'F' ? ['fille', 'filles'] : gender === 'M' ? ['garçon', 'garçons'] : ['élève', 'élèves'];
  return n ? `${number(n)} ${n < 2 ? one : many}` : `Aucun${gender === 'F' ? 'e' : ''} ${one}`;
};
export const where = (place: string, whole: boolean) => place ? (/^(primaire|secondaire)/.test(place) ? ` au ${place}` : ` en ${place}`) : whole ? '' : ' dans vos classes';
const day = (iso: string) => iso.split('-').reverse().join('/');

/** Half to the even number, as Python's Decimal. */
export function percent(part: bigint, whole: bigint): number {
  if (whole <= 0n) return 0;
  const n = part * 100n, down = n / whole, twice = (n % whole) * 2n;
  return Number(twice > whole || (twice === whole && down % 2n === 1n) ? down + 1n : down);
}
function shares(all: [string, bigint][]): [string, bigint, number][] {
  const kept = all.filter(([, v]) => v !== 0n);
  if (kept.some(([, v]) => v < 0n)) return [];
  const whole = sum(kept.map(([, v]) => v));
  return kept.sort((a, b) => a[1] === b[1] ? byName(a[0], b[0]) : b[1] > a[1] ? 1 : -1).map(([name, v]) => [name, v, percent(v, whole)]);
}
function whereToBegin(classes: ClassDue[]): [string[], number] | null {
  const owing = shares(classes.map(c => [c.label, cents(c.remaining)]));
  if (owing.length < 4) return null;
  const whole = sum(owing.map(([, v]) => v)), names: string[] = [];
  let so = 0n;
  for (const [name, v] of owing.slice(0, 3)) { so += v; names.push(name); if (so * 2n >= whole) return [names, percent(so, whole)]; }
  return null;
}

// ------------------------------------------------------------------------------------------------------------------ the days
const at = (iso: string) => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
export const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const plus = (iso: string, days: number) => { const d = at(iso); d.setDate(d.getDate() + days); return isoDay(d); };
const lastOf = (iso: string) => { const d = at(iso); return isoDay(new Date(d.getFullYear(), d.getMonth() + 1, 0)); };
const first = (iso: string) => iso.slice(0, 8) + '01';
const min = (a: string, b: string) => a < b ? a : b;

export function periodOf(q: Question, today: string, year: {start: string; end: string}, t: ReadingTable): Period | null {
  if (q.month) {
    for (let y = Number(year.start.slice(0, 4)); y <= Number(year.end.slice(0, 4)); y++) {
      const start = `${y}-${String(q.month).padStart(2, '0')}-01`, end = lastOf(start);
      if (start <= year.end && end >= year.start) return start > today ? null : {start, end: min(end, today), said: `en ${t.month_label[q.month]}`};
    }
    return null;
  }
  const monday = plus(today, -((at(today).getDay() + 6) % 7)), monthBefore = plus(first(today), -1);
  switch (q.span) {
    case 'YESTERDAY': return {start: plus(today, -1), end: plus(today, -1), said: 'hier'};
    case 'WEEK': return {start: monday, end: today, said: 'cette semaine'};
    case 'MONTH': return {start: first(today), end: today, said: 'ce mois'};
    case 'LAST_WEEK': return {start: plus(monday, -7), end: plus(monday, -1), said: 'la semaine passée'};
    case 'LAST_MONTH': return {start: first(monthBefore), end: monthBefore, said: 'le mois passé'};
    case 'YEAR': return {start: min(year.start, today), end: today, said: 'depuis la rentrée'};
    default: return {start: today, end: today, said: 'aujourd’hui'};
  }
}
/** The same length of time just before. */
export function before(q: Question, p: Period, yearStart: string, t: ReadingTable): Period | null {
  let found: Period;
  if (q.span === 'YEAR' && !q.month) return null;
  if (q.month || q.span === 'MONTH' || q.span === 'LAST_MONTH') {
    const last = plus(p.start, -1), whole = p.end === lastOf(p.end);
    found = {start: first(last), end: whole ? last : last.slice(0, 8) + String(Math.min(Number(p.end.slice(8)), Number(last.slice(8)))).padStart(2, '0'),
      said: `en ${t.month_label[Number(last.slice(5, 7))]}${whole ? '' : ', aux mêmes dates'}`};
  } else if (q.span === 'WEEK' || q.span === 'LAST_WEEK') found = {start: plus(p.start, -7), end: plus(p.end, -7), said: 'la semaine d’avant' + (q.span === 'WEEK' ? ', aux mêmes jours' : '')};
  else found = {start: plus(p.start, -1), end: plus(p.start, -1), said: 'la veille'};
  return found.end >= yearStart ? found : null;
}
export const monthNamed = (label: string, t: ReadingTable): number | undefined => { const w = plain(label).trim().split(/\s+/)[0]; return Object.prototype.hasOwnProperty.call(t.months, w) ? t.months[w] : undefined; };
/** The period of the fees that bears the name of this month; null: none, or the fees disagree. */
export function feePeriod(fees: Fee[], fee: Fee | null, month: number, t: ReadingTable): number | null {
  const orders = new Set((fee ? [fee] : fees).flatMap(f => f.periods.filter(([, label]) => monthNamed(label, t) === month).map(([order]) => order)));
  return orders.size === 1 ? [...orders][0] : null;
}

// -------------------------------------------------------------------------------------------------------------- what is owed
type Part = {concerned: number; inOrder: number; remaining: bigint; classes: ClassDue[]; unpaid: Unpaid[]};
type Parts = [string, Part][];
export const within = <T extends {class_id: string}>(all: T[], classes: SchoolClass[]) => classes.length ? all.filter(x => classes.some(c => c.id === x.class_id)) : all;
function byCurrency(reports: Record<string, DueReport>, q: Question): Parts {
  return Object.entries(reports).flatMap(([cur, r]): Parts => {
    const classes = within(r.classes, q.classes), concerned = add(classes.map(c => c.concerned));
    return concerned ? [[cur, {concerned, inOrder: add(classes.map(c => c.in_order)), remaining: sum(classes.map(c => cents(c.remaining))), classes, unpaid: within(r.unpaid, q.classes)}]] : [];
  });
}
export function owedFor(q: Question, t: ReadingTable): string {
  const part = q.tranche ? `, ${TRANCHE_SAID[q.tranche]}` : '', month = q.month ? t.month_label[q.month] : '', of = month ? ` ${'ao'.includes(month[0]) ? 'd’' : 'de '}${month}` : '';
  return q.fee ? ` pour « ${q.fee.label} »${of}${part}` : month ? ` pour ${month}` : ' sur les frais échus à ce jour';
}
const greatest = (all: Unpaid[]) => all.reduce((a, b) => cents(b.remaining) > cents(a.remaining) ? b : a);

export function unpaid(q: Question, reports: Record<string, DueReport>, whole: boolean, order: number | null, t: ReadingTable): Answer {
  const found = byCurrency(reports, q), place = where(q.place, whole), about = owedFor(q, t), go = screen('UNPAID', 'Voir « Qui n’a pas payé ? »', order), many = found.length > 1;
  if (!found.length) return answer(`Aucun frais à payer${about}${place}.`, {screen: go});
  const owing = new Map<string, {name: string; room: string; left: string[]}>();
  for (const [cur, p] of found) for (const st of p.unpaid) {
    const line = owing.get(st.enrollment_id) ?? {name: st.student_name, room: st.class_label, left: []};
    line.left.push(money(cents(st.remaining), cur)); owing.set(st.enrollment_id, line);
  }
  const left = found.filter(([, p]) => p.remaining > 0n).map(([c, p]) => money(p.remaining, c)).join(' et '), n = owing.size;
  if (q.rank === 'CLASS' && n) return classesThatOwe(found, about, place, go);
  if (q.rank === 'PUPIL' && n) {
    const said = found.filter(([, p]) => p.unpaid.length).map(([cur, p]) => { const st = greatest(p.unpaid); return `${st.student_name} (${st.class_label}), ${money(cents(st.remaining), cur)}`; }).join(' ; ');
    return answer(`Doit le plus : ${said}.`, {...lines(found.flatMap(([cur, p]) => [...p.unpaid].sort((a, b) => Number(cents(b.remaining) - cents(a.remaining))).map(st => row(st.student_name, st.class_label, money(cents(st.remaining), cur))))), screen: go});
  }
  const sentence = !n ? `Tous les élèves concernés${place} sont en ordre${about}.` : q.wanted === 'AMOUNT' ? `Il reste ${left} à recouvrer${about}${place}, chez ${pupils(n)}.`
    : `${pupils(n)}${place} ${n === 1 ? 'n’est pas' : 'ne sont pas'} en ordre${about}. Il reste ${left} à recouvrer.`;
  const tail = (cur: string) => many ? ` (${CUR[cur]})` : '', notes: string[] = [];
  for (const [cur, p] of found) {
    const begin = q.classes.length !== 1 && whereToBegin(p.classes);
    if (begin) notes.push(`Par où commencer${tail(cur)} : ${listed(begin[0])} ${begin[0].length === 1 ? 'doit' : 'doivent ensemble'} ${begin[1]} % du reste.`);
  }
  return answer(sentence, {figures: [row('Pas en ordre', '', number(n)), ...found.flatMap(([cur, p]) => [row(`En ordre${tail(cur)}`, '', number(p.inOrder)), row(`Reste à payer${tail(cur)}`, '', money(p.remaining, cur))])],
    ...lines([...owing.values()].map(x => row(x.name, x.room, x.left.join(' + ')))), notes, screen: go});
}
function classesThatOwe(found: Parts, about: string, place: string, go: AnswerScreen): Answer {
  const said: string[] = [], rows: AnswerRow[] = [];
  for (const [cur, p] of found) {
    const ranked = shares(p.classes.map(c => [c.label, cents(c.remaining)])), behind = new Map(p.classes.map(c => [c.label, c.concerned - c.in_order]));
    if (ranked.length) said.push(`${ranked[0][0]} : ${money(ranked[0][1], cur)}, soit ${ranked[0][2]} % du reste`);
    rows.push(...ranked.map(([label, left, share]) => row(label, `${pupils(behind.get(label)!)} · ${share} %`, money(left, cur), share)));
  }
  return answer(`La classe qui doit le plus${about}${place} est ${said.join(' ; ')}.`, {...lines(rows), screen: go});
}
export function inOrder(q: Question, reports: Record<string, DueReport>, whole: boolean, order: number | null, t: ReadingTable): Answer {
  const found = byCurrency(reports, q), place = where(q.place, whole), about = owedFor(q, t), go = screen('RECOVERY', 'Voir le recouvrement', order), many = found.length > 1;
  if (!found.length) return answer(`Aucun frais à payer${about}${place}.`, {screen: go});
  const said = found.map(([c, p]) => `${pupils(p.inOrder)} sur ${number(p.concerned)}${many ? ` (frais en ${CUR[c]})` : ''}`).join(' et ');
  return answer(`${said}${place} ${found.some(([, p]) => p.inOrder > 1) ? 'sont' : 'est'} en ordre${about}.`,
    {...lines(found.flatMap(([cur, p]) => p.classes.map(c => row(c.label, `${number(c.in_order)} en ordre sur ${number(c.concerned)}`, many ? CUR[cur] : '')))), screen: go});
}
export function pupilAccount(q: Question, matches: Pupil[], reports: Record<string, DueReport>, t: ReadingTable): Answer {
  const name = titled(q.name), about = owedFor(q, t), go = screen('STUDENTS', 'Ouvrir les élèves');
  if (!matches.length) return answer(`Je ne trouve aucun élève « ${name} » parmi ceux que vous suivez.`, {notes: ['Vérifiez l’orthographe du nom, ou écrivez un seul de ses noms.'], screen: go, understood: false});
  const all = matches.map(m => row(m.name, m.class_label ?? '', Object.entries(reports).flatMap(([cur, r]) => r.unpaid.filter(st => st.enrollment_id === m.enrollment_id).map(st => money(cents(st.remaining), cur))).join(' + ') || 'En ordre'));
  if (all.length > 1) return answer(`${number(all.length)} élèves portent le nom « ${name} ». Voici la situation de chacun${about}.`, {...lines(all), screen: go});
  const [one] = all;
  return answer(`${one.title}${one.detail ? ` (${one.detail})` : ''} ${one.value !== 'En ordre' ? `doit encore ${one.value}${about}` : `est en ordre${about}`}.`, {screen: screen('STUDENT', 'Ouvrir sa fiche', null, matches[0].student_id)});
}
export const whichPupil = (name: string, found: Pupil[]): Answer => answer(`${found.length} élèves portent le nom « ${titled(name)} ». Écrivez aussi son prénom ou son postnom.`,
  {...lines(found.map(p => row(p.name, p.class_label ?? ''))), understood: false});

export function pupilMonths(pupil: Pupil, charges: Charge[], today: string, t: ReadingTable): Answer {
  const months = new Map<number, Charge[]>(), go = screen('STUDENT', 'Ouvrir sa fiche', null, pupil.student_id), who = `${pupil.name}${pupil.class_label ? ` (${pupil.class_label})` : ''}`;
  for (const c of charges) { const m = monthNamed(c.fee_name, t); if (m) months.set(m, [...(months.get(m) ?? []), c]); }
  if (!months.size) return answer(`${who} n’a aucun frais par mois cette année.`, {screen: go});
  const paid: string[] = [], begun: string[] = [], due: string[] = [], rows: AnswerRow[] = [];
  for (const [month, parts] of months) {
    const label = t.month_label[month], total = (key: 'net_amount' | 'paid' | 'balance') => ['CDF', 'USD'].flatMap(cur => { const v = sum(parts.filter(p => p.currency === cur).map(p => cents(p[key]))); return v > 0n ? [money(v, cur)] : []; });
    const owed = total('net_amount'), given = total('paid'), left = total('balance'), late = parts.some(p => !!p.due_date && p.due_date.slice(0, 10) <= today && cents(p.balance) > 0n);
    let state = 'Rien à payer';
    if (owed.length && !left.length) { state = 'Payé'; paid.push(label); }
    else if (owed.length) { state = given.length ? 'Payé en partie' : late ? 'Pas payé' : 'Pas encore dû'; if (given.length) begun.push(label); if (late) due.push(label); }
    rows.push(row(upper(label), state, !owed.length ? '' : left.length ? `Reste ${left.join(' + ')}` : given.join(' + ')));
  }
  return answer(paid.length ? `${who} a payé ${number(paid.length)} mois : ${listed(paid)}.` : `${who} n’a encore payé aucun mois en entier.`, {figures: [row('Mois payés', '', number(paid.length)), row('Mois à payer maintenant', '', number(due.length))],
    rows, total_rows: rows.length, notes: [...(begun.length ? [`Payé en partie : ${listed(begun)}.`] : []), ...(due.length ? [`À payer maintenant : ${listed(due)}.`] : [])], screen: go});
}

// -------------------------------------------------------------------------------------------------------- the cash desks
function compared(now: Amounts, then: Amounts | null, past: Period | null): string {
  if (!past || !then) return '';
  const said: string[] = [];
  for (const cur of new Set([...Object.keys(now), ...Object.keys(then)])) {
    const old = then[cur] ?? 0n, fresh = now[cur] ?? 0n;
    if (!old && !fresh) continue;
    const gap = old > 0n ? percent(abs(fresh - old), old) : null;
    if (past.start === past.end || gap === null) said.push(`${upper(past.said)} : ${money(old, cur)}.`);
    else if (!gap) said.push(`C’est autant que ${past.said} (${money(old, cur)}).`);
    else said.push(`C’est ${gap} % de ${fresh > old ? 'plus' : 'moins'} ${'ae'.includes(past.said[0]) ? 'qu’' : 'que '}${past.said} (${money(old, cur)}).`);
  }
  return said.length ? ' ' + said.join(' ') : '';
}
const inCents = (amounts: Record<string, string>): Amounts => Object.fromEntries(Object.entries(amounts).map(([c, v]) => [c, cents(v)]));
const asked = (q: Question, amounts: Record<string, string>): Amounts => Object.fromEntries(Object.entries(inCents(amounts)).filter(([c]) => !q.currency || c === q.currency));
type Before = {then: Record<string, string> | null; past: Period | null};
export function received(q: Question, amounts: Record<string, string>, p: Period, {then, past}: Before, byFee: {currency: string; fee: string; amount: string}[]): Answer {
  const given = asked(q, amounts), cur = Object.keys(given), said = cur.filter(c => given[c]).map(c => money(given[c], c)).join(' et ') || money(0n, cur[0] ?? q.currency ?? 'CDF');
  return answer(`L’école a encaissé ${said}${q.fee ? ` pour « ${q.fee.label} »` : ''} ${p.said}.${compared(given, then && inCents(then), past)}`,
    {...lines(cur.flatMap(c => shares(byFee.filter(x => x.currency === c).map(x => [x.fee, cents(x.amount)])).map(([name, v, share]) => row(name, `${share} %${cur.length > 1 ? ` des ${CUR[c]}` : ''}`, money(v, c), share)))),
      notes: ['Paiements reçus, moins les annulations. Les dépenses ne sont pas déduites.'], screen: screen('CASH', 'Voir la caisse')});
}
export function spent(q: Question, amounts: Record<string, string>, p: Period, {then, past}: Before): Answer {
  const given = asked(q, amounts), said = Object.keys(given).filter(c => given[c]).map(c => money(given[c], c)).join(' et ');
  return answer((said ? `Les dépenses de caisse sont de ${said} ${p.said}.` : `Aucune dépense de caisse ${p.said}.`) + compared(given, then && inCents(then), past), {screen: screen('CASH', 'Voir la caisse')});
}

// --------------------------------------------------------------------------------------------------------------- the pupils
export const rowsOf = (q: Question, rows: HeadcountRow[]) => q.classes.length ? rows.filter(r => q.classes.some(c => c.section_label === r.section && c.label === r.label)) : rows;
export const of = (gender: string | null, g: Group) => gender === 'F' ? g.female : gender === 'M' ? g.male : g.total;
const headcounts = () => screen('HEADCOUNTS', 'Voir les effectifs');
export function headcount(q: Question, rows: HeadcountRow[], whole: boolean): Answer {
  const kept = rowsOf(q, rows), count = (g: string | null) => add(kept.map(r => of(g, r.active))), n = count(q.gender), girls = count('F'), boys = count('M'), line = (r: HeadcountRow) => row(r.label, r.section, number(of(q.gender, r.active)));
  if (q.rank === 'CLASS' && kept.length) {
    const ranked = [...kept].sort((a, b) => of(q.gender, b.active) - of(q.gender, a.active));
    return answer(`${ranked[0].label} est la classe qui a le plus de ${q.gender === 'F' ? 'filles' : q.gender === 'M' ? 'garçons' : 'monde'} : ${pupils(of(q.gender, ranked[0].active), q.gender)}.`, {...lines(ranked.map(line)), screen: headcounts()});
  }
  const unknown = q.gender ? 0 : n - girls - boys;
  return answer(`${pupils(n, q.gender)} ${n < 2 ? 'fréquente' : 'fréquentent'} l’école en ce moment${where(q.place, whole)}.`, {figures: q.gender ? [] : [row('Filles', '', number(girls)), row('Garçons', '', number(boys))],
    ...lines(kept.map(line)), notes: unknown ? [`Le sexe n’est pas indiqué pour ${pupils(unknown).toLowerCase()}.`] : [], screen: headcounts()});
}
export function classesSeen(q: Question, seen: SchoolClass[], whole: boolean): Answer {
  const kept = q.classes.length ? seen.filter(c => q.classes.some(x => x.id === c.id)) : seen;
  return answer(`${number(kept.length)} classe${kept.length > 1 ? 's' : ''}${where(q.place, whole)}.`, {...lines(kept.map(c => row(c.label, c.section_label))), screen: headcounts()});
}
export function departures(q: Question, rows: HeadcountRow[], whole: boolean): Answer {
  const kept = rowsOf(q, rows), kinds = ([['ABANDON', 'abandon', 'abandons', 'abandoned'], ['TRANSFER', 'transfert', 'transferts', 'transferred'], ['DEATH', 'décès', 'décès', 'deceased']] as const).filter(([code]) => q.events.includes(code));
  const said = kinds.map(([, one, many, key]) => { const n = add(kept.map(r => of(q.gender, r[key]))); return n ? `${number(n)} ${n > 1 ? many : one}` : `aucun ${one}`; }).join(' et ');
  const gone = (r: HeadcountRow) => add(kinds.map(([, , , key]) => of(q.gender, r[key])));
  return answer(`${upper(said)}${q.gender === 'F' ? ' (filles)' : q.gender === 'M' ? ' (garçons)' : ''} depuis le début de l’année${where(q.place, whole)}.`, {...lines(kept.filter(gone).map(r => row(r.label, r.section, number(gone(r))))), screen: headcounts()});
}
export function absences(q: Question, report: AbsenceReport, p: Period, whole: boolean): Answer {
  const place = where(q.place, whole), go = screen('ATTENDANCE', 'Voir les présences');
  if (report.closed) return answer(`Il n’y a pas classe ${p.said} : ${report.closed}.`, {screen: go});
  const kept = within(report.classes, q.classes), said: string[] = [], rows: AnswerRow[] = [];
  for (const [code, key, one, many] of [['ABSENT', 'absent_days', 'absent', 'absents'], ['LATE', 'late_days', 'en retard', 'en retard']] as const) if (q.events.includes(code)) {
    const who = kept.flatMap(c => c.pupils.filter(x => x[key].length).map(x => ({x, c})));
    said.push(who.length ? `${number(who.length)} ${who.length === 1 ? 'élève' : 'élèves'} ${who.length > 1 ? many : one}` : `aucun élève ${one}`);
    rows.push(...who.map(({x, c}) => row(x.name, c.label, x[key].length > 1 ? `${x[key].length} jours` : code === 'LATE' ? 'retard' : '')));
  }
  if (!add(kept.map(c => c.called))) return answer(`Aucun appel n’a été fait ${p.said}${place}. Je ne peux donc pas dire qui est absent.`, {screen: go});
  const missing = add(kept.map(c => c.missing_calls)), s = missing > 1 ? 's' : '';
  return answer(`${upper(said.join(' et '))} ${p.said}${place}.`, {...lines(rows), notes: missing ? [`${number(missing)} appel${s} pas encore fait${s} : le nombre peut augmenter.`] : [], screen: go});
}

// ------------------------------------------------------------------------------------------------------- staff, stock, set-up, all
export function staff(q: Question, counts: Record<string, number>, whole: boolean): Answer {
  const n = counts[q.staff ?? 'ALL'], [one, many] = ({ENSEIGNANT: ['enseignant', 'enseignants'], ADMINISTRATIF: ['agent administratif', 'agents administratifs'], OUVRIER: ['ouvrier', 'ouvriers']} as Record<string, string[]>)[q.staff ?? ''] ?? ['agent', 'agents'];
  return answer(`${n ? number(n) : 'Aucun'} ${n > 1 ? many : one} en service${whole ? '' : ' parmi ceux que vous suivez'}.`, {figures: q.staff ? [] : [row('Enseignants', '', number(counts.ENSEIGNANT)), row('Administratifs', '', number(counts.ADMINISTRATIF)),
    row('Ouvriers', '', number(counts.OUVRIER))], screen: screen('PERSONNEL', 'Voir le personnel')});
}
export function stock(items: StockItem[], total: number): Answer {
  const go = screen('STEWARDSHIP', 'Ouvrir l’intendance'), amount = (v: string | number) => { const s = String(v); return (s.includes('.') ? s.replace(/\.?0+$/, '') : s).replace('.', ','); };
  if (!total) return answer('Aucun article n’est sous son seuil d’alerte.', {screen: go});
  const out = items.filter(i => i.out_of_stock).length;
  return answer(`${number(total)} article${total > 1 ? 's' : ''} à réapprovisionner${out ? `, dont ${out} épuisé${out > 1 ? 's' : ''}` : ''}.`,
    {rows: items.slice(0, SHOWN).map(i => row(i.label, i.out_of_stock ? 'Épuisé' : `Seuil d’alerte : ${amount(i.low_threshold)}`, `${amount(i.quantity)} ${i.unit ?? ''}`.trim())), total_rows: total, screen: go});
}
export type SetupItem = {code: string; label: string; state: string; detail: string};
export function setup(items: SetupItem[]): Answer {
  const left = items.filter(i => i.state === 'TO_COMPLETE' || i.state === 'TO_CONFIRM'), go = screen('SETTINGS', 'Ouvrir les paramètres');
  if (!left.length) return answer('L’essentiel est prêt : votre école peut travailler.', {screen: go});
  return answer(`Il reste ${left.length} étape${left.length > 1 ? 's' : ''} pour votre école. Commencez par : ${left[0].label}.`, {rows: left.map(i => row(i.label, i.detail, i.state === 'TO_COMPLETE' ? 'À compléter' : 'À vérifier')), total_rows: left.length, screen: go});
}
const BRIEFING_TITLE: Record<string, string> = {RECEIVED: 'Argent encaissé', UNPAID: 'Reste à recouvrer', ABSENCES: 'Présences', DEPARTURES: 'Départs', STOCK: 'Stocks'};
export const briefing = (parts: [string, Answer][], today: string): Answer => answer(`Voici le point au ${day(today)}.`, {...lines(parts.map(([topic, a]) => row(BRIEFING_TITLE[topic], a.sentence))), notes: parts.flatMap(([topic, a]) => topic === 'UNPAID' ? a.notes : [])});

// ---------------------------------------------------------------------------------------------------------------- refusals
export function notClear(u: Unclear): Answer {
  const words = u.unknown.map(w => `« ${w} »`).join(', ');
  const said = {WORDS: `Je ne connais pas encore ${words}. Je ne veux pas vous donner un faux chiffre.`, CLASS: `Je ne trouve pas ${words} parmi les classes que vous suivez.`,
    FILTER: `Je ne sais pas encore répondre à cette question en tenant compte de ceci : ${u.unknown.join(', ')}.`, TOPIC: 'Je n’ai pas compris la question.'}[u.reason];
  return answer(said, {understood: false});
}
export const notAllowed = (label: string): Answer => answer(`Votre compte ne donne pas accès à ces informations : ${label}.`, {notes: ['Demandez à l’administrateur de votre école si vous en avez besoin.'], understood: false});
export const beyondScope = (q: Question, label: string): Answer => answer(`${upper(label)} : « ${q.place} » n’est pas dans les classes que vous suivez.`, {understood: false});
export const noPeriod = (q: Question, t: ReadingTable): Answer => answer(`Je n’ai rien pour ${q.month ? t.month_label[q.month] : 'ce mois'} dans cette année scolaire${q.fee ? `, pour « ${q.fee.label} »` : ''}.`, {understood: false});
export const noYear = (): Answer => answer('Votre école n’a pas encore d’année scolaire.', {understood: false});

/** What was read in place of what was typed is always shown. */
export const withCorrections = (a: Answer, q: Question, t: ReadingTable): Answer => q.corrected.length ? {...a, notes: [...a.notes, `J’ai lu : ${q.corrected.map(([typed, read]) => `« ${t.shown_as[read] ?? read} » pour « ${typed} »`).join(', ')}.`]} : a;
/** French spacing: a guillemet or a question mark never stands alone at the start of a line. */
export function typeset(a: Answer): Answer {
  const fix = (s: string) => s.replace(/« /g, '«\u00a0').replace(/ ([»?:;%])/g, '\u00a0$1');
  return {...a, sentence: fix(a.sentence), notes: a.notes.map(fix), rows: a.rows.map(r => ({...r, title: fix(r.title), detail: fix(r.detail)}))};
}
