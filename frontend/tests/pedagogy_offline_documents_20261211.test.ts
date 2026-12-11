// @vitest-environment jsdom
// Étape 3, partie 3 (11/12/2026, option A): a Pédagogie document printed without network comes from the copy kept on the
// phone, identical to the server's, and the screen is told when that copy was made.
import {afterEach, expect, it, vi} from 'vitest';
import {UserFacingError} from '../src/platform/errors';
import {cacheableSchoolPath} from '../src/platform/offline_session';

afterEach(() => { vi.unstubAllGlobals(); vi.resetModules(); });

it('la copie des documents est gardée sur l’appareil', () => {
  expect(cacheableSchoolPath('/api/v1/pedagogy/documents/offline-copy')).toBe(true);
  expect(cacheableSchoolPath('/api/v1/pedagogy/bulletins/class.pdf')).toBe(false);
});

it('sans réseau, la liste de proclamation sort de la copie et dit sa date', async () => {
  const pdf = btoa('%PDF-1.4 copie');
  const calls: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    calls.push(String(url));
    if (String(url).includes('/class.pdf')) throw new UserFacingError('Cette donnée n’est pas disponible hors connexion.', 'OFFLINE_NOT_CACHED');
    return new Response(JSON.stringify({data: pdf, filename: 'liste.pdf', made_at: '2026-12-11T12:00:00Z'}), {status: 200, headers: {'Content-Type': 'application/json'}});
  }));
  const clicked = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
  (URL as any).createObjectURL = vi.fn(() => 'blob:x'); (URL as any).revokeObjectURL = vi.fn();
  const api = await import('../src/api');
  const told = vi.fn(); window.addEventListener(api.PEDAGOGY_COPY_EVENT, told);
  await api.downloadProclamation('t', 'c1', 'P1', 'liste.pdf');
  expect(calls.some(u => u.includes('/pedagogy/documents/offline-copy?') && u.includes('kind=proclamation') && u.includes('column=P1'))).toBe(true);
  expect(clicked).toHaveBeenCalled();
  expect(told).toHaveBeenCalled();
});

it('la copie se range et se retrouve à la même adresse, quel que soit l’ordre des renseignements', async () => {
  const {pedagogyCopyPath} = await import('../src/api');
  expect(pedagogyCopyPath({kind: 'bulletins', class_id: 'c1'})).toBe(pedagogyCopyPath({class_id: 'c1', kind: 'bulletins'}));
  expect(pedagogyCopyPath({column: 'P1', class_id: 'c1', kind: 'proclamation'})).toBe('/pedagogy/documents/offline-copy?class_id=c1&column=P1&kind=proclamation');
});
