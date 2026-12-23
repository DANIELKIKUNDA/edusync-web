// Agent finance (owner, 2026-12-23): types, dates and the answers still waiting on this device, without any screen.
export type Outcome = 'PROMISE' | 'UNREACHABLE' | 'DISPUTE';
export type AgentTask = {code: string; tone: 'bad' | 'warn' | 'info'; title: string; text: string; action: string; target: 'cash' | 'receipts' | 'families' | 'disputes' | 'unpaid'};
export type AgentFamily = {family_id: string; family_name: string; contact_name: string; contact_phone: string; months_late: number; promise_broken: boolean;
  reasons: string[]; amounts: {currency: string; remaining: string}[]; last_paid_on: string | null; children: {student_id: string; name: string; class_label: string}[];
  message?: {letter: string; sms: string} | null;      // written by the server, only for whoever may contact the families
  answer: {outcome: Outcome; answered_on: string; promised_on: string | null; note: string | null; by: string | null} | null; unsent?: boolean};
export type AgentList = 'call' | 'waiting' | 'tried' | 'dispute';
export type AgentFamilies = {as_of: string; may_record: boolean} & Record<AgentList, AgentFamily[]>;
export type AnswerInput = {family_id: string; outcome: Outcome; promised_on: string | null; note: string | null};
export const CONTACTS_PATH = '/api/v1/finance/agent/contacts';

export const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const shortDay = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

/** The dates families really give: tomorrow, Saturday, the end of the month. */
export function promiseDates(now = new Date()): {label: string; day: string}[] {
  const at = (n: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() + n);
  const list = [{label: 'Demain', day: isoDay(at(1))}, {label: 'Samedi', day: isoDay(at((6 - now.getDay() + 7) % 7 || 7))},
    {label: 'Dans 1 semaine', day: isoDay(at(7))}, {label: 'Fin du mois', day: isoDay(new Date(now.getFullYear(), now.getMonth() + 1, 0))}];
  const today = isoDay(now);
  return list.filter((x, i) => x.day > today && list.findIndex(y => y.day === x.day) === i);
}

/** An answer noted without network moves the family at once, as the server will do: the newest one counts. */
export function withUnsent(data: AgentFamilies, unsent: AnswerInput[]): AgentFamilies {
  const out: AgentFamilies = {...data, call: [...data.call], waiting: [...data.waiting], tried: [...data.tried], dispute: [...data.dispute]};
  for (const a of unsent) {
    let family: AgentFamily | undefined;
    for (const list of ['call', 'waiting', 'tried', 'dispute'] as AgentList[]) {
      const i = out[list].findIndex(f => f.family_id === a.family_id);
      if (i >= 0) family = out[list].splice(i, 1)[0];
    }
    if (!family) continue;
    const said = a.outcome === 'PROMISE' ? `A promis de payer le ${shortDay(a.promised_on ?? data.as_of)}` : a.outcome === 'UNREACHABLE' ? 'Injoignable aujourd’hui : à rappeler demain' : `Conteste : ${a.note ?? ''}`;
    // the sentence about the previous answer is replaced, what is owed stays
    const owed = family.reasons.filter(r => /^(\d+ mois en retard|Non réglé|Plan de paiement)/.test(r));
    out[a.outcome === 'PROMISE' ? 'waiting' : a.outcome === 'UNREACHABLE' ? 'tried' : 'dispute'].unshift({...family, unsent: true, promise_broken: false,
      // the letter no longer says the truth once the family promised or disputes: it waits for the server's new one
      message: a.outcome === 'UNREACHABLE' ? family.message : null, reasons: [said, ...owed],
      answer: {outcome: a.outcome, answered_on: data.as_of, promised_on: a.promised_on, note: a.note, by: null}});
  }
  return out;
}
