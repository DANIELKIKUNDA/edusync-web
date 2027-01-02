// The sentences of backend/…/questions/domain/answer_people.py and answer_rates.py, word for word, for the copies kept on the device.
import type {Answer, AnswerRow} from './questions';
import type {Fee, Question, ReadingTable, SchoolClass} from './questions_reading';
import {answer, cents, CUR, lines, money, monthNamed, number, of, owedFor, percent, pupils, row, rowsOf, screen, TRANCHE_SAID, where, within, type AbsenceReport, type DueReport, type HeadcountRow, type Period} from './questions_wording';

export type Person = {enrollment_id: string; class_id: string; class_label: string; gender: string | null; born: string | null; name: string};
const OLDEST = 99;
const sum = (all: bigint[]) => all.reduce((a, b) => a + b, 0n), add = (all: number[]) => all.reduce((a, b) => a + b, 0);

/** One decimal, half to the even one, as on the server. */
function tenths(part: bigint, whole: bigint): string {
  if (whole <= 0n) return '0';
  const n = part * 10n, down = n / whole, twice = (n % whole) * 2n, v = twice > whole || (twice === whole && down % 2n === 1n) ? down + 1n : down;
  return `${v / 10n}${v % 10n ? ',' + String(v % 10n) : ''}`;
}
const rate = (part: bigint | number, whole: bigint | number) => `${tenths(BigInt(part) * 100n, BigInt(whole))} %`;

export function ageOn(today: string, born: string): number { return Number(today.slice(0, 4)) - Number(born.slice(0, 4)) - (today.slice(5) < born.slice(5, 10) ? 1 : 0); }
const years = (n: number) => `${n} an${n > 1 ? 's' : ''}`;
const agesSaid = ([young, old]: [number, number]) => young === old ? years(young) : old === OLDEST ? `${young} ans et plus` : !young ? `${old} ans et moins` : `de ${young} à ${old} ans`;
const mine = (q: Question, all: Person[]) => within(all, q.classes).filter(p => !q.gender || p.gender === q.gender);
const kept = (q: Question, all: Person[], today: string) => mine(q, all).filter(p => { if (!q.ages) return true; if (!p.born) return false; const a = ageOn(today, p.born); return q.ages[0] <= a && a <= q.ages[1]; });
function withoutBirthday(q: Question, all: Person[]): string[] {
  const n = mine(q, all).filter(p => !p.born).length;
  return n ? [`La date de naissance manque pour ${pupils(n, q.gender)} : je ne peux pas ${n === 1 ? (q.gender === 'F' ? 'la' : 'le') : 'les'} compter.`] : [];
}
const age = (p: Person, today: string) => p.born ? years(ageOn(today, p.born)) : '';
const counted = <T,>(all: T[]) => { const out = new Map<T, number>(); all.forEach(x => out.set(x, (out.get(x) ?? 0) + 1)); return out; };

