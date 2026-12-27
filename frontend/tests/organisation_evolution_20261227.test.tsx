// @vitest-environment jsdom
import React from 'react';
import {afterEach, expect, test, vi} from 'vitest';
import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {EvolutionGlance, OrganisationEvolutionPage} from '../src/organisation_evolution';

const line = (code: string, label: string, more = {}) => ({code, label, schools: 1, pupils: 60, pupils_last: 100, difference: -40, growth: -40, shrinking: true, girls_share: 50, girls_share_last: 48, dropouts: 6, dropouts_same_day: 2,
  dropouts_last_year: 9, new: 35, expected: 50, back: 20, not_back: 30, back_rate: 40, detail: [], ...more});
const whole = {organisation: 'Groupe', movements: true, years: [{last: '2025-2026', now: '2026-2027'}], schools: 2, total: line('', 'Total'), by_school: [line('s1', 'École A')],
  by_section: [line('PRIMAIRE', 'Primaire', {detail: [line('s1', 'École A')]})], by_level: [], missing: [{id: 's2', name: 'École B', why: 'Pas d’année précédente dans EduSync'}]};
const rates = {sections: [{code: 'PRIMAIRE', label: 'Primaire', columns: [{code: 'P1', label: '1re période'}]}], section: 'PRIMAIRE', column: 'P1', total: {code: '', label: 'Total', rate: 70, rate_last: 75, difference: -5},
  by_school: [{code: 's1', label: 'École A', rate: 70, rate_last: 75, difference: -5}]};
const serve = (d: unknown) => { const f = vi.fn(async (url: string) => new Response(JSON.stringify(url.includes('/evolution/results') ? rates : d), {status: 200})); vi.stubGlobal('fetch', f); return f; };
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test('says the gap in words, who did not come back, and the school that cannot be compared', async () => {
  serve(whole); const open = vi.fn(); render(<OrganisationEvolutionPage token="t" results onSchool={open}/>);
  expect(await screen.findByText('École B')).toBeTruthy(); expect(screen.getAllByText('40 élèves de moins (−40 %)').length).toBeGreaterThan(0);
  expect(screen.getAllByText('30 pas revenus sur 50 attendus').length).toBeGreaterThan(0); expect(await screen.findByText(/75 % l’an passé : 5 points de moins/)).toBeTruthy();
  fireEvent.click(screen.getAllByRole('button', {name: /École A/})[0]); expect(open).toHaveBeenCalledWith('s1');
});

test('the results are not even asked without the right; nothing on the home before two years', async () => {
  const f = serve(whole); render(<OrganisationEvolutionPage token="t" results={false} onSchool={() => {}}/>); await screen.findByText('École B');
  expect(f.mock.calls.some(c => String(c[0]).includes('/results'))).toBe(false); cleanup();
  serve({...whole, years: []}); const {container} = render(<EvolutionGlance token="t" onOpen={() => {}}/>); await new Promise(r => setTimeout(r, 20)); expect(container.innerHTML).toBe('');
});
