// « Demandez à EduSync » without network (owner, 01/01/2027): the question is read on the device and answered with the figures of its copies
// (offline/school_reads.ts), in the words of the server, and always with their date. This is the device's side of
// backend/…/questions/application/queries.py. What is not kept is said: « Il faut Internet », never a figure guessed.
import type {DeviceSchoolReads, Read as Kept} from './offline/school_reads';
import type {Answer} from './questions';
import {lessonFor, readerOf, type Pocket} from './questions_pocket';
import {isQuestion, type Question} from './questions_reading';
import * as say from './questions_wording';
import * as who from './questions_wording_people';
import {tokens} from './questions_words';

export type KeptFigures = {year: {id: string; start: string; end: string} | null; may: string[]; label: Record<string, string>; briefing: string[]; scope: Record<string, {whole: boolean; classes: string[]}>;
  named?: string[] /* the classes whose list of pupils this person may open */; account: boolean; examples: string[]; next: Record<string, string[]>; setup: Record<string, string>};
/** What the device does not keep. */
class NotKept extends Error {}
const CURRENCIES = ['CDF', 'USD'], EXAMPLES = 4;
/** Dates of the past written in the records: the server alone has them. */
const onlyOnline = (q: Question) => q.topic === 'ENROLLED' || (q.topic === 'HEADCOUNT' && (!!q.month || q.span === 'LAST_MONTH'));
const blank = (topic: string, more: Partial<Question>): Question => ({topic, wanted: 'NUMBER', classes: [], place: '', month: null, fee: null, span: null, gender: null, events: [], currency: null, name: '', months: false, rank: null, staff: null,
  guide: [], corrected: [], ...more});

class Desk {
  oldest: number | null = null;
  private today: string;
  constructor(private p: Pocket, private reads: DeviceSchoolReads, private now: Date) { this.today = say.isoDay(now); }

  private async take<T>(read: Promise<Kept<T>>): Promise<T> {
    let r: Kept<T>;
    try { r = await read; } catch { throw new NotKept(); }
    if (r.at !== null) this.oldest = Math.min(this.oldest ?? r.at, r.at);
    return r.value;
  }

  async answer(q: Question): Promise<Answer> {
    const f = this.p.figures, t = this.p.reading, scope = f.scope[q.topic], whole = scope?.whole ?? true;
    if (q.topic === 'BRIEFING') return this.briefing();
    if (q.topic === 'STAFF') return say.staff(q, await this.take(this.reads.staff()), whole);
    if (q.topic === 'STOCK') { const s = await this.take(this.reads.lowStock()); return say.stock(s.items as say.StockItem[], s.total); }
    const seen = this.p.school.classes.filter(c => scope?.classes.includes(c.id));
    if (scope && q.topic !== 'ABSENCES' && q.classes.some(c => !scope.classes.includes(c.id))) return say.beyondScope(q, f.label[q.topic]);
    if (['UNPAID', 'IN_ORDER', 'RECOVERY', 'PUPIL_ACCOUNT'].includes(q.topic)) return this.due(q, whole);
    if (onlyOnline(q)) throw new NotKept();
    if (q.topic === 'CLASSES') { this.oldest = this.p.at ?? null; return say.classesSeen(q, seen, whole); }
    if (q.topic === 'OPTIONS') return who.options(q, seen, await this.roster(), whole);
    const oneByOne = q.topic === 'HEADCOUNT' && await this.oneByOne(q, whole);
    if (oneByOne) return oneByOne;
    if (q.topic === 'HEADCOUNT' || q.topic === 'DEPARTURES') {
      const {items} = await this.take(this.reads.headcounts()) as {items: say.HeadcountRow[]};
      if (q.topic === 'DEPARTURES' && q.wanted === 'RATE') return who.departureRate(q, items, whole);
      return q.topic === 'HEADCOUNT' ? say.headcount(q, items, whole) : say.departures(q, items, whole);
    }
    const period = say.periodOf(q, this.today, f.year!, t);
    if (!period) return say.noPeriod(q, t);
    if (q.topic === 'RECEIVED' || q.topic === 'SPENT') return this.cash(q, period);
    const report = await this.take(this.reads.absences(period.start, period.end)) as say.AbsenceReport;
    if (!report.closed && q.classes.some(c => !report.classes.some(x => x.class_id === c.id))) return say.beyondScope(q, f.label[q.topic]);
    return q.wanted === 'RATE' ? who.attendanceRate(q, report, period, whole) : say.absences(q, report, period, whole);
  }

