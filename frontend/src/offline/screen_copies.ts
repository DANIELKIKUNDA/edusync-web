// Copies of the daily screens, at the EXACT address each screen asks (owner mission 2026-12-02: 90 % of the daily work
// without network). Measured on a phone (360 px, local copy of a real school): the background copies used other
// addresses than the screens — « classes of the recovery » without the year, the cash day without the date — so offline
// the screen found nothing and showed « pas disponible hors connexion ». The list below was taken from the requests the
// screens really make, per role (crawl of 6 roles); the server keeps applying the role and section scope to each answer.
import {isClosedSchoolMonth} from '../recovery_due';
import {schoolCurrency} from '../school_currency';

const pad = (n: number) => String(n).padStart(2, '0');
export const localDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const q = (params: Record<string, string | number | undefined>) => {
  const s = new URLSearchParams(); Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== '') s.set(k, String(v)); });
  const t = s.toString(); return t ? `?${t}` : '';
};
const has = (p: string[], ...caps: string[]) => caps.some(c => p.includes(c));

export function periodicReportPath(profile: string, type: string, start: string, end: string): string {
  return `/finance/reports/periodic${q({profile_code: profile, period_type: type, start, end})}`;
}

export function headcountsCopyPath(format: 'pdf' | 'xlsx', group: string, scope: string, yearId?: string) {
  return '/effectifs/counts/offline-copy'+q({format, group_by: group, scope, year_id: yearId});
}

export function studentImportTemplateCopyPath(yearId?: string) {
  return '/documents/student-import-template/offline-copy'+q({academic_year_id:yearId});
}

export function enrollmentRegisterCopyPath(yearId?: string, sectionId?: string, classId?: string) {
  return '/schooling/enrollment-register/offline-copy'+q({academic_year_id:yearId,section_id:sectionId,class_id:classId});
}

export function depositsCopyPath(scope: string, yearId?: string) {
  return '/effectifs/deposits/offline-copy'+q({scope, year_id: yearId});
}

function registerCopies(perms: string[], capability: string, scope: string, yearId: string) {
  if (capability === 'contributions.register.read' && has(perms, 'contributions.register.export_xlsx')) {
    return ['/api/v1'+depositsCopyPath(scope, yearId)];
  }
  const group = /^headcounts\.by_(class|section|option)\.read$/.exec(capability)?.[1];
  if (!group || !has(perms, 'headcounts.export')) return [];
  return (['pdf', 'xlsx'] as const).map(format => '/api/v1'+headcountsCopyPath(format, group, scope, yearId));
}

/** « Journal de l’établissement » : from the START of the day, N days back — the same address all day, so the screen
 *  finds its copy offline (it used the exact time of the click: a new address at every opening, never copied). */
export function journalSince(days: number, now = new Date()): string {
  const d = new Date(now); d.setHours(0, 0, 0, 0); return new Date(d.getTime() - days * 864e5).toISOString();
}

/** Audit hors ligne de TOUS les rôles (propriétaire, 08/12/2026) : un robot a ouvert chaque écran et chaque onglet des 13
 *  rôles sans réseau. Ces lectures fixes n'étaient jamais copiées : Paramètres (12 rôles), Surveillance (13),
 *  Communication, Synchronisation, Logo et impression, Journal. Le serveur continue d'appliquer les droits. */
/** [address, family of rights that opens it] — nothing is prepared for a role that cannot read it (« Accès & rôles » is
 *  never kept on the device: identities). */
export const FIXED_SCREENS: [string, string][] = [
  ['/api/v1/settings/overview', ''], ['/api/v1/settings/academic-years', ''], ['/api/v1/settings/sections', ''],
  ['/api/v1/settings/classes', ''], ['/api/v1/settings/classes/selector', ''], ['/api/v1/settings/fee-types', 'finance.'],
  ['/api/v1/settings/tariffs', 'finance.'], ['/api/v1/settings/contributions', ''], ['/api/v1/settings/products', 'finance.'],
  ['/api/v1/supervision/incidents?state=active&domain=', ''], ['/api/v1/sync/status', ''], ['/api/v1/sync/devices', 'sync.'],
  ['/api/v1/sync/outbox/pending?limit=50', 'sync.'], ['/api/v1/sync/conflicts?limit=50', 'sync.'], ['/api/v1/sync/review-conflicts', 'sync.'], ['/api/v1/communications/templates', 'communications.'],
  ['/api/v1/communications/wallet/ledger', 'communications.'], ['/api/v1/notifications/push-subscriptions', ''],
  ['/api/v1/documents/branding/logo', 'settings.documents.'], ['/api/v1/finance/checkout/payment-options', 'finance.checkout.'],
  ['/api/v1/finance/checkout/print-settings', 'finance.'], ['/api/v1/finance/checkout/products?q=', 'finance.checkout.'],
  ['/api/v1/schooling/enrollment-dossiers', 'enrollments.'], ['/api/v1/schooling/families?limit=50&offset=0', 'families.'],
];

