// The figures of the school, readable WITHOUT network (owner, 31/12/2026: « l'assistant doit trouver les données hors
// connexion »). This is the device's side of the question engine's port `SchoolReads`
// (backend/src/edusync/modules/questions/ports/reads.py): same names, same meaning, same numbers.
//
// Rule: a figure is never recomputed differently on the device. Each read is the answer of the very screen the server
// uses for it (through the app's fetch, which answers from the device's copies when the network is gone), or — for any
// period of the cash desks — a sum of the server's own day-by-day rows (finance/recovery/cash-days, built from the
// movements of the « pilotage » cards; tools/ci/cash_days_postgres_integration.py proves the sums equal the cards).
// Every answer says how old it is (`at`, from the copy), so a screen or the assistant can say « Chiffres de 14 h 05 ».
//
// Covered: received, received by fee, spent, due (« Qui n'a pas payé ? »), fees, headcounts, pupils, setup, a pupil's
// months (the year's accounts, same SQL as « Compte de l'élève »), staff, low stock, absences (today, this week, this month).
import {schoolCurrency} from '../school_currency';

export type Money = Record<string, string>;              // currency → amount, as the server writes it (decimal string)
export type Read<T> = {value: T; at: number | null};     // at: when the server gave it (null: just now, online)
type Day = {day: string; currency: string; amount: string; fee?: string};
export type CashDays = {from: string; to: string; received: Day[]; received_by_fee: Day[]; expenses: Day[]};

const q = (params: Record<string, string | number | undefined | null>) => {
  const s = new URLSearchParams(); Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') s.set(k, String(v)); });
  const t = s.toString(); return t ? `?${t}` : '';
};
const localDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/** Exact decimal addition of the server's amounts (2 decimals at most): no floating error on money. */
export function addMoney(a: string, b: string): string {
  const cents = (v: string) => { const [i, f = ''] = v.split('.'); const sign = i.startsWith('-') ? -1n : 1n;
    return sign * (BigInt(i.replace('-', '') || '0') * 100n + BigInt((f + '00').slice(0, 2))); };
  const t = cents(a) + cents(b), neg = t < 0n, abs = neg ? -t : t;
  return `${neg ? '-' : ''}${abs / 100n}.${String(abs % 100n).padStart(2, '0')}`;
}

/** The days of [start, end] added up per currency — the server's `received(start, end)` / `spent(start, end)`. */
export function sumDays(rows: Day[], start: string, end: string, fee?: string | null): Money {
  const out: Money = {};
  for (const r of rows) if (r.day >= start && r.day <= end && (fee == null || r.fee === fee)) out[r.currency] = addMoney(out[r.currency] ?? '0', r.amount);
  return out;
}

/** Received per fee over [start, end] — the server's `received_by_fee(start, end)`. */
export function sumDaysByFee(rows: Day[], start: string, end: string): {currency: string; fee: string; amount: string}[] {
  const out = new Map<string, {currency: string; fee: string; amount: string}>();
  for (const r of rows) if (r.day >= start && r.day <= end && r.fee) {
    const k = `${r.currency}|${r.fee}`; const cur = out.get(k);
    out.set(k, {currency: r.currency, fee: r.fee, amount: addMoney(cur?.amount ?? '0', r.amount)});
  }
  return [...out.values()];
}

/** A period the day-by-day rows do not cover cannot be answered offline: said, never guessed. */
export function covers(days: Pick<CashDays, 'from' | 'to'>, start: string, end: string): boolean { return start >= days.from && end <= days.to; }

export class OfflinePeriodError extends Error {}

export const STAFF_CATEGORIES: (string | null)[] = [null, 'ENSEIGNANT', 'ADMINISTRATIF', 'OUVRIER'];
export const staffPath = (category: string | null) => `/api/v1/personnel${q({status: 'ACTIVE', category, limit: 1, offset: 0})}`;
export const LOW_STOCK_SHOWN = 30;                      // questions/domain/answer.py SHOWN
/** The periods of absences the device keeps: today, since Monday, since the 1st of the month. */
export function absencePeriods(today = new Date()): [string, string][] {
  const day = localDay(today), monday = new Date(today); monday.setDate(today.getDate() - ((today.getDay() + 6) % 7));
  const first = new Date(today.getFullYear(), today.getMonth(), 1);
  return [[day, day], [localDay(monday), day], [localDay(first), day]];
}
export const absencePath = ([since, until]: [string, string]) => `/api/v1/pedagogy/attendance/report${q({since, until})}`;

export const ROSTER = '/api/v1/questions/roster';
const DAYS_BACK = 7;

