// @vitest-environment jsdom
import React from 'react';
import {afterEach, expect, test, vi} from 'vitest';
import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {OrganisationWorkPage, WorkGlance} from '../src/organisation_work';

const task = (code: string, label: string, done: number, total: number) => ({code, label, done, total, left: total - done, share: Math.floor(done * 100 / total)});
const danger = {pupils: 40, both: 3, absent: 2, failing: 5, share: 7.5};
const whole = {organisation: 'Groupe', on: '2027-01-22', schools: 3, up_to_date: 1, danger, by_school: [{id: 's1', name: 'École A', last_use: null, to_finish: 1, tasks: [task('PHONES', 'Élèves avec un numéro de la famille', 30, 40), task('BIRTHS', 'Élèves avec une date de naissance', 40, 40)], danger},
  {id: 's2', name: 'École B', last_use: '2027-01-21', to_finish: 0, tasks: [], danger: null}], missing: [{id: 's3', name: 'École C', why: 'Aucune année scolaire en cours'}]};
const serve = (d: unknown) => vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(d), {status: 200})));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test('a school opens to what is left, then to its own page; the danger is counted', async () => {
  serve(whole); const open = vi.fn(); render(<OrganisationWorkPage token="t" onSchool={open}/>);
  fireEvent.click((await screen.findAllByRole('button', {name: /École A/}))[0]);
  expect(screen.getByText('30 sur 40')).toBeTruthy(); expect(screen.getByText('Fini')).toBeTruthy(); expect(screen.getByText('Tout est fini')).toBeTruthy(); expect(screen.getByText(/Personne n’a encore ouvert EduSync/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', {name: 'Ouvrir l’école'})); expect(open).toHaveBeenCalledWith('s1'); expect(screen.getByText('Élèves en danger', {selector: 'b'})).toBeTruthy();
});

test('without the right nothing is said of danger; the home says how many schools are late', async () => {
  serve({...whole, danger: null}); render(<OrganisationWorkPage token="t" onSchool={() => {}}/>); await screen.findByText('École C'); expect(screen.queryByText(/en danger/i)).toBeNull(); cleanup();
  render(<WorkGlance token="t" onOpen={() => {}}/>); expect(await screen.findByText('1 école a du travail à finir')).toBeTruthy();
});