/** Fixed screens of the selected year and of today (same query strings as api.ts builds them). */
export function dailyScreens(perms: string[], yearId: string, now = new Date()): string[] {
  const day = localDay(now), monthStart = localDay(new Date(now.getFullYear(), now.getMonth(), 1));
  const u: string[] = [];
  if (has(perms, 'finance.recovery.monthly.read')) u.push(
    `/api/v1/finance/recovery/classes${q({year_id: yearId})}`, `/api/v1/finance/recovery/sections${q({year_id: yearId})}`,
    `/api/v1/finance/recovery/fees${q({year_id: yearId})}`, `/api/v1/finance/recovery/monthly${q({year_id: yearId, currency: 'USD'})}`,
    '/api/v1/finance/recovery/unpaid-summary?currency=CDF',
    `/api/v1/finance/recovery/summary/school${q({year_id: yearId, currency: schoolCurrency()})}`);
  // 2026-12-23 (agent finance): the day's list and the families to contact, readable without network.
  if (perms.some(p => p.startsWith('finance.'))) u.push('/api/v1/finance/agent/today');
  if (has(perms, 'finance.recovery.monthly.read') && has(perms, 'finance.recovery.tab.unpaid')) u.push('/api/v1/finance/agent/families');
  // « Suivi des frais » (2026-12-05, audit Finance sans réseau) : ses quatre lectures n'étaient jamais préparées.
  if (has(perms, 'finance.analysis.by_fee.read')) u.push('/api/v1/settings/classes/selector?capability=finance.analysis.by_fee.read',
    '/api/v1/finance/fees/taxonomy?currency=CDF', '/api/v1/finance/fees/overview?currency=CDF', '/api/v1/finance/fees/students?currency=CDF&limit=200');
  if (has(perms, 'finance.reports.periodic.generate')) {
    u.push('/api/v1/finance/reports/profiles');
    for (const profile of ['CONSOLIDE', 'FRAIS_SCOLAIRES', 'ARTICLES_SCOLAIRES']) {
      u.push('/api/v1' + periodicReportPath(profile, 'JOURNALIER', day, day));
    }
  }
  if (has(perms, 'finance.reports.daily.generate')) u.push(`/api/v1/finance/cash/day/report-preview${q({day})}`);
  if (has(perms, 'finance.reports.history.read')) u.push('/api/v1/finance/reports/generated');
  if (has(perms, 'finance.decisions.read')) {
    for (const status of ['ACTIVE', 'CANCELLED', 'ALL']) {
      u.push(`/api/v1/finance/controls/decisions${q({status})}`);
    }
  }
  if (has(perms, 'finance.receipts.read')) u.push(receiptQueuePage('PENDING'), receiptQueuePage('ALL'));
  if (has(perms, 'finance.cash.other.read')) u.push(`/api/v1/finance/cash/day${q({day})}`,
    `/api/v1/finance/cash/day-summary${q({day})}`);
  if (has(perms, 'finance.cash.read')) u.push('/api/v1/finance/cash/current',
    `/api/v1/finance/cash/sessions${q({start: monthStart, end: day, limit: 20, offset: 0})}`);
  // 2026-12-05 (audit Élèves sur téléphone sans réseau) : l'onglet « Familles & responsables » lit aussi le diagnostic des
  // contacts, et l'onglet « Import » l'historique des lots — tous deux restaient vides hors connexion.
  if (has(perms, 'families.read')) u.push('/api/v1/schooling/families/overview', '/api/v1/schooling/families/diagnostics',
    '/api/v1/schooling/families?enrolled_only=true&limit=50&offset=0', '/api/v1/schooling/families?enrolled_only=true&contact_status=TO_COMPLETE&limit=50&offset=0',
    // the three cards of « Familles & responsables » (owner 2026-12-06): each opens its own list
    ...['LARGE_ELIGIBLE', 'BENEFICIARIES', 'STAFF_CHILDREN'].map(k => `/api/v1/schooling/families/kpi/${k}`));
  for (const [kind, cap] of [['students', 'migration.students.analyze'], ['staff', 'migration.staff.analyze'],
    ['finance-history', 'migration.finance_history.analyze']] as const)
    if (has(perms, cap)) u.push(`/api/v1/import/batches/${kind}?offset=0&limit=20`);
  if (has(perms, 'contributions.read')) u.push('/api/v1/effectifs/contribution-types');
  const deposits = 'contributions.register.read';
  if (has(perms, deposits)) u.push(
    `/api/v1/settings/structure/selector${q({capability: deposits, year_id: yearId})}`,
    registerScreen(deposits, 'ALL', yearId), '/api/v1'+contributionRegisterPath('ALL', yearId),
    ...registerCopies(perms, deposits, 'ALL', yearId));
  if (has(perms, 'personnel.summary.read')) u.push('/api/v1/personnel/summary');
  if (has(perms, 'personnel.staff_children.read') && has(perms, 'personnel.payroll_deduction.confirm')) u.push('/api/v1/personnel/payroll-deductions/sheet');
  if (has(perms, 'personnel.functions.read')) u.push('/api/v1/personnel/catalog/functions');
  if (has(perms, 'personnel.history.read')) u.push('/api/v1/personnel/history/events?limit=100&offset=0');
  if (has(perms, 'personnel.assignments.read', 'personnel.assignments.add', 'personnel.create')) u.push('/api/v1/personnel/scope-options');
  u.push(...headcountScreens(perms, yearId));
  if (has(perms, 'students.account.read')) u.push(studentAccountScopePath(yearId));
  if (has(perms, 'students.read')) u.push('/api/v1/schooling/summary', '/api/v1/settings/options/selector?capability=students.read', '/api/v1/schooling/students?limit=50&offset=0',
    ...['NEW', 'REENROLLMENT', 'STAFF_CHILD', 'MOVED', 'TO_COMPLETE'].map(k => `/api/v1/schooling/students?kind=${k}&limit=50&offset=0`), '/api/v1/settings/classes/selector?capability=students.read',
    '/api/v1/settings/reference-catalog');
  if (has(perms, 'enrollments.create')) u.push('/api/v1/schooling/enrollment-dossiers');
  // Journal de l'établissement, default view (30 days)
  if (perms.some(p => p.startsWith('audit.'))) u.push(`/api/v1/audit/events?limit=50&date_from=${encodeURIComponent(journalSince(30, now))}`);
  for (const [url, family] of FIXED_SCREENS) if (perms.some(p => p.startsWith(family)) && !u.includes(url)) u.push(url);
  return u;
}

