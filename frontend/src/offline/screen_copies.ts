// Copies of the daily screens, at the EXACT address each screen asks (owner mission 2026-12-02: 90 % of the daily work
// without network). Measured on a phone (360 px, local copy of a real school): the background copies used other
// addresses than the screens — « classes of the recovery » without the year, the cash day without the date — so offline
// the screen found nothing and showed « pas disponible hors connexion ». The list below was taken from the requests the
// screens really make, per role (crawl of 6 roles); the server keeps applying the role and section scope to each answer.
import {DOMAINS} from '../journal_domains';
import {isClosedSchoolMonth} from '../recovery_due';
import {schoolCurrency, type Currency} from '../school_currency';
import {absencePath, absencePeriods, LOW_STOCK_SHOWN, ROSTER, staffPath, STAFF_CATEGORIES} from './school_reads';

/** Every currency a school of the RDC bills in, its own first (robot hors connexion, 31/12/2026: the money screens were kept
 *  in ONE currency only, so « Devise » USD ↔ FC asked for the network on every Finance tab). The school's own currency
 *  comes first: on a weak network the default view is kept before the other one. */
export const currencies = (): Currency[] => schoolCurrency() === 'USD' ? ['USD', 'CDF'] : ['CDF', 'USD'];

const pad = (n: number) => String(n).padStart(2, '0');
export const localDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const q = (params: Record<string, string | number | undefined>) => {
  const s = new URLSearchParams(); Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== '') s.set(k, String(v)); });
  const t = s.toString(); return t ? `?${t}` : '';
};
const has = (p: string[], ...caps: string[]) => caps.some(c => p.includes(c));

export function periodicReportPath(profile: string, type: string, start: string, end: string, format: '' | '.xlsx' = ''): string {
  return `/finance/reports/periodic${format}${q({profile_code: profile, period_type: type, start, end})}`;
}

/* The days a periodic report covers: the day, its week (Monday to Sunday) or its month. Shared by the screen and its copies. */
export function periodBounds(type: string, ref: string): [string, string] {
  const d = new Date(ref + 'T00:00:00');
  if (type === 'HEBDOMADAIRE') { const day = (d.getDay() + 6) % 7; const a = new Date(d); a.setDate(d.getDate() - day); const b = new Date(a); b.setDate(a.getDate() + 6); return [localDay(a), localDay(b)]; }
  if (type === 'MENSUEL') { const a = new Date(d.getFullYear(), d.getMonth(), 1); const b = new Date(d.getFullYear(), d.getMonth() + 1, 0); return [localDay(a), localDay(b)]; }
  return [ref, ref];
}
export const REPORT_PERIODS = ['JOURNALIER', 'HEBDOMADAIRE', 'MENSUEL'] as const;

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
  // 01/01/2027: each read by its own right (the secretariat reads the fee types without any finance right)
  ['/api/v1/settings/classes', ''], ['/api/v1/settings/classes/selector', ''], ['/api/v1/settings/fee-types', 'settings.fee_types.read'],
  ['/api/v1/settings/tariffs', 'settings.tariffs.read'], ['/api/v1/settings/contributions', ''], ['/api/v1/settings/products', 'settings.products.read'],
  // Robot hors connexion (31/12/2026): every « État » × « Domaine » of the Surveillance, and the settings sections the
  // administrator opens (exact addresses measured online) — they asked for the network.
  ...['active', 'resolved', 'all'].flatMap(state => ['', 'FINANCE', 'CASH', 'SCHOOLING', 'ACADEMIC', 'DISCIPLINE', 'PERSONNEL', 'STEWARDSHIP', 'CONFIGURATION', 'TECHNICAL'].map(domain =>
    [`/api/v1/supervision/incidents?state=${state}&domain=${domain}`, ''] as [string, string])),
  ['/api/v1/settings/organisation', 'settings.'], ['/api/v1/settings/numbering', 'settings.'], ['/api/v1/settings/options', 'settings.'],
  ['/api/v1/settings/policies/ENROLLMENT', 'settings.'], ['/api/v1/settings/payment-policy', 'settings.'],
  ['/api/v1/settings/billing-policy', 'settings.'], ['/api/v1/settings/document-settings', 'settings.'],
  ['/api/v1/settings/backups/status', 'settings.backups.read'], ['/api/v1/settings/diagnostics', 'settings.diagnostics.read'],
  ['/api/v1/settings/visibility-policy', 'access.roles.manage'], ['/api/v1/documents/history?offset=0&limit=50&scope=mine', 'documents.'], ['/api/v1/sync/status', ''], ['/api/v1/sync/devices', 'sync.'],
  ['/api/v1/sync/outbox/pending?limit=50', 'sync.'], ['/api/v1/sync/conflicts?limit=50', 'sync.conflicts.read'], ['/api/v1/sync/review-conflicts', 'sync.conflicts.read'], ['/api/v1/sync/installations', 'sync.status.'], ['/api/v1/sync/refusals', 'sync.conflicts.'], ['/api/v1/communications/templates', 'communications.'],
  // robot de tous les rôles (01/01/2027): the school side of « Portail parents » — « Rappels » and « Ce qu’ils voient »
  ['/api/v1/parents/reminders', 'parents.'], ['/api/v1/parents/settings', 'parents.'],
  ['/api/v1/subscription/account', 'subscription.account.read'],
  // robot hors connexion (nuit du 31/12): the « Centre de communication » opens on its readiness and its history
  ['/api/v1/communications/readiness', 'communications.|notifications.'], ['/api/v1/communications/history', 'communications.'],
  ['/api/v1/communications/wallet/ledger', 'communications.'], ['/api/v1/notifications/push-subscriptions', ''],
  ['/api/v1/documents/branding/logo', ''], ['/api/v1/finance/checkout/payment-options', 'finance.checkout.'],
  ['/api/v1/finance/checkout/print-settings', 'finance.|settings.'], ['/api/v1/finance/checkout/products?q=', 'finance.checkout.'],
  ['/api/v1/schooling/enrollment-dossiers', 'enrollments.'], ['/api/v1/schooling/families?limit=50&offset=0', 'families.'],
];

