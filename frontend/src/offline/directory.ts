// Pupil directory without network (owner mission 2026-12-02). Measured offline on a phone: typing « ILUNGA » in « Annuaire
// élèves » changed nothing — the search is a server request, and only the first 200 pupils were kept on the device. The whole
// directory is now kept page by page (screen_copies / school_sync) and, when the server cannot answer, the list request is
// answered here: same filters as the server (name, matricule, family, guardian phone, class, section, option, sex, status).
export type DirectoryPage = {items: any[]; limit?: number; offset?: number; has_more?: boolean};
export const DIRECTORY_PAGE = 200;
export type DirectoryYear = {academicYearId?: string; allYears?: boolean};
export function directoryPageUrl(offset: number, year: DirectoryYear = {}, forExport = false) {
  const params = new URLSearchParams();
  if (year.allYears) params.set('all_years','true');
  else if (year.academicYearId) params.set('academic_year_id',year.academicYearId);
  params.set('limit',String(DIRECTORY_PAGE));
  params.set('offset',String(offset));
  return `/api/v1/schooling/students${forExport ? '/offline-export-rows' : ''}?${params}`;
}

const fold = (v: unknown) => String(v ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const digits = (v: unknown) => String(v ?? '').replace(/\D/g, '');

/** Same lists as the server's STUDENT_KINDS (the cards of « Élèves & inscriptions »). */
const STUDENT_KIND: Record<string, (s: any) => boolean> = {
  NEW: s => s.enrollment_kind === 'NEW' || s.enrollment_kind === 'TRANSFER_IN', REENROLLMENT: s => s.enrollment_kind === 'REENROLLMENT', STAFF_CHILD: s => s.staff_child === true,
  MOVED: s => s.status === 'ABANDON' || s.status === 'TRANSFERRED', TO_COMPLETE: s => s.status === 'ACTIVE' && Number(s.profile_completeness) < 80,
};

/** The server's filters applied to the pupils kept on the device. */
export function filterDirectory(all: any[], params: URLSearchParams): DirectoryPage {
  const q = fold(params.get('q')).trim(), qd = digits(params.get('q'));
  const eq = (key: string, value: unknown) => { const want = params.get(key); return !want || String(value ?? '') === want; };
  const kind = params.get('kind');
  const items = all.filter(s => {
    if (kind && !STUDENT_KIND[kind]?.(s)) return false;
    if (!eq('class_id', s.class_id) || !eq('section_id', s.section_id) || !eq('option_id', s.class_option_id) || !eq('gender', s.gender) || !eq('status', s.status)) return false;
    if (!q) return true;
    const text = fold([s.matricule, s.last_name, s.middle_name, s.first_name, s.family_name, s.family_code, s.primary_responsible, ...(s.guardians ?? []).map((g: any) => g.full_name)].join(' '));
    const phones = [s.family_phone, s.primary_responsible_phone, ...(s.guardians ?? []).map((g: any) => g.phone)].map(digits).join(' ');
    return q.split(/\s+/).every(term => text.includes(term)) || (qd.length >= 6 && phones.includes(qd.slice(-9)));
  });
  const limit = Number(params.get('limit') || DIRECTORY_PAGE), offset = Number(params.get('offset') || 0);
  return {items: items.slice(offset, offset + limit), limit, offset, has_more: offset + limit < items.length};
}

/** Retourne uniquement la copie complète pour le périmètre demandé. */
export async function keptDirectory(read: (url: string) => Promise<string | null>, year: DirectoryYear = {}, forExport = false): Promise<any[] | null> {
  const all: any[] = [];
  for (let offset = 0; offset < 40 * DIRECTORY_PAGE; offset += DIRECTORY_PAGE) {
    const body = await read(directoryPageUrl(offset,year,forExport));
    if (!body) return null;
    const page = JSON.parse(body) as DirectoryPage;
    if (!Array.isArray(page.items) || typeof page.has_more !== 'boolean') return null;
    all.push(...page.items);
    if (!page.has_more) return all;
  }
  return null;
}


type StaffListRow = {
  employee_no?: string; last_name?: string; first_name?: string; middle_name?: string;
  phone?: string; status?: string; category?: string;
};
type StaffList = {items: StaffListRow[]; total: number};

export function filterStaffDirectory(directory: StaffList, params: URLSearchParams) {
  if (!Array.isArray(directory.items) || directory.total !== directory.items.length) return null;
  const query = fold(params.get('q')).trim();
  const status = params.get('status');
  const category = params.get('category');
  const limit = Number(params.get('limit') ?? 100);
  const offset = Number(params.get('offset') ?? 0);
  if (!Number.isInteger(limit) || !Number.isInteger(offset) || limit < 1 || offset < 0) return null;
  const matches = directory.items.filter(row =>
    (!status || row.status === status) && (!category || row.category === category) &&
    (!query || [row.employee_no, row.last_name, row.first_name, row.middle_name, row.phone].some(value => fold(value).includes(query))));
  return {...directory, items: matches.slice(offset, offset + limit), total: matches.length, limit, offset};
}


export const STUDENT_DOCUMENT_PAGE = 10;
export const studentDocumentPageUrl = (offset: number) =>
  `/api/v1/schooling/students/offline-copy?limit=${STUDENT_DOCUMENT_PAGE}&offset=${offset}`;

export const STUDENT_DETAIL_PAGE = 25;
export const studentDetailPageUrl = (offset: number) =>
  `/api/v1/schooling/students/offline-details?limit=${STUDENT_DETAIL_PAGE}&offset=${offset}`;

export const FAMILY_DETAIL_PAGE = 25;
export const familyDetailPageUrl = (offset: number) =>
  `/api/v1/schooling/families/offline-details?limit=${FAMILY_DETAIL_PAGE}&offset=${offset}`;

export const FAMILY_PAGE = 50;
export const familyPageUrl = (offset: number, forExport = false) => `/api/v1/schooling/families${forExport ? '/offline-export-rows' : ''}?limit=${FAMILY_PAGE}&offset=${offset}`;

export function filterFamilies(directory: DirectoryPage[], params: URLSearchParams): DirectoryPage | null {
  if (!directory.length || directory.at(-1)?.has_more !== false) return null;
  if (params.get('academic_year_id')) return null;
  const yearOnly = params.get('enrolled_only') === 'true';
  const query = fold(params.get('q')).trim();
  const status = params.get('contact_status');
  const largeOnly = params.get('large_family_only') === 'true';
  const limit = Number(params.get('limit') ?? 100);
  const offset = Number(params.get('offset') ?? 0);
  if (!Number.isInteger(limit) || !Number.isInteger(offset) || limit < 1 || offset < 0) return null;
  const all = directory.flatMap(page => page.items);
  // a copy made before 1.24.0 does not say which families have a child enrolled this year: no answer rather than a wrong list
  if (yearOnly && all.some(family => family.current_children === undefined)) return null;
  const matches = all.filter(family => {
    if (yearOnly && !(Number(family.current_children) > 0)) return false;
    if ((status && family.contact_status !== status) || (largeOnly && Number(family.child_count) < 5)) return false;
    if (!query) return true;
    const contacts = (family.guardians ?? []).flatMap((person: {full_name?: string; phone?: string}) => [person.full_name, person.phone]);
    return [family.code, family.display_name, family.phone, ...contacts].some(value => fold(value).includes(query));
  });
  return {items: matches.slice(offset, offset + limit), limit, offset, has_more: offset + limit < matches.length};
}


type RegisterRow = {matricule?: string; student_name?: string; reason?: string; contribution_label?: string;
  event_type?: string; class_id?: string; contribution_type_id?: string};

export function filterSchoolRegister(items: RegisterRow[], total: number, params: URLSearchParams, movements: boolean) {
  if (items.length !== total) return null;
  const query = fold(params.get('q')).trim();
  const classId = params.get('class_id');
  const eventType = params.get('event_type');
  const contributionType = params.get('contribution_type_id');
  const limit = Number(params.get('limit') ?? (movements ? 50 : 100));
  const offset = Number(params.get('offset') ?? 0);
  if (!Number.isInteger(limit) || !Number.isInteger(offset) || limit < 1 || offset < 0) return null;
  const matches = items.filter(row =>
    (!classId || row.class_id === classId) && (!eventType || row.event_type === eventType) &&
    (!contributionType || row.contribution_type_id === contributionType) &&
    (!query || [row.matricule, row.student_name, movements ? row.reason : row.contribution_label].some(value => fold(value).includes(query))));
  return {items: matches.slice(offset, offset + limit), total: matches.length, limit, offset};
}


type ReceiptListRow = {payment_id: string; status: string; receipt_number: string; student?: string};
type ReceiptList = {items: ReceiptListRow[]; counts: Record<string, number>; has_more: boolean};

export function filterReceiptQueue(pages: ReceiptList[], params: URLSearchParams): ReceiptList | null {
  const first = pages[0];
  if (!first || !first.counts || pages.at(-1)?.has_more !== false) return null;
  const all = pages.flatMap(page => page.items);
  if (Object.values(first.counts).reduce((sum, count) => sum + count, 0) !== all.length ||
      new Set(all.map(row => row.payment_id)).size !== all.length) return null;
  const terms = fold(params.get('q')).trim().split(/\s+/).filter(Boolean);
  const status = params.get('status') ?? 'PENDING';
  const limit = Number(params.get('limit') ?? 50);
  const offset = Number(params.get('offset') ?? 0);
  if (!Number.isInteger(limit) || !Number.isInteger(offset) || limit < 1 || offset < 0) return null;
  const matches = all.filter(row => (status === 'ALL' || row.status === status) &&
    terms.every(term => fold([row.receipt_number, row.student].join(' ')).includes(term)));
  return {...first, items: matches.slice(offset, offset + limit), has_more: offset + limit < matches.length};
}