/** Vues Effectifs à préparer pour chaque année visible dans le sélecteur. */
export function headcountScreens(perms: string[], yearId: string): string[] {
  const u: string[] = [];
  if (has(perms, 'headcounts.read')) {
    u.push(`/api/v1/effectifs/overview${q({scope: 'ALL', year_id: yearId})}`,
      `/api/v1/settings/structure/selector${q({capability: 'headcounts.read', year_id: yearId})}`);
    for (const group of ['class', 'section', 'option']) {
      const capability = `headcounts.by_${group}.read`;
      if (!has(perms, capability)) continue;
      u.push(`/api/v1/settings/structure/selector${q({capability, year_id: yearId})}`,
        `/api/v1/effectifs/counts${q({group_by: group, scope: 'ALL', year_id: yearId})}`, ...registerCopies(perms, capability, 'ALL', yearId));
    }
  }
  const movements = 'headcounts.movements.read';
  if (has(perms, movements)) u.push(
    `/api/v1/settings/structure/selector${q({capability: movements, year_id: yearId})}`,
    registerScreen(movements, 'ALL', yearId));
  return u;
}

export const studentAccountScopePath = (yearId: string) =>
  `/api/v1/settings/structure/selector${q({capability: 'students.account.read', year_id: yearId})}`;

export const RECEIPT_QUEUE_PAGE = 50;
export function receiptQueuePage(status: 'ALL' | 'PENDING', offset = 0): string {
  return `/api/v1/finance/checkout/receipt-queue${q({status, limit: RECEIPT_QUEUE_PAGE, offset})}`;
}

