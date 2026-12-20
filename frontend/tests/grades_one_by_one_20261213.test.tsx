// @vitest-environment jsdom
// Étape 4 (owner, 2026-12-11): on a phone the sheet opens « une cote à la fois »; the keypad types, « Suivant » saves through
// the same path as the list and moves on; a mark above the maximum is refused on the keypad itself.
import React from 'react';
import {cleanup, render, screen, fireEvent, waitFor} from '@testing-library/react';
import {expect, it, vi} from 'vitest';

const put = vi.fn(async (_t: string, b: {input: string}) => ({status: b.input === 'a' ? 'ABSENT' : 'NOTE', value: b.input === 'a' ? null : Number(b.input), version: 1}));
vi.mock('../src/api', async (orig) => ({
  ...(await orig() as object),
  getGradeSheet: async () => ({class: {id: 'c', label: '1re A'}, course: {code: 'FR', label: 'Français'}, can_enter: true, catch_up: false,
    period: {code: 'P1', label: '1re période', max: 20, state: 'ONGOING', allowed: true}, periods: [{code: 'P1', allowed: true, state: 'ONGOING'}],
    pupils: [{student_id: 's1', name: 'AMANI Hope', status: null, value: null, version: null, departed: false},
             {student_id: 's2', name: 'BORA Imani', status: null, value: null, version: null, departed: false}]}),
  putGradeCell: (...a: unknown[]) => (put as any)(...a),
}));
vi.mock('../src/pedagogy_cache', () => ({cachedSheet: () => null, rememberSheet: () => undefined}));

it('une cote à la fois : pavé, maximum, Suivant, Absent, bilan', async () => {
  window.matchMedia = ((q: string) => ({matches: true, media: q, addEventListener() {}, removeEventListener() {}})) as any;
  localStorage.setItem('edusync.grades.onebyone.seen', '1');
  const {GradeEntry} = await import('../src/pedagogy_grades');
  render(<GradeEntry token="t" classId="c" course="FR" onBack={() => undefined}/>);
  const keys = await screen.findByRole('group', {name: 'Clavier des cotes'});
  const key = (k: string) => fireEvent.click(Array.from(keys.querySelectorAll('button')).find(b => b.textContent === k)!);
  key('2'); key('5');
  expect(screen.getByRole('alert').textContent).toContain('Au maximum 20');                 // 25 refused on the keypad
  key('Suivant ›');
  await waitFor(() => expect(put).toHaveBeenCalledWith('t', expect.objectContaining({student_id: 's1', input: '2'})));
  expect(await screen.findByText('BORA Imani')).toBeTruthy();
  key('Absent'); key('Suivant ›');
  await waitFor(() => expect(put).toHaveBeenCalledWith('t', expect.objectContaining({student_id: 's2', input: 'a'})));
  expect(await screen.findByLabelText('Bilan de la saisie')).toBeTruthy();
});

// 2026-12-20, seen on a slow machine: a key typed the instant the keypad appeared was wiped (« 15 » became « 5 »).
it('une touche tapée dès que le pavé apparaît n’est pas perdue', async () => {
  cleanup();
  const {GradeEntry} = await import('../src/pedagogy_grades');
  const press = (k: string) => Array.from(document.querySelectorAll<HTMLButtonElement>('.pob-keys button')).find(b => b.textContent === k)!.click();
  let typed = false;
  const seen = new MutationObserver(() => { if (!typed && document.querySelector('.pob-keys')) { typed = true; press('1'); } });
  seen.observe(document.body, {childList: true, subtree: true});
  render(<GradeEntry token="t" classId="c" course="FR" onBack={() => undefined}/>);
  await screen.findByRole('group', {name: 'Clavier des cotes'});
  await waitFor(() => expect(typed).toBe(true)); seen.disconnect();
  fireEvent.click(Array.from(document.querySelectorAll('.pob-keys button')).find(b => b.textContent === '5')!);
  await waitFor(() => expect(document.querySelector('.pob-val')!.textContent).toContain('15'));
});