  private async roster(): Promise<who.Person[]> { return (await this.take(this.reads.roster())).items; }

  /** An age, a share, the names of a class. */
  private async oneByOne(q: Question, whole: boolean): Promise<Answer | null> {
    if (q.wanted === 'RATE') return who.share(q, await this.roster(), this.today, whole);
    if (q.wanted === 'AGE') return who.ages(q, await this.roster(), this.today, whole);
    if (q.ages || (q.wanted === 'LIST' && q.classes.length && !q.rank && q.classes.every(c => this.p.figures.named?.includes(c.id)))) return who.people(q, await this.roster(), this.today, whole);
    return null;
  }

  /** The days kept may stop before today: « ce mois » is then told up to the last day kept, and « aujourd’hui » is not told at all. */
  private async cash(q: Question, asked: say.Period): Promise<Answer> {
    const days = await this.take(this.reads.cashDays());
    if (asked.start > days.to || asked.start < days.from) throw new NotKept();
    const period = {...asked, end: asked.end < days.to ? asked.end : days.to}, past = say.before(q, period, this.p.figures.year!.start, this.p.reading), known = past && past.start >= days.from ? past : null;
    const read = (p: say.Period) => this.take(q.topic === 'SPENT' ? this.reads.spent(p.start, p.end) : this.reads.received(p.start, p.end, q.fee?.label));
    const or = (v: Record<string, string>) => q.topic === 'RECEIVED' && (q.fee || !Object.keys(v).length) ? {CDF: '0', ...v} : v;
    const now = or(await read(period)), before = {then: known && or(await read(known)), past: known};
    const a = q.topic === 'SPENT' ? say.spent(q, now, period, before) : say.received(q, now, period, before, q.fee ? [] : await this.take(this.reads.receivedByFee(period.start, period.end)));
    return period.end < asked.end ? {...a, notes: [`Compté jusqu’au ${period.end.split('-').reverse().join('/')}, dernier jour gardé sur cet appareil.`, ...a.notes]} : a;
  }

  private async report(currency: string, fee: string | null, order: number | null): Promise<say.DueReport> {
    try { return await this.take(this.reads.dueKept(currency, fee, order, this.now)) as say.DueReport; }
    catch (e) {
      // One fee in one month is not always kept in both currencies: nothing in the whole month is nothing in this fee.
      if (!fee || order === null) throw e;
      const month = await this.take(this.reads.dueKept(currency, null, order, this.now)) as say.DueReport;
      if (month.classes.some(c => c.concerned)) throw e;
      return {classes: [], unpaid: []};
    }
  }

  private async due(asked: Question, whole: boolean): Promise<Answer> {
    const t = this.p.reading;
    let q = asked.span === 'MONTH' && !asked.month ? {...asked, month: Number(this.today.slice(5, 7))} : asked, order = q.month ? say.feePeriod(this.p.school.fees, q.fee, q.month, t) : null;
    if (q.month && order === null) return say.noPeriod(q, t);
    if (q.tranche) {
      const parts = this.p.school.fees.filter(f => who.feeTranche(f, 1, t) !== null);
      if (!q.fee && parts.length !== 1) return who.whichFee(parts);
      q = {...q, fee: q.fee ?? parts[0]}; order = who.feeTranche(q.fee!, q.tranche!, t);
      if (order === null) return who.noTranche(q);
    }
    const reports: Record<string, say.DueReport> = {};
    for (const c of CURRENCIES) if (!q.currency || q.currency === c) reports[c] = await this.report(c, q.fee?.id ?? null, order);
    if (q.topic === 'RECOVERY') return who.recovery(q, reports, whole, order, t);
    if (q.topic === 'UNPAID' && (q.gender || q.ages)) return who.unpaidAmong(q, reports, await this.roster(), this.today, whole, order, t);
    if (q.topic === 'IN_ORDER') return say.inOrder(q, reports, whole, order, t);
    if (q.topic === 'UNPAID') return say.unpaid(q, reports, whole, order, t);
    const names = tokens(q.name), word = names.reduce((a, b) => b.length > a.length ? b : a), list = await this.take(this.reads.pupils(word));
    const found = (list.items as Record<string, string | null>[]).map(r => ({student_id: String(r.id), enrollment_id: String(r.enrollment_id), class_label: r.class_label, name: [r.last_name, r.middle_name, r.first_name].filter(Boolean).join(' ')}))
      .filter(p => { const mine = tokens(p.name); return names.every(n => mine.includes(n)); });
    if (found.length === 1 && !(q.fee || q.month || q.currency) && this.p.figures.account) {
      const charges = await this.take(this.reads.charges(found[0].student_id)) as say.Charge[] | null, owed = say.pupilAccount(q, found, reports, t);
      if (!charges) return owed;
      const months = say.pupilMonths(found[0], charges, this.today, t);
      return q.wanted === 'AMOUNT' ? {...months, sentence: owed.sentence} : months;
    }
    return q.months && found.length > 1 ? say.whichPupil(q.name, found) : say.pupilAccount(q, found, reports, t);
  }