/** Fixed screens of the selected year and of today (same query strings as api.ts builds them). */
export function dailyScreens(perms: string[], yearId: string, now = new Date()): string[] {
  const day = localDay(now), monthStart = localDay(new Date(now.getFullYear(), now.getMonth(), 1));
  const u: string[] = [];
  if (has(perms, 'finance.recovery.monthly.read')) u.push(
    `/api/v1/finance/recovery/classes${q({year_id: yearId})}`, `/api/v1/finance/recovery/sections${q({year_id: yearId})}`,
    `/api/v1/finance/recovery/fees${q({year_id: yearId})}`,
    ...currencies().flatMap(currency => [`/api/v1/finance/recovery/monthly${q({year_id: yearId, currency})}`,
      `/api/v1/finance/recovery/unpaid-summary${q({currency})}`,
      `/api/v1/finance/recovery/summary/school${q({year_id: yearId, currency})}`]));
  // 2026-12-23 (agent finance): the day's list and the families to contact, readable without network.
  if (perms.some(p => p.startsWith('finance.'))) u.push('/api/v1/finance/agent/today');
  if (has(perms, 'finance.recovery.monthly.read') && has(perms, 'finance.recovery.tab.unpaid')) u.push('/api/v1/finance/agent/families');
  // « Suivi des frais » (2026-12-05, audit Finance sans réseau) : ses quatre lectures n'étaient jamais préparées.
  if (has(perms, 'finance.analysis.by_fee.read')) u.push('/api/v1/settings/classes/selector?capability=finance.analysis.by_fee.read',
    ...currencies().flatMap(currency => [`/api/v1/finance/fees/taxonomy${q({currency})}`, `/api/v1/finance/fees/overview${q({currency})}`,
      `/api/v1/finance/fees/students${q({currency, limit: 200})}`]),
    ...FEE_STATUSES.map(status => `/api/v1/finance/fees/students${q({currency: currencies()[0], status, limit: 200})}`));
  if (has(perms, 'finance.reports.periodic.generate')) {
    u.push('/api/v1/finance/reports/profiles');
    // robot hors connexion (nuit du 31/12): the « Période » filter (day, week, month), and so « Excel (sans numéro) »
    for (const profile of ['CONSOLIDE', 'FRAIS_SCOLAIRES', 'ARTICLES_SCOLAIRES']) for (const type of REPORT_PERIODS) {
      const [a, b] = periodBounds(type, day);
      u.push('/api/v1' + periodicReportPath(profile, type, a, b));          // its Excel is drawn by the device from this copy
    }
  }
  if (has(perms, 'finance.reports.daily.generate')) u.push(`/api/v1/finance/cash/day/report-preview${q({day})}`);
  if (has(perms, 'finance.reports.history.read')) u.push('/api/v1/finance/reports/generated');
  if (has(perms, 'finance.decisions.read')) {
    for (const status of ['ACTIVE', 'CANCELLED', 'ALL']) {
      u.push(`/api/v1/finance/controls/decisions${q({status})}`);
    }
    // robot hors connexion (31/12/2026): the other tabs of « Décisions financières »
    u.push('/api/v1/finance/controls/payment-rhythm-suggestions', '/api/v1/finance/controls/responsibilities',
      ...['OPEN', 'CONSUMED', 'REFUNDED', 'CANCELLED', 'ALL'].map(status => `/api/v1/finance/controls/credits${q({status})}`));
  }
  // only with its own right (robot des deux caissiers, 01/01/2027: a cashier asked it and got 403, on the school's bandwidth)
  if (has(perms, 'finance.analysis.by_fee.read')) u.push('/api/v1/finance/reports/analysis/fees');
  if (perms.some(p => p.startsWith('parents.'))) u.push('/api/v1/parents/classes');
  if (has(perms, 'finance.receipts.read')) u.push(receiptQueuePage('PENDING'), receiptQueuePage('ALL'));
  if (has(perms, 'finance.cash.other.read')) u.push(`/api/v1/finance/cash/day${q({day})}`,
    `/api/v1/finance/cash/day-summary${q({day})}`);
  // The cash desks' money day by day (31/12/2026): any period answered on the device, by screens and by the assistant.
  if (has(perms, 'finance.recovery.monthly.read') && has(perms, 'finance.cash.other.read')) u.push(`/api/v1/finance/recovery/cash-days${q({year_id: yearId})}`);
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
  // Settings sections of the selected year (robot hors connexion, 31/12/2026: Inscriptions, Avantages, Plans anticipés,
  // Tarifs & barèmes asked for the network).
  if (perms.some(p => p.startsWith('settings.'))) u.push(...['admission-conditions', 'benefit-policies', 'anticipation-plans']
    .map(k => `/api/v1/settings/${k}${q({year_id: yearId})}`));
  // their own right (01/01/2027: the secretariat has settings rights but not the tariffs — the server said 403)
  if (has(perms, 'settings.tariffs.read')) u.push(...['annual-exigibility', 'fee-schedules'].map(k => `/api/v1/settings/${k}${q({year_id: yearId})}`));
  if (has(perms, 'personnel.summary.read')) u.push('/api/v1/personnel/summary');
  // What the assistant reads without network (31/12/2026): every pupil's months, the staff totals, the low stock, the
  // absences of today, this week and this month — at the address of the device's reads (offline/school_reads.ts).
  if (has(perms, 'students.account.read')) u.push(`/api/v1/finance/reports/students/accounts${q({year_id: yearId})}`);
  if (has(perms, 'personnel.read')) u.push(...STAFF_CATEGORIES.map(staffPath));
  // robot hors connexion (nuit du 31/12): the stock list, from which the device draws the stock sheet without network
  if (has(perms, 'inventory.stock.read')) u.push('/api/v1/stewardship/stock');
  if (has(perms, 'inventory.stock.low_alerts.read')) u.push(`/api/v1/stewardship/stock/low-alerts${q({limit: LOW_STOCK_SHOWN, offset: 0})}`);
  if (has(perms, 'pedagogy.attendance.read', 'pedagogy.attendance.take')) u.push(...absencePeriods(now).map(absencePath));
  if (has(perms, 'personnel.staff_children.read') && has(perms, 'personnel.payroll_deduction.confirm')) u.push('/api/v1/personnel/payroll-deductions/sheet');
  if (has(perms, 'personnel.functions.read')) u.push('/api/v1/personnel/catalog/functions');
  if (has(perms, 'personnel.history.read')) u.push('/api/v1/personnel/history/events?limit=100&offset=0');
  if (has(perms, 'personnel.assignments.read', 'personnel.assignments.add', 'personnel.create')) u.push('/api/v1/personnel/scope-options');
  u.push(...headcountScreens(perms, yearId));
  if (has(perms, 'headcounts.read') && has(perms, 'headcounts.by_class.read')) u.push(ROSTER);      // « qui a 13 ans ? », « quels élèves en 7e ? »
  if (has(perms, 'students.account.read')) u.push(studentAccountScopePath(yearId));
  if (has(perms, 'students.read')) u.push('/api/v1/schooling/summary', '/api/v1/settings/options/selector?capability=students.read', '/api/v1/schooling/students?limit=50&offset=0',
    ...['NEW', 'REENROLLMENT', 'STAFF_CHILD', 'MOVED', 'TO_COMPLETE'].map(k => `/api/v1/schooling/students?kind=${k}&limit=50&offset=0`), '/api/v1/settings/classes/selector?capability=students.read',
    '/api/v1/settings/reference-catalog');
  // robot hors connexion (nuit du 31/12): « Paramètres » reads the reference catalogue too (structure), not only the pupils
  if (has(perms, 'settings.structure.read') && !u.includes('/api/v1/settings/reference-catalog')) u.push('/api/v1/settings/reference-catalog');
  if (has(perms, 'enrollments.create')) u.push('/api/v1/schooling/enrollment-dossiers');
  // Journal de l'établissement, default view (30 days)
  if (perms.some(p => p.startsWith('audit.'))) {
    u.push(`/api/v1/audit/events?limit=50&date_from=${encodeURIComponent(journalSince(30, now))}`);
    // each domain of the journal (its filters need audit.school.filter), the same address as the screen (30 days)
    if (has(perms, 'audit.school.filter')) for (const d of DOMAINS) {
      const q = new URLSearchParams({limit: '50'}); d.types.forEach(t => q.append('entity_types', t)); q.set('date_from', journalSince(30, now));
      u.push(`/api/v1/audit/events?${q}`);
    }
  }
  for (const [url, family] of FIXED_SCREENS) if (family.split('|').some(f => perms.some(p => p.startsWith(f))) && !u.includes(url)) u.push(url);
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
export const FEE_STATUSES = ['IN_ORDER', 'PARTIAL', 'NOT_IN_ORDER'];
export function feeSectionScreens(classes: {id?: string; section_id?: string | null}[]): string[] {
  const sections = [...new Set(classes.map(c => c.section_id).filter((s): s is string => !!s))];
  const [own] = currencies();
  return [
    ...currencies().flatMap(currency => sections.flatMap(s => [`/api/v1/finance/fees/taxonomy${q({currency, section_id: s})}`,
      `/api/v1/finance/fees/overview${q({currency, section_id: s})}`, `/api/v1/finance/fees/students${q({currency, section_id: s, limit: 200})}`])),
    // robot hors connexion (31/12/2026): « Situation » of each section, and « Classe » of « Suivi des frais », in the school's currency
    ...sections.flatMap(s => FEE_STATUSES.map(status => `/api/v1/finance/fees/students${q({currency: own, section_id: s, status, limit: 200})}`)),
    ...classes.filter(c => c.id).flatMap(c => [`/api/v1/finance/fees/taxonomy${q({currency: own, class_id: c.id})}`,
      `/api/v1/finance/fees/overview${q({currency: own, class_id: c.id})}`, `/api/v1/finance/fees/students${q({currency: own, class_id: c.id, limit: 200})}`]),
  ];
}

/** In every currency, and the « Type de frais » choice of the section and school summaries (robot hors connexion,
 *  31/12/2026: only « all fees » was kept, so choosing Minerval asked for the network). */
export function recoveryDetailScreens(classes: {id: string}[], sections: {id: string}[], yearId: string, feeIds: string[] = []): string[] {
  return [
    ...sections.map(s => `/api/v1/finance/recovery/fees${q({year_id: yearId, section_id: s.id})}`),
    ...currencies().flatMap(currency => [
      ...classes.flatMap(c => [`/api/v1/finance/recovery/class-register${q({class_id: c.id, year_id: yearId, currency})}`,
        `/api/v1/finance/recovery/summary/class${q({year_id: yearId, currency, class_id: c.id})}`]),
      ...sections.flatMap(s => [undefined, ...feeIds].map(fee =>
        `/api/v1/finance/recovery/summary/section${q({year_id: yearId, currency, section_id: s.id, fee_type_id: fee})}`)),
      ...feeIds.map(fee => `/api/v1/finance/recovery/summary/school${q({year_id: yearId, currency, fee_type_id: fee})}`),
    ]),
  ];
}

export function unpaidScreens(fees: Fee[], yearId: string, yearStart: string, now = new Date()): string[] {
  const asOf = localDay(now);
  const [own, other] = currencies();
  const url = (currency: Currency, fee?: string, period?: number) => `/api/v1/finance/recovery/direction-report${q({year_id: yearId, currency, fee_type_id: fee, period_order: period, as_of: asOf})}`;
  const periods = [...new Map(fees.flatMap(f => f.periods ?? []).map(p => [p.order, p])).values()];
  const due = (p: {label: string}) => isClosedSchoolMonth(p.label, yearStart, now);
  // The school's own currency in full; the other one (« Devise » changed) for the whole year,
  // per month and per fee, to spare data: a school with no fee in it has an empty list, and the assistant must know it.
  return [url(own), ...periods.map(p => url(own, undefined, p.order)), ...fees.map(f => url(own, f.id)),
    ...fees.flatMap(f => (f.periods ?? []).filter(due).map(p => url(own, f.id, p.order))),
    url(other), ...periods.map(p => url(other, undefined, p.order)), ...fees.map(f => url(other, f.id))];
}
