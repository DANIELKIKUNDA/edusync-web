// @vitest-environment jsdom
import React from 'react';
import {afterEach, expect, test, vi} from 'vitest';
import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {OrganisationAttendancePage} from '../src/organisation_attendance';

const line = (code: string, label: string, more = {}) => ({code, label, called: 300, absent: 45, late: 3, absence_rate: 15, late_rate: 1, calls: 10, expected: 12, missing_calls: 2, unjustified: 40, alarming: true, detail: [], ...more});
const whole = {organisation: 'Groupe', month: '2027-01', until: '2027-01-20', months: ['2027-01', '2026-12'], schools: 2, total: line('', 'Total'), by_school: [line('s1', 'École A')],
  by_section: [line('PRIMAIRE', 'Primaire', {detail: [line('s1', 'École A')]})], by_level: [], missing: [{id: 's2', name: 'École B', why: 'Aucun appel fait dans EduSync ce mois'}]};
const serve = (d: unknown) => { const f = vi.fn(async (_url: string) => new Response(JSON.stringify(d), {status: 200})); vi.stubGlobal('fetch', f); return f; };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test('says the absences, the calls not made and the school apart; another month is asked', async () => {
  const f = serve(whole), open = vi.fn(); render(<OrganisationAttendancePage token="t" onSchool={open}/>);
  expect(await screen.findByText('École B')).toBeTruthy(); expect(screen.getAllByText('2 appels pas faits sur 12').length).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole('button', {name: /École A/})); expect(open).toHaveBeenCalledWith('s1');
  fireEvent.change(screen.getByLabelText(/Mois de/), {target: {value: '2026-12'}});
  await screen.findByText('École B'); expect(f.mock.calls.at(-1)![0]).toMatch(/\/organisation\/attendance\?month=2026-12$/);
});

test('no call at all: said, never 0 % of absences', async () => {
  serve({...whole, total: line('', 'Total', {calls: 0, absence_rate: null}), by_school: [], by_section: []}); render(<OrganisationAttendancePage token="t" onSchool={() => {}}/>);
  expect((await screen.findAllByText('Aucun appel fait dans EduSync ce mois.')).length).toBe(2); expect(screen.queryByText(/%/)).toBeNull();
});