export function contributionRegisterPath(scope: string, yearId?: string): string {
  return `/effectifs/contribution-register${q({scope, year_id: yearId})}`;
}

export function registerScreen(capability: string, scope: string, yearId?: string, offset = 0): string {
  const movements = capability === 'headcounts.movements.read';
  return `/api/v1/effectifs/${movements ? 'movements' : 'deposits'}${q({scope, year_id: yearId, limit: movements ? 50 : 100, offset})}`;
}

/** Prépare les écrans de chaque section autorisée. */
export function sectionScreens(selector: {school_wide?: boolean; sections?: {code?: string}[]} | null, yearId: string, capability: string, perms: string[] = []): string[] {
  if (!selector) return [];
  if (capability === 'students.account.read') return [];
  const isRegister = capability === 'headcounts.movements.read' || capability === 'contributions.register.read';
  const group = /^headcounts\.by_(class|section|option)\.read$/.exec(capability)?.[1];
  return (selector.sections ?? []).filter(s => s.code).flatMap(s => [
    `/api/v1/effectifs/overview${q({scope: s.code, year_id: yearId})}`,
    ...(group ? [`/api/v1/effectifs/counts${q({group_by: group, scope: s.code, year_id: yearId})}`] : []),
    ...(isRegister ? [registerScreen(capability, s.code!, yearId)] : []),
    ...(capability === 'contributions.register.read' ? ['/api/v1' + contributionRegisterPath(s.code!, yearId)] : []),
    ...registerCopies(perms, capability, s.code!, yearId)]);
}

type Fee = {id: string; periods?: {order: number; label: string}[]};
/** « Qui n'a pas payé ? » as the panel asks it (year, currency, fee, period, date of the day). To spare mobile data, only the
 *  months already due are prepared per fee; every month is prepared for « all fees ». */
/** Recovery screens of each class and each section (« Registre des classes », « Synthèse par classe / par section »), at the
 *  address each screen asks — measured 13 KB per class register, 3 KB per summary (2026-12-05). */
/** « Suivi des frais » of a member limited to sections (direction de section…): the screen asks each read WITH his section
 *  (measured 2026-12-06 with a section-scoped account: the school-wide copies were never used, the screen stayed empty). */
export function feeSectionScreens(classes: {section_id?: string | null}[]): string[] {
  const sections = [...new Set(classes.map(c => c.section_id).filter((s): s is string => !!s))];
  return sections.flatMap(s => [`/api/v1/finance/fees/taxonomy${q({currency: schoolCurrency(), section_id: s})}`,
    `/api/v1/finance/fees/overview${q({currency: schoolCurrency(), section_id: s})}`, `/api/v1/finance/fees/students${q({currency: schoolCurrency(), section_id: s, limit: 200})}`]);
}

export function recoveryDetailScreens(classes: {id: string}[], sections: {id: string}[], yearId: string): string[] {
  return [
    ...classes.flatMap(c => [`/api/v1/finance/recovery/class-register${q({class_id: c.id, year_id: yearId, currency: schoolCurrency()})}`,
      `/api/v1/finance/recovery/summary/class${q({year_id: yearId, currency: schoolCurrency(), class_id: c.id})}`]),
    ...sections.flatMap(s => [`/api/v1/finance/recovery/fees${q({year_id: yearId, section_id: s.id})}`,
      `/api/v1/finance/recovery/summary/section${q({year_id: yearId, currency: schoolCurrency(), section_id: s.id})}`]),
  ];
}

export function unpaidScreens(fees: Fee[], yearId: string, yearStart: string, now = new Date()): string[] {
  const asOf = localDay(now);
  const url = (fee?: string, period?: number) => `/api/v1/finance/recovery/direction-report${q({year_id: yearId, currency: schoolCurrency(), fee_type_id: fee, period_order: period, as_of: asOf})}`;
  const periods = [...new Map(fees.flatMap(f => f.periods ?? []).map(p => [p.order, p])).values()];
  const due = (p: {label: string}) => isClosedSchoolMonth(p.label, yearStart, now);
  return [url(), ...periods.map(p => url(undefined, p.order)), ...fees.map(f => url(f.id)),
    ...fees.flatMap(f => (f.periods ?? []).filter(due).map(p => url(f.id, p.order)))];
}
