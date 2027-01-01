// Rapport périodique sans réseau (robot hors connexion, nuit du 31/12/2026): « Excel (sans numéro) » is the companion of the
// report, never numbered. Without network the device draws it from the copy of the same report it keeps — the same title,
// the same period line and the same columns (N°, Date, Noms et post-noms, Classe, Observation, FC, USD) as the server's
// workbook. Amounts are copied as the server wrote them: FC and USD are never added together, nothing is recomputed.
import {tableDocument, type SchoolInput} from './student_exports';

type Row = {paid_day: string; last_name?: string; middle_name?: string; first_name?: string; class_label?: string; observation: string; currency: string; amount: string};
export type PeriodicReport = {rows: Row[]; totals: Record<string, string>; profile: {title?: string}; start_date: string; end_date: string};

const PERIOD: Record<string, string> = {JOURNALIER: 'JOURNALIER', HEBDOMADAIRE: 'HEBDOMADAIRE', MENSUEL: 'MENSUEL', PERSONNALISE: 'DE PÉRIODE'};
const WEEKDAYS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];

/** domain/periodic.py periodic_title, word for word. */
export function periodicTitle(profile: {title?: string}, type: string): string {
  const base = String(profile.title || 'RAPPORT FINANCIER').trim().toUpperCase(), period = PERIOD[type] ?? type;
  if (base === 'RAPPORT FINANCIER CONSOLIDÉ') return `RAPPORT FINANCIER ${period} CONSOLIDÉ`;
  if (base.startsWith('RAPPORT ')) return `RAPPORT ${period} ` + base.slice('RAPPORT '.length);
  return `RAPPORT ${period} — ${base}`;
}
export function frDate(iso: string, weekday = false): string {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number), dd = String(d).padStart(2, '0'), mm = String(m).padStart(2, '0');
  if (!weekday) return `${dd}/${mm}/${y}`;
  const wd = (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
  return `${WEEKDAYS[wd]}, le ${dd}/${mm}/${y}`;
}
/** domain/periodic.py period_display. */
export function periodDisplay(start: string, end: string): string {
  return start === end ? frDate(start, true) : `Du ${frDate(start)} au ${frDate(end)}`;
}
const name = (r: Row) => [r.last_name, r.middle_name, r.first_name].filter(Boolean).join(' ') || '—';

export function periodicReportRows(report: PeriodicReport): string[][] {
  return [...report.rows.map((r, i) => [String(i + 1), frDate(r.paid_day), name(r), r.class_label || '', r.observation,
    r.currency === 'CDF' ? r.amount : '', r.currency === 'USD' ? r.amount : '']),
  ['', '', 'TOTAL', '', '', report.totals.CDF ?? '0', report.totals.USD ?? '0']];
}

export function periodicReportDocument(report: PeriodicReport, type: string, school: SchoolInput = 'EduSync') {
  return tableDocument('xlsx', school, periodicTitle(report.profile, type), ['N°', 'Date', 'Noms et post-noms', 'Classe', 'Observation', 'FC', 'USD'],
    [30, 60, 150, 100, 120, 70, 60], periodicReportRows(report), [periodDisplay(report.start_date, report.end_date)]);
}
