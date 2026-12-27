// @vitest-environment jsdom
import React from 'react';
import {afterEach, expect, test, vi} from 'vitest';
import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {OrganisationResultsPage} from '../src/organisation_results';

const line = (code: string, label: string, rate: number | null, more = {}) => ({code, label, schools: 1, classes: 2, waiting_classes: 0, taking_part: 20, passed: 15, rate, detail: [], ...more});
const whole = {organisation: 'Groupe', sections: [{code: 'PRIMAIRE', label: 'Primaire', columns: [{code: 'P1', label: '1re période'}, {code: 'P2', label: '2e période'}]}, {code: 'SECONDAIRE', label: 'Secondaire', columns: [{code: 'P1', label: '1re période'}]}],
  section: 'PRIMAIRE', column: 'P2', names: true, schools: 2, total: line('', 'Total', 75, {waiting_classes: 1}), by_level: [line('5e', '5e primaire', 75, {detail: [line('s1', 'École A', 75)]})], by_option: [],
  by_school: [line('s1', 'École A', 75)], missing: [{id: 's2', name: 'École B', why: 'Résultats pas encore proclamés'}],
  best: [{student_id: 'p', place: 1, name: 'KABEYA Anna', sex: 'F', school_id: 's1', school: 'École A', class: '5e A', percent: '91,0', mention: 'Excellent'}], best_by_option: []};
const serve = (d: unknown) => { const f = vi.fn(async (_url: string) => new Response(JSON.stringify(d), {status: 200})); vi.stubGlobal('fetch', f); return f; };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test('compares the schools, names the missing one, and shows the best with their school', async () => {
  serve(whole); const open = vi.fn(); render(<OrganisationResultsPage token="t" onSchool={open}/>);
  await screen.findByText('KABEYA Anna');
  expect(screen.getByText('École A · 5e A · Excellent')).toBeTruthy(); expect(screen.getByText('École B')).toBeTruthy();
  expect(screen.getByText('1 classe pas encore proclamée')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', {name: /École A/})); expect(open).toHaveBeenCalledWith('s1');
});

test('another section starts again from its own usual period', async () => {
  const f = serve(whole); render(<OrganisationResultsPage token="t" onSchool={() => {}}/>);
  fireEvent.change(await screen.findByLabelText(/Résultats de/), {target: {value: 'P1'}});
  await screen.findByText('KABEYA Anna'); expect(f.mock.calls.at(-1)![0]).toContain('?section=PRIMAIRE&column=P1');
  fireEvent.click(screen.getByRole('button', {name: 'Secondaire'}));
  await screen.findByText('KABEYA Anna'); expect(f.mock.calls.at(-1)![0]).toMatch(/\?section=SECONDAIRE$/);
});

test('without the names, no pupil and the reason', async () => {
  const {best: _b, best_by_option: _o, ...rest} = whole; serve({...rest, names: false}); render(<OrganisationResultsPage token="t" onSchool={() => {}}/>);
  expect(await screen.findByText(/ne voit pas les noms/)).toBeTruthy();
});
