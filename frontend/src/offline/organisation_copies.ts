/* The space of an organisation without network (owner, 2026-12-28: « est-ce que le niveau organisation fonctionne aussi à 100 %
   offline first ? »). It only reads, so its copy is simply its screens, prepared in the background: a tab never opened opens
   too. What the policy closes is refused by the server and therefore never copied; the files of the pupils are kept only once
   opened. No React, no storage here: which screens to copy, and how a search is answered from the lists already copied. */
const ROOT = '/api/v1/organisation';
type Sections = {sections?: {code: string; columns?: {code: string}[]}[]};
export type Sheet = {school?: {sees?: string[]}; classes?: {id: string}[]};

/** The dashboards, then each school: the first screens a person opens come first. */
export function dashboards(sees: readonly string[]): string[] {
  const has = (x: string) => sees.includes(x);
  return ['/schools', '/figures', '/alerts', ...(has('MONEY') ? ['/money'] : []), ...(has('RESULTS') ? ['/results', '/evolution/results'] : []), ...(has('ATTENDANCE') ? ['/attendance'] : []),
    '/work', '/evolution'].map(p => ROOT + p);
}
export function schoolScreens(id: string, sees: readonly string[]): string[] {
  const at = `${ROOT}/schools/${id}`, has = (x: string) => sees.includes(x);
  return [...(has('MONEY') ? [`${at}/money`] : []), ...(has('RESULTS') ? [`${at}/results`, `${at}/evolution/results`] : []), ...(has('ATTENDANCE') ? [`${at}/attendance`] : []), `${at}/evolution`];
}
export const schoolFiguresAt = (id: string) => `${ROOT}/schools/${id}/figures`;
/** The other sections and periods of the results, for the whole organisation. */
export function resultChoices(answer: Sections): string[] {
  return (answer.sections ?? []).flatMap(s => (s.columns ?? []).map(c => `${ROOT}/results?${new URLSearchParams({section: s.code, column: c.code})}`));
}
export const classLists = (id: string, sheet: Sheet, sees: readonly string[]) =>
  sees.includes('PUPIL_NAMES') && (sheet.school?.sees ?? sees).includes('PUPIL_NAMES') ? (sheet.classes ?? []).map(c => `${ROOT}/schools/${id}/classes/${c.id}/pupils`) : [];

/** Every screen of the space; everything the server answers with an error is skipped (`null`). */
export async function copyOrganisation(sees: readonly string[], get: (path: string) => Promise<unknown>, withLists = true): Promise<void> {
  const seen: Record<string, unknown> = {};
  for (const path of dashboards(sees)) seen[path] = await get(path);
  const schools = ((seen[`${ROOT}/schools`] as {items?: {id: string}[]} | null)?.items ?? []).map(s => s.id);
  const sheets: [string, Sheet][] = [];
  for (const id of schools) {
    const sheet = await get(schoolFiguresAt(id)) as Sheet | null;
    if (sheet) sheets.push([id, sheet]);                          // open to the person AND by the school
    for (const path of schoolScreens(id, sees.filter(x => (sheet?.school?.sees ?? sees).includes(x)))) await get(path);
  }
  for (const path of resultChoices((seen[`${ROOT}/results`] ?? {}) as Sections)) await get(path);
  if (withLists) for (const [id, sheet] of sheets) for (const path of classLists(id, sheet, sees)) await get(path);
}

const plain = (s: unknown) => String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const matches = (words: string, ...texts: unknown[]) => plain(words).split(/\s+/).filter(Boolean).every(w => texts.some(t => plain(t).includes(w)));
const FOUND_AT_ONCE = 30;
type Copy = {body: string; at: number} | null;

/** A search typed without network: answered from the lists of this device. `at` is the oldest list used. */
export async function searchCopies(path: string, query: URLSearchParams, read: (path: string) => Promise<Copy>): Promise<Copy> {
  const q = query.get('q') ?? '';
  if (path === `${ROOT}/schools`) {
    const all = await read(path); if (!all) return null;
    const items = (JSON.parse(all.body).items as {name: string; code: string; city?: string}[]).filter(s => matches(q, s.name, s.code, s.city));
    return {at: all.at, body: JSON.stringify({items})};
  }
  const school = /^\/api\/v1\/organisation\/schools\/([^/]+)\/pupils$/.exec(path)?.[1]; if (!school) return null;
  const sheet = await read(schoolFiguresAt(school)); if (!sheet) return null;
  const items: unknown[] = []; let at = sheet.at, lists = 0, movements = false;
  for (const c of (JSON.parse(sheet.body) as Sheet).classes ?? []) {
    const copy = await read(`${ROOT}/schools/${school}/classes/${c.id}/pupils`); if (!copy) continue;
    const list = JSON.parse(copy.body) as {items: {name: string; matricule: string | null}[]; movements: boolean};
    lists++; at = Math.min(at, copy.at); movements ||= list.movements;
    items.push(...list.items.filter(p => matches(q, p.name, p.matricule)));
  }
  return lists ? {at, body: JSON.stringify({items: items.slice(0, FOUND_AT_ONCE), movements, limit: FOUND_AT_ONCE})} : null;
}