export class DeviceSchoolReads {
  constructor(private token: string, private yearId: string, private fetcher: typeof fetch = (...a) => fetch(...a)) {}

  private async get<T>(path: string): Promise<Read<T>> {
    const r = await this.fetcher(path, {headers: {Authorization: `Bearer ${this.token}`}});
    if (!r.ok) throw new Error(`Lecture indisponible (${r.status})`);
    const at = Number(r.headers.get('X-EduSync-Cached-At')) || null;
    return {value: await r.json() as T, at};
  }

  cashDays() { return this.get<CashDays>(`/api/v1/finance/recovery/cash-days${q({year_id: this.yearId})}`); }

  private async period<T>(start: string, end: string, pick: (days: CashDays) => T): Promise<Read<T>> {
    const days = await this.cashDays();
    if (!covers(days.value, start, end)) throw new OfflinePeriodError(`Les chiffres gardés vont du ${days.value.from} au ${days.value.to}`);
    return {value: pick(days.value), at: days.at};
  }

  received(start: string, end: string, fee?: string | null) { return this.period(start, end, d => sumDays(fee ? d.received_by_fee : d.received, start, end, fee)); }
  receivedByFee(start: string, end: string) { return this.period(start, end, d => sumDaysByFee(d.received_by_fee, start, end)); }
  spent(start: string, end: string) { return this.period(start, end, d => sumDays(d.expenses, start, end)); }

  /** « Qui n'a pas payé ? » — the very report of the screen (direction-report), at the address the device prepares. */
  async due(currency: string, feeId: string | null, periodOrder: number | null, today = new Date()) {
    const r = await this.get<Record<string, unknown>>(`/api/v1/finance/recovery/direction-report${q({year_id: this.yearId, currency, fee_type_id: feeId,
      period_order: periodOrder, as_of: localDay(today)})}`);
    const {academic_year: _year, ...report} = r.value; void _year;
    return {value: report, at: r.at};
  }

  /** The same report as it was kept today, or on one of the days before (`at` says when): the network may have been gone since yesterday. */
  async dueKept(currency: string, feeId: string | null, periodOrder: number | null, today = new Date()) {
    let missing: unknown;
    for (let back = 0; back <= DAYS_BACK; back++) {
      const day = new Date(today); day.setDate(day.getDate() - back);
      try { return await this.due(currency, feeId, periodOrder, day); } catch (e) { missing ??= e; }
    }
    throw missing;
  }

  fees() { return this.get<{items: {id: string; label: string; periods: {order: number; label: string}[]}[]}>(`/api/v1/finance/recovery/fees${q({year_id: this.yearId})}`); }
  /** The pupils one by one: class, sex, birthday (questions/roster). */
  roster() { return this.get<{items: {enrollment_id: string; class_id: string; class_label: string; gender: string | null; born: string | null; name: string}[]}>(ROSTER); }
  headcounts() { return this.get<unknown>(`/api/v1/effectifs/counts${q({group_by: 'class', scope: 'ALL', year_id: this.yearId})}`); }
  pupils(word: string) { return this.get<{items: unknown[]}>(`/api/v1/schooling/students${q({q: word, academic_year_id: this.yearId, limit: 500, offset: 0})}`); }
  setup() { return this.get<{readiness: unknown}>('/api/v1/settings/overview'); }

  /** The months of one pupil's account — from the year's copy (same SQL as « Compte de l'élève »); null: not visible. */
  async charges(studentId: string) {
    const r = await this.get<{items: {student_id: string; charges: unknown[]}[]}>(`/api/v1/finance/reports/students/accounts${q({year_id: this.yearId})}`);
    return {value: r.value.items.find(i => i.student_id === studentId)?.charges ?? null, at: r.at};
  }

  /** Active staff, all and per category — the directory's own total (the server's `staff()`). */
  async staff() {
    const out: Record<string, number> = {}; let at: number | null = null;
    for (const category of STAFF_CATEGORIES) {
      const r = await this.get<{total: number}>(staffPath(category));
      out[category ?? 'ALL'] = r.value.total; at = at === null ? r.at : Math.min(at, r.at ?? at);
    }
    return {value: out, at};
  }

  lowStock() { return this.get<{items: unknown[]; total: number}>(`/api/v1/stewardship/stock/low-alerts${q({limit: LOW_STOCK_SHOWN, offset: 0})}`); }

  /** Absences of a period the device keeps (today, this week, this month); another period is said, not guessed. */
  absences(start: string, end: string) { return this.get<unknown>(`/api/v1/pedagogy/attendance/report${q({since: start, until: end})}`); }
  currency() { return schoolCurrency(); }
}
