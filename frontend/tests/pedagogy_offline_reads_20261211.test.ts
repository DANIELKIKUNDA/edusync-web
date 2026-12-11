// Étape 3 (11/12/2026, « tout le module 100 % hors ligne »): every Pédagogie screen to READ is kept on the device; never a
// PDF (part 3) nor an action.
import {expect, it} from 'vitest';
import {cacheableSchoolPath} from '../src/platform/offline_session';
import {pedagogyScreens} from '../src/offline/pedagogy_sync';

const id = '11111111-2222-3333-4444-555555555555';
it('les écrans de la Pédagogie s’ouvrent sans réseau', () => {
  for (const path of ['/api/v1/pedagogy/referential', '/api/v1/pedagogy/calendars', '/api/v1/pedagogy/my-teaching', '/api/v1/pedagogy/grades/progress',
    '/api/v1/pedagogy/grades/sheet', '/api/v1/pedagogy/results/class', '/api/v1/pedagogy/results/missing', '/api/v1/pedagogy/proclamations/state',
    '/api/v1/pedagogy/bulletins/availability', `/api/v1/pedagogy/conduct/class/${id}`, '/api/v1/pedagogy/conduct/classes', '/api/v1/pedagogy/e13',
    '/api/v1/pedagogy/deliberations/preview', '/api/v1/pedagogy/deliberations/repechage/mine', '/api/v1/pedagogy/reprise'])
    expect(cacheableSchoolPath(path), path).toBe(true);
  for (const path of pedagogyScreens(id, ['P1', 'P2'])) expect(cacheableSchoolPath(new URL(path, 'http://x').pathname), path).toBe(true);
});
it('jamais un PDF ni une action', () => {
  for (const path of ['/api/v1/pedagogy/bulletins/class.pdf', '/api/v1/pedagogy/grades/sheet.pdf', '/api/v1/pedagogy/e13/sheet.pdf',
    '/api/v1/pedagogy/proclamations/class.pdf', '/api/v1/pedagogy/proclamations/proclaim', '/api/v1/pedagogy/deliberations/apply',
    '/api/v1/pedagogy/grades/cell', '/api/v1/pedagogy/e13/apply'])
    expect(cacheableSchoolPath(path), path).toBe(false);
});
