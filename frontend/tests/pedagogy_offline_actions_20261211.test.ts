// Étape 3, partie 2 (11/12/2026): the end-of-year actions are kept on the device without network; the conduct adjustment
// stays online (a double would count twice).
import {expect, it} from 'vitest';
import {offlineWriteKind} from '../src/offline/outbox';

const id = '11111111-2222-3333-4444-555555555555';
it('les actions de fin d’année se gardent sur l’appareil', () => {
  for (const path of ['/api/v1/pedagogy/deliberations/repechage', '/api/v1/pedagogy/proclamations/proclaim', `/api/v1/pedagogy/proclamations/${id}/cancel`,
    '/api/v1/pedagogy/deliberations/apply', '/api/v1/pedagogy/deliberations/second/apply', `/api/v1/pedagogy/deliberations/${id}/cancel`,
    '/api/v1/pedagogy/e13/apply', `/api/v1/pedagogy/e13/${id}/cancel`])
    expect(offlineWriteKind(path), path).not.toBeNull();
});
it('l’ajustement de conduite reste en ligne (pas de double)', () => {
  expect(offlineWriteKind('/api/v1/pedagogy/conduct/adjust')).toBeNull();
});