export function people(q: Question, all: Person[], today: string, whole: boolean): Answer {
  const found = kept(q, all, today), at = where(q.place, whole), n = found.length, who = pupils(n, q.gender);
  let rows: AnswerRow[] = found.filter(p => p.name).map(p => row(p.name, p.class_label, age(p, today)));
  if (!rows.length && n) rows = [...counted(found.map(p => p.class_label))].map(([label, k]) => row(label, '', number(k)));
  return answer(q.ages ? `${who}${at} ${!n ? 'n’a' : n < 2 ? 'a' : 'ont'} ${agesSaid(q.ages)}.` : `${who} ${n < 2 ? 'fréquente' : 'fréquentent'} l’école en ce moment${at}.`,
    {figures: q.gender || !n ? [] : [row('Filles', '', number(found.filter(p => p.gender === 'F').length)), row('Garçons', '', number(found.filter(p => p.gender === 'M').length))],
      ...lines(rows), notes: q.ages ? withoutBirthday(q, all) : [], screen: screen('STUDENTS', 'Voir les élèves')});
}
export function ages(q: Question, all: Person[], today: string, whole: boolean): Answer {
  const found = kept(q, all, today).filter(p => p.born), at = where(q.place, whole), go = screen('STUDENTS', 'Voir les élèves'), notes = withoutBirthday(q, all);
  if (!found.length) return answer(`Aucune date de naissance n’est écrite dans les dossiers${at}.`, {notes, screen: go});
  const ofAll = found.map(p => ageOn(today, p.born!)), each = [...counted(ofAll)].sort(([a], [b]) => a - b), end = (pick: (a: string, b: string) => boolean) => found.reduce((a, b) => pick(b.born!, a.born!) ? b : a);
  const line = (label: string, p: Person) => row(label, p.name ? `${p.name} (${p.class_label})` : '', age(p, today));
  return answer(`L’âge moyen est de ${tenths(BigInt(add(ofAll)), BigInt(found.length))} ans${at}. Les âges vont de ${each[0][0]} à ${each[each.length - 1][0]} ans.`,
    {figures: [line('Le plus jeune', end((b, a) => b > a)), line('Le plus âgé', end((b, a) => b < a))], ...lines(each.map(([a, n]) => row(years(a), '', pupils(n, q.gender), percent(BigInt(n), BigInt(found.length))))), notes, screen: go});
}
export function options(q: Question, classes: SchoolClass[], all: Person[], whole: boolean): Answer {
  const rooms = new Map<string, SchoolClass[]>(), at = where(q.place, whole);
  for (const c of classes) if (c.option && (!q.classes.length || q.classes.some(x => x.id === c.id))) rooms.set(c.option, [...(rooms.get(c.option) ?? []), c]);
  const n = rooms.size, s = n > 1 ? 's' : '', each = counted(all.map(p => p.class_id));
  const rows = [...rooms].sort(([a], [b]) => a < b ? -1 : 1).map(([name, r]) => row(name, `${number(r.length)} classe${r.length > 1 ? 's' : ''}`, pupils(add(r.map(c => each.get(c.id) ?? 0)))));
  return answer(n ? `${number(n)} option${s} organisée${s} cette année${at}.` : `Aucune option n’est organisée cette année${at}.`, {...lines(rows), screen: screen('HEADCOUNTS', 'Voir les effectifs')});
}
export function share(q: Question, all: Person[], today: string, whole: boolean): Answer {
  const part = kept(q, all, today).length, every = within(all, q.classes).length, at = where(q.place, whole), go = screen('HEADCOUNTS', 'Voir les effectifs');
  if (!every) return answer(`Aucun élève${at}.`, {screen: go});
  return answer(`${rate(part, every)} : ${pupils(part, q.gender)}${q.ages ? ` ${part > 1 ? 'ont' : 'a'} ${agesSaid(q.ages)}` : ''} sur ${pupils(every)}${at}.`, {notes: q.ages ? withoutBirthday(q, all) : [], screen: go});
}
export function unpaidAmong(q: Question, reports: Record<string, DueReport>, all: Person[], today: string, whole: boolean, order: number | null, t: ReadingTable): Answer {
  const who = new Map(kept(q, all, today).map(p => [p.enrollment_id, p])), at = where(q.place, whole), about = owedFor(q, t), go = screen('UNPAID', 'Voir « Qui n’a pas payé ? »', order);
  const owed = new Map<string, {name: string; room: string; left: string[]}>(), sums: [string, bigint][] = [];
  for (const [cur, r] of Object.entries(reports)) {
    const due = r.unpaid.filter(x => who.has(x.enrollment_id));
    for (const x of due) { const p = who.get(x.enrollment_id)!, line = owed.get(x.enrollment_id) ?? {name: p.name, room: p.class_label, left: []}; line.left.push(money(cents(x.remaining), cur)); owed.set(x.enrollment_id, line); }
    if (due.length) sums.push([cur, sum(due.map(x => cents(x.remaining)))]);
  }
  const n = owed.size, notes = q.ages ? withoutBirthday(q, all) : [], of_ = q.ages ? ` de ${agesSaid(q.ages).replace(/^de /, '')}` : '';
  if (!n) return answer(`${pupils(0, q.gender)}${of_}${at} ne doit de l’argent${about}.`, {notes, screen: go});
  return answer(`${pupils(n, q.gender)}${of_}${at} ${n === 1 ? 'n’est pas' : 'ne sont pas'} en ordre${about}. Il reste ${sums.map(([c, v]) => money(v, c)).join(' et ')} à recouvrer.`,
    {...lines([...owed.values()].map(x => row(x.name, x.room, x.left.join(' + ')))), notes, screen: go});
}

