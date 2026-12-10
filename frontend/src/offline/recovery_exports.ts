// Recouvrement sans réseau (propriétaire, 09/12/2026 : « le responsable financier doit aussi, comme les autres, avoir des
// PDF sans réseau »). The device draws the suivi mensuel, the synthèses and the class register from the screen it already
// keeps, with the same letterhead, the same columns and the same « Frais : … · Période : … » line as the server PDF.
import {tableDocument, type PrintedSchool} from './student_exports';

type Amount = string | number | null | undefined;
type RecoveryRow = {month_label?: string; label?: string; debtors?: number | null; in_order?: number | null; not_in_order?: number | null;
  expected?: Amount; cash_collected?: Amount; outside_cash?: Amount; regularized_total?: Amount; remaining?: Amount; recovery_rate?: Amount};
type Table = {school?: PrintedSchool | null; academic_year?: {label?: string}; currency?: string; items: RecoveryRow[]; total: RecoveryRow};

const unit = (currency = 'CDF') => (currency === 'CDF' ? 'FC' : currency);
export function money(value: Amount, currency = 'CDF'): string {
  if (value === null || value === undefined || value === '') return '';
  const n = Number(value);
  return Number.isFinite(n) ? `${n.toLocaleString('fr-FR', {maximumFractionDigits: 2}).replace(/\s/g, ' ')} ${unit(currency)}` : String(value);
}
const count = (value: number | null | undefined) => (value === null || value === undefined ? '' : String(value));
const rate = (value: Amount) => `${Number(value || 0).toLocaleString('fr-FR', {maximumFractionDigits: 1})} %`;
const HEADERS = (first: string) => [first, 'Élèves concernés', 'Élèves en ordre', 'Élèves non en ordre', 'Attendu', 'Encaissé caisse', 'Régul. hors caisse', 'Régul. total', 'Reste', 'Taux'];
const WIDTHS = [120, 62, 58, 66, 92, 92, 86, 86, 92, 50];
const yearLine = (data: Table, currency: string) => `Année scolaire : ${data.academic_year?.label || '—'} · Devise : ${currency}`;

function rows(data: Table, currency: string, labelOf: (row: RecoveryRow) => string): string[][] {
  return [...data.items, data.total].map((r, i) => [i === data.items.length ? 'TOTAL' : labelOf(r), count(r.debtors), count(r.in_order), count(r.not_in_order),
    money(r.expected, currency), money(r.cash_collected, currency), money(r.outside_cash, currency), money(r.regularized_total, currency),
    money(r.remaining, currency), rate(r.recovery_rate)]);
}

const schoolOf = (data: {school?: PrintedSchool | null}, name: string) => (data.school?.name ? data.school : name || 'EduSync');

export function monthlyDocument(format: 'pdf' | 'xlsx', data: Table, schoolName = '') {
  const currency = data.currency || 'CDF';
  return tableDocument(format, schoolOf(data, schoolName), 'Suivi mensuel du recouvrement', HEADERS('Mois'), WIDTHS,
    rows(data, currency, r => r.month_label || r.label || ''), [yearLine(data, currency)]);
}

export function summaryDocument(format: 'pdf' | 'xlsx', kind: 'class' | 'section' | 'school', data: Table & {title?: string; scope?: string}, schoolName = '') {
  const currency = data.currency || 'CDF';
  const first = kind === 'class' ? 'Mois' : kind === 'section' ? 'Classe' : 'Section';
  return tableDocument(format, schoolOf(data, schoolName), data.title || 'Synthèse du recouvrement', HEADERS(first), WIDTHS,
    rows(data, currency, r => r.label || r.month_label || ''), [data.scope, yearLine(data, currency)].filter((x): x is string => !!x));
}

type RegisterCell = {status_label?: string; paid?: Amount; advance?: Amount} | null | undefined;
type Register = {school?: PrintedSchool | null; academic_year?: {label?: string}; class_label?: string; currency?: string;
  columns: {key: string; label: string; parent?: string}[];
  students: {student_id: string; student_name: string; matricule?: string; enrolled_on?: string | null; cells: Record<string, RegisterCell>}[];
  footer?: {by_student?: Record<string, Amount>}};

const frDate = (iso?: string | null) => (iso ? iso.slice(0, 10).split('-').reverse().join('/') : '');

export function classRegisterDocument(format: 'pdf' | 'xlsx', data: Register, currency = 'CDF', schoolName = '') {
  const headers = ['N°', 'Élève', 'Inscrit le', ...data.columns.map(c => (c.parent && c.parent !== c.label ? `${c.parent} ${c.label}` : c.label)), 'Total'];
  const widths = [22, 130, 52, ...data.columns.map(() => 58), 64];
  const body = data.students.map((s, i) => [String(i + 1), s.matricule ? `${s.student_name} (${s.matricule})` : s.student_name, frDate(s.enrolled_on),
    ...data.columns.map(c => { const x = s.cells?.[c.key]; return x?.status_label || (x ? money(Number(x.paid || 0) + Number(x.advance || 0), currency) : '—'); }),
    money(data.footer?.by_student?.[s.student_id] ?? '', currency)]);
  return tableDocument(format, schoolOf(data, schoolName), `Registre financier — ${data.class_label || 'classe'}`, headers, widths, body,
    [`Année scolaire : ${data.academic_year?.label || '—'} · Devise : ${currency}`]);
}
