// @vitest-environment jsdom
// « Est-ce que le niveau organisation fonctionne aussi à 100 % offline first ? » (propriétaire, 28/12/2026)
import 'fake-indexeddb/auto';
import {beforeEach, expect, it, vi} from 'vitest';
import {copyOrganisation, searchCopies} from '../src/offline/organisation_copies';

const R = '/api/v1/organisation';
const session = {organisation: {id: 'o1', code: 'ORG-1', name: 'Groupe Une', role_label: 'Responsable'}, user: {id: 'u1', email: 'a@b.cd', full_name: 'Personne Une'}};
const answers: Record<string, unknown> = {
  [`${R}/schools`]: {items: [{id: 's1', name: 'École Élan', code: 'E-1', city: 'Goma'}, {id: 's2', name: 'Mwanga', code: 'E-2', city: 'Bukavu'}]},
  [`${R}/schools/s1/figures`]: {school: {sees: ['HEADCOUNTS', 'MONEY', 'PUPIL_NAMES', 'RESULTS']}, classes: [{id: 'c1'}, {id: 'c2'}]},
  [`${R}/schools/s2/figures`]: {school: {sees: ['HEADCOUNTS']}, classes: [{id: 'c3'}]},
  [`${R}/results`]: {sections: [{code: 'PRI', columns: [{code: 'P1'}]}]},
  [`${R}/schools/s1/classes/c1/pupils`]: {items: [{id: 'p1', name: 'KABÉYA Jean', matricule: 'M-1'}], movements: true, limit: 200},
  [`${R}/schools/s1/classes/c2/pupils`]: {items: [{id: 'p2', name: 'MUTOMBO Aline', matricule: 'M-2'}], movements: true, limit: 200},
};
const run = async (sees: string[], lists = true) => { const asked: string[] = []; await copyOrganisation(sees, async p => { asked.push(p); return answers[p] ?? null; }, lists); return asked; };

it('prépare tous les écrans, même jamais ouverts, dans les limites de la politique', async () => {
  const all = await run(['HEADCOUNTS', 'MONEY', 'RESULTS', 'PUPIL_NAMES']);
  for (const p of ['/figures', '/money', '/results', '/results?section=PRI&column=P1', '/work', '/evolution', '/alerts', '/schools/s1/money', '/schools/s1/classes/c1/pupils']) expect(all).toContain(R + p);
  expect(all.filter(p => p.startsWith(`${R}/schools/s2`))).toEqual([`${R}/schools/s2/figures`, `${R}/schools/s2/evolution`]);   // ce que cette école garde fermé n'est même pas demandé
  const coordination = await run(['HEADCOUNTS', 'MOVEMENTS']);
  expect(coordination.some(p => /money|results|pupils/.test(p))).toBe(false);
  expect((await run(['HEADCOUNTS', 'PUPIL_NAMES'], false)).some(p => /pupils/.test(p))).toBe(false);
});
it('cherche une école ou un élève sur l’appareil, sans se soucier des accents', async () => {
  const read = async (p: string) => answers[p] ? {body: JSON.stringify(answers[p]), at: p.includes('c1') ? 5 : 9} : null;
  const pupils = await searchCopies(`${R}/schools/s1/pupils`, new URLSearchParams({q: 'jean kabeya'}), read);
  expect(JSON.parse(pupils!.body).items.map((p: {id: string}) => p.id)).toEqual(['p1']); expect(pupils!.at).toBe(5);
  expect(JSON.parse((await searchCopies(`${R}/schools`, new URLSearchParams({q: 'elan'}), read))!.body).items).toHaveLength(1);
  expect(await searchCopies(`${R}/schools/s2/pupils`, new URLSearchParams({q: 'jean'}), read)).toBeNull();                       // aucune liste : on ne dit pas « aucun élève »
});

beforeEach(async () => { localStorage.clear(); vi.resetModules(); });
it('la copie ne garde aucun jeton, et ce que la politique ferme disparaît de l’appareil', async () => {
  const m = await import('../src/platform/offline_session');
  m.rememberOrganisationContext({...session, token: 'secret-bearer'} as never); m.rememberOrganisationSight(['HEADCOUNTS', 'MONEY']);
  expect(localStorage.getItem('edusync.organisation.readonly-context')).not.toContain('secret-bearer');
  const url = new URL(`${location.origin}${R}/money`), json = () => new Response('{"schools":2}', {headers: {'Content-Type': 'application/json'}});
  await m.rememberPlatformRead(url, json()); expect(await (await m.cachedPlatformRead(url))!.json()).toEqual({schools: 2});
  m.rememberOrganisationContext(session); expect(await m.cachedPlatformRead(url)).not.toBeNull();                               // le même espace garde sa copie
  m.rememberOrganisationSight(['HEADCOUNTS']); expect(await m.cachedPlatformRead(url)).toBeNull();
  m.restoreOfflineContext(); expect(m.knownContext()?.kind).toBe('ORGANISATION');
  for (const p of ['/figures.pdf', '/push', '/alerts/seen']) expect(m.cacheablePath(R + p)).toBe(false);
  expect(m.cacheablePath('/api/v1/auth/organisation/password')).toBe(false);
  m.rememberSchoolContext({school: {id: 's'}, user: {id: 'u'}, permissions: []} as never); expect(localStorage.getItem('edusync.organisation.readonly-context')).toBeNull();
});