// ---------------------------------------------------------------------------------------------------------------- in percent
export function recovery(q: Question, reports: Record<string, DueReport>, whole: boolean, order: number | null, t: ReadingTable): Answer {
  const at = where(q.place, whole), about = owedFor(q, t), go = screen('RECOVERY', 'Voir le recouvrement', order);
  const found = Object.entries(reports).map(([c, r]) => [c, within(r.classes, q.classes).filter(x => x.concerned)] as const).filter(([, all]) => all.length), many = found.length > 1;
  if (!found.length) return answer(`Aucun frais à payer${about}${at}.`, {screen: go});
  const said: string[] = [], figures: AnswerRow[] = [], rows: AnswerRow[] = [];
  for (const [cur, all] of found) {
    const total = (key: 'expected' | 'collected' | 'remaining') => sum(all.map(x => cents(x[key]))), expected = total('expected'), collected = total('collected'), concerned = add(all.map(x => x.concerned)), good = add(all.map(x => x.in_order)), tail = many ? ` (${CUR[cur]})` : '';
    said.push(`${rate(collected, expected)}${tail} : ${money(collected, cur)} payés sur ${money(expected, cur)} attendus`);
    figures.push(row(`Reste à payer${tail}`, '', money(total('remaining'), cur)), row(`Élèves en ordre${tail}`, `${number(good)} sur ${number(concerned)}`, rate(good, concerned)));
    const below = (a: bigint, b: bigint, c: bigint, d: bigint) => { const x = b ? a * d : 0n, y = d ? c * b : 0n; return !b ? (d && c ? -1 : 0) : !d ? (a ? 1 : 0) : x < y ? -1 : x > y ? 1 : 0; };
    rows.push(...[...all].sort((a, b) => below(cents(a.collected), cents(a.expected), cents(b.collected), cents(b.expected)) || (a.label < b.label ? -1 : 1)).map(x =>
      row(x.label, `${number(x.in_order)} en ordre sur ${number(x.concerned)}${many ? ` · ${CUR[cur]}` : ''}`, rate(cents(x.collected), cents(x.expected)), percent(cents(x.collected), cents(x.expected)))));
  }
  return answer(`Le taux de recouvrement${about}${at} est de ${said.join(' ; ')}.`, {figures, ...lines(rows), notes: rows.length > found.length ? ['Les classes qui ont le moins payé sont en premier.'] : [], screen: go});
}
export function attendanceRate(q: Question, report: AbsenceReport, p: Period, whole: boolean): Answer {
  const at = where(q.place, whole), go = screen('ATTENDANCE', 'Voir les présences');
  if (report.closed) return answer(`Il n’y a pas classe ${p.said} : ${report.closed}.`, {screen: go});
  const all = within(report.classes, q.classes), called = add(all.map(c => c.called)), missing = add(all.map(c => c.missing_calls)), s = missing > 1 ? 's' : '';
  if (!called) return answer(`Aucun appel n’a été fait ${p.said}${at}. Je ne peux donc pas donner ce taux.`, {screen: go});
  const [, key, name] = ([['LATE', 'late', 'de retard'], ['ABSENT', 'absent', 'd’absence'], ['PRESENT', 'present', 'de présence']] as const).find(([code]) => q.events.includes(code))!, n = add(all.map(c => c[key]));
  return answer(`Le taux ${name} est de ${rate(n, called)} ${p.said}${at} : ${number(n)} sur ${number(called)} élèves appelés.`,
    {...lines(all.filter(c => c.called).map(c => row(c.label, `${number(c[key])} sur ${number(c.called)}`, rate(c[key], c.called), percent(BigInt(c[key]), BigInt(c.called))))), notes: missing ? [`${number(missing)} appel${s} pas encore fait${s} : le taux peut changer.`] : [], screen: go});
}
export function departureRate(q: Question, rows: HeadcountRow[], whole: boolean): Answer {
  const all = rowsOf(q, rows), enrolled = add(all.map(r => of(q.gender, r.enrolled)));
  const said = ([['ABANDON', 'abandoned', 'd’abandon'], ['TRANSFER', 'transferred', 'de transfert'], ['DEATH', 'deceased', 'de décès']] as const).filter(([code]) => q.events.includes(code)).map(([, key, name]) => {
    const n = add(all.map(r => of(q.gender, r[key]))); return `${name} est de ${rate(n, enrolled)} (${number(n)} sur ${pupils(enrolled, q.gender)} inscrit${q.gender === 'F' ? 'e' : ''}${enrolled > 1 ? 's' : ''})`; });
  return answer(`Depuis le début de l’année${where(q.place, whole)}, le taux ${said.join(' ; celui ')}.`, {screen: screen('HEADCOUNTS', 'Voir les effectifs')});
}

// ---------------------------------------------------------------------------------------------------- the parts of a fee
export function feeTranche(fee: Fee, tranche: number, t: ReadingTable): number | null {
  const parts = fee.periods.filter(([, label]) => !monthNamed(label, t)).map(([order]) => order).sort((a, b) => a - b);
  return parts[tranche - 1] ?? null;
}
export const whichFee = (fees: Fee[]): Answer => fees.length ? answer('La tranche de quel frais ? Écrivez aussi son nom.', {rows: fees.map(f => row(f.label)), total_rows: fees.length, understood: false})
  : answer('Aucun frais de votre école ne se paie par tranches.', {understood: false});
export const noTranche = (q: Question): Answer => answer(`« ${q.fee?.label ?? ''} » n’a pas de ${TRANCHE_SAID[q.tranche ?? 0] ?? 'tranche'} dans votre école.`, {understood: false});
