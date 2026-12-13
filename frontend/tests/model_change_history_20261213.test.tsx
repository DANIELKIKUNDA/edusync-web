// @vitest-environment jsdom
// 13/12/2026 (owner): « Changements de bulletin » — the year's changes for the direction; one tap shows what changed.
import React from 'react';
import {render, screen, fireEvent} from '@testing-library/react';
import {expect, it, vi} from 'vitest';

vi.mock('../src/api', async (orig) => ({...(await orig() as object),
  listModelChanges: async () => ({items: [
    {id: 'x', ref_class_code: '2CG', label: '2ème humanité Commerciale et Gestion', section_code: 'SEC', status: 'APPLIED', origin: 'SCHOOL',
     opened_at: '2026-12-01T08:00:00Z', decided_at: '2026-12-02T08:00:00Z', summary: {differences: {ORDRE_MODIFIE: 1, COURS_RETIRE: 1}, converted_marks: 4}},
    {id: 'y', ref_class_code: '3CG', label: '3ème humanité Commerciale et Gestion', section_code: 'SEC', status: 'CANCELLED', origin: 'SCHOOL',
     opened_at: '2026-12-03T08:00:00Z', decided_at: '2026-12-03T09:00:00Z', summary: null}]}),
  getModelChange: async () => ({differences: [{type: 'COURS_RETIRE', course_code: 'X', label: 'Dessin', kind: 'Cours retiré'}]}),
}));

it('historique : appliqué / annulé, puis le détail', async () => {
  const {ModelChangeHistory} = await import('../src/pedagogy_model_history');
  render(<ModelChangeHistory token="t"/>);
  expect(await screen.findByText('Appliqué')).toBeTruthy();
  expect(screen.getByText('Annulé')).toBeTruthy();
  expect(screen.getByText(/2 changements · 4 cotes converties/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', {name: /2ème humanité/}));
  expect(await screen.findByText('Dessin')).toBeTruthy();
});
