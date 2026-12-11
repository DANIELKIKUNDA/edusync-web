// @vitest-environment jsdom
// « Reprise en cours d'année » (owner, 2026-12-11): the paper bulletin of one pupil, read along the row; Enter → next cell;
// a mark already in EduSync is shown, never offered for typing.
import React from 'react';
import {render, screen, fireEvent, waitFor} from '@testing-library/react';
import {expect, it, vi} from 'vitest';

const put = vi.fn(async () => ({status: 'NOTE', value: 7, version: 1}));
vi.mock('../src/api', async (orig) => ({
  ...(await orig() as object),
  getReprise: async () => ({
    class: {id: 'c', label: '1re CG R', structure: 'SEMESTRIEL'},
    periods: [{code: 'P1', label: '1re période', closed: false}, {code: 'P2', label: '2e période', closed: false}],
    courses: [{code: 'FRANCAIS', label: 'Français', max: {P1: 10, P2: 10}}, {code: 'MATH', label: 'Mathématiques', max: {P1: 20, P2: 20}}],
    pupils: [{student_id: 's1', name: 'AMANI Hope', filled: 1, total: 4,
              cells: {FRANCAIS: {P1: {status: 'NOTE', value: 6, version: 1}, P2: null}, MATH: {P1: null, P2: null}}},
             {student_id: 's2', name: 'BORA Imani', filled: 0, total: 4, cells: {FRANCAIS: {P1: null, P2: null}, MATH: {P1: null, P2: null}}}],
    empty: 7}),
  putRepriseCell: (...a: unknown[]) => (put as any)(...a),
}));

it('recopie un bulletin papier élève par élève, sans toucher une cote déjà donnée', async () => {
  const {RepriseScreen} = await import('../src/pedagogy_reprise');
  render(<RepriseScreen token="t" classId="c" label="1re CG R" onBack={() => undefined}/>);
  expect((await screen.findByLabelText('1re période') as HTMLInputElement).checked).toBe(true);   // pre-chosen
  fireEvent.click(screen.getByRole('button', {name: /Commencer — 1er élève sur 2/}));
  expect(await screen.findByText('AMANI Hope')).toBeTruthy();
  expect(screen.queryByLabelText(/Français — 1re période/)).toBeNull();           // already given: shown, not typed
  const p2 = screen.getByLabelText('Français — 2e période, sur 10');
  fireEvent.change(p2, {target: {value: '7'}});
  fireEvent.keyDown(p2, {key: 'Enter'});
  expect(document.activeElement).toBe(screen.getByLabelText('Mathématiques — 1re période, sur 20'));   // next cell of the bulletin
  fireEvent.blur(p2);
  await waitFor(() => expect(put).toHaveBeenCalledWith('t', expect.objectContaining({student_id: 's1', course_code: 'FRANCAIS', period: 'P2', input: '7'})));
  fireEvent.click(screen.getByRole('button', {name: 'Élève suivant'}));
  expect(await screen.findByText('BORA Imani')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', {name: 'Terminer'}));
  expect(await screen.findByText(/élèves parcourus/)).toBeTruthy();
});