  /** Each line is the answer to its own question; a line whose copy is missing says so. */
  private async briefing(): Promise<Answer> {
    const ask: Record<string, Partial<Question>> = {RECEIVED: {span: 'MONTH'}, UNPAID: {wanted: 'AMOUNT'}, ABSENCES: {events: ['ABSENT', 'LATE']}, DEPARTURES: {events: ['ABANDON', 'TRANSFER']}, STOCK: {}};
    const parts: [string, Answer][] = []; let known = 0;
    for (const topic of this.p.figures.briefing) {
      try { parts.push([topic, await this.answer(blank(topic, ask[topic]))]); known++; }
      catch (e) { if (!(e instanceof NotKept)) throw e; parts.push([topic, say.answer('Il faut Internet pour ce chiffre.')]); }
    }
    if (!known) throw new NotKept();
    return say.briefing(parts, this.today);
  }

  async setup(): Promise<Answer> {
    const {readiness} = await this.take(this.reads.setup()) as {readiness: {items: say.SetupItem[]}}, a = say.setup(readiness.items), lessons = this.p.figures.setup;
    return {...a, proposed: [...new Set(readiness.items.filter(i => i.state === 'TO_COMPLETE' || i.state === 'TO_CONFIRM').flatMap(i => lessons[i.code] ?? []))]};
  }
}

/** « Chiffres de 14 h 05 »: the age of the oldest copy used. */
export function keptSince(at: number, now: Date): string {
  const d = new Date(at), hour = `${d.getHours()} h ${String(d.getMinutes()).padStart(2, '0')}`, on = say.isoDay(d);
  return `Sans Internet : chiffres ${on === say.isoDay(now) ? `de ${hour}` : `du ${on.split('-').reverse().join('/')} à ${hour}`}. Ce qui a changé depuis n’est pas compté.`;
}

/** What can be asked now, without network. */
export function examplesKept(p: Pocket): string[] {
  const reader = readerOf(p);
  return [...p.figures.examples.filter(e => { const q = reader.understand(e); return isQuestion(q) && !onlyOnline(q) && !['LEARN', 'GUIDE'].includes(q.topic); }).slice(0, EXAMPLES), ...p.examples];
}

/** The answer, or `null`: Internet is needed for this one. */
export async function answerKept(p: Pocket, reads: (yearId: string) => DeviceSchoolReads, text: string, before: string[], now = new Date()): Promise<Answer | null> {
  const reader = readerOf(p), {q, goesOn} = reader.inConversation(text, before), f = p.figures, t = p.reading;
  if (!isQuestion(q)) return say.typeset({...say.notClear(q), notes: ['Avec Internet, je cherche aussi parmi les écrans et les questions proches.'], proposed: examplesKept(p), kept: true});
  const lesson = lessonFor(p, q);
  if (lesson) return {...lesson, proposed: lesson.proposed ?? []};
  if (!f.may.includes(q.topic)) return say.typeset({...say.notAllowed(f.label[q.topic] ?? 'les chiffres de l’école'), proposed: examplesKept(p), kept: true});
  if (!f.year && q.topic !== 'SETUP') return say.typeset({...say.noYear(), kept: true});
  const desk = new Desk(p, reads(f.year?.id ?? ''), now);
  try {
    const a = q.topic === 'SETUP' ? await desk.setup() : say.withCorrections(await desk.answer(q), q, t);
    const next = (f.next[q.topic] ?? []).filter(n => n !== text && !(r => isQuestion(r) && onlyOnline(r))(reader.inConversation(n, [text]).q));
    const notes = desk.oldest === null ? a.notes : [keptSince(desk.oldest, now), ...a.notes];
    return say.typeset({...a, notes, proposed: a.understood ? (a.proposed.length ? a.proposed : next) : examplesKept(p), goes_on: goesOn, kept: true});
  } catch (e) { if (e instanceof NotKept) return null; throw e; }
}
