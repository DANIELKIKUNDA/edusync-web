// @vitest-environment jsdom
// 2026-12-20 (robot): « Abs. » touched while P1 was loading was saved in P2, the period still on the screen.
import React from 'react';
import {act, cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {beforeEach, expect, it, vi} from 'vitest';

const sheet = (code: string, value: number) => ({class: {id: 'c', label: '1re A'}, course: {code: 'FR', label: 'Français'}, can_enter: true, catch_up: false,
  period: {code, label: `période ${code}`, max: 20, state: 'ONGOING', allowed: true},
  periods: ['P1', 'P2'].map(x => ({code: x, allowed: true, state: 'ONGOING'})),
  pupils: [{student_id: 's1', name: 'AMANI Hope', status: 'NOTE', value, version: 1, departed: false}]});
let answers: Record<string, (s: unknown) => void> = {};
let again: ReturnType<typeof render>;
let saved: (r: unknown) => void = () => undefined;
const put = vi.fn((_t: string, _b: unknown) => new Promise(r => { saved = r; }));
vi.mock('../src/api', async (orig) => ({
  ...(await orig() as object),
  getGradeSheet: (_t: string, _c: string, _k: string, period?: string) => period ? new Promise(r => { answers[period] = r; }) : Promise.resolve(sheet('P2', 12)),
  putGradeCell: (...a: unknown[]) => (put as any)(...a),
}));
vi.mock('../src/pedagogy_cache', () => ({cachedSheet: () => null, rememberSheet: () => undefined}));
const cell = () => screen.queryByRole('textbox', {name: /^Cote de AMANI/}) as HTMLInputElement | null;
const tab = (code: string) => screen.getAllByRole('tab').find(t => t.textContent!.startsWith(code))!;

beforeEach(async () => {
  cleanup(); put.mockClear(); answers = {};
  window.matchMedia = ((q: string) => ({matches: false, media: q, addEventListener() {}, removeEventListener() {}})) as any;
  const {GradeEntry} = await import('../src/pedagogy_grades');
  again = render(<GradeEntry token="t" classId="c" course="FR" onBack={() => undefined}/>);
  await waitFor(() => expect(cell()!.value).toBe('12'));
});

it('pendant le chargement, aucune case de l’ancienne période ne reste à toucher', async () => {
  fireEvent.click(tab('P1'));
  expect(cell()).toBeNull();
  expect(screen.queryByRole('button', {name: 'AMANI Hope absent'})).toBeNull();
  expect(tab('P1').getAttribute('aria-selected')).toBe('true');
  await act(async () => answers.P1(sheet('P1', 7)));
  expect(cell()!.value).toBe('7');
  fireEvent.click(screen.getByRole('button', {name: 'AMANI Hope absent'}));
  expect(put).toHaveBeenCalledWith('t', expect.objectContaining({period: 'P1', input: 'a'}));
});

it('une cote tapée juste avant de changer part dans sa période et ne s’affiche pas dans la nouvelle', async () => {
  fireEvent.change(cell()!, {target: {value: '15'}});
  fireEvent.click(tab('P1'));
  expect(put).toHaveBeenCalledTimes(1);
  expect(put).toHaveBeenCalledWith('t', expect.objectContaining({period: 'P2', input: '15'}));
  await act(async () => answers.P1(sheet('P1', 7)));
  await act(async () => saved({status: 'NOTE', value: 15, version: 2}));
  expect(cell()!.value).toBe('7');
});

it('deux touches rapides : la réponse en retard de la première période est ignorée', async () => {
  fireEvent.click(tab('P1')); fireEvent.click(tab('P2'));
  await act(async () => answers.P2(sheet('P2', 12)));
  await act(async () => answers.P1(sheet('P1', 7)));
  expect(cell()!.value).toBe('12');
});

// 2027-01-02 (robot): the session renewed its token while the teacher was filling the 1st period; the sheet came back to the
// period of the day by itself and the mark was saved there.
it('la session qui se renouvelle ne change ni la période ni ce qui est tapé', async () => {
  const {GradeEntry} = await import('../src/pedagogy_grades');
  fireEvent.click(tab('P1'));
  await act(async () => answers.P1(sheet('P1', 7)));
  fireEvent.change(cell()!, {target: {value: '9'}});
  await act(async () => again.rerender(<GradeEntry token="t2" classId="c" course="FR" onBack={() => undefined}/>));
  expect(tab('P1').getAttribute('aria-selected')).toBe('true');
  expect(cell()!.value).toBe('9');
  fireEvent.blur(cell()!);
  expect(put).toHaveBeenCalledWith('t2', expect.objectContaining({period: 'P1', input: '9', expected_version: 1}));
});
