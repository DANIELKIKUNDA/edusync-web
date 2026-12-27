// @vitest-environment jsdom
import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react';
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';

const zero = {girls: 0, boys: 0, total: 0, percent: ''}, some = (total: number) => ({girls: total, boys: 0, total, percent: '50,0'});
const counts = {enrolled: some(4), left: some(1), taking_part: some(3), passed: some(2), passed_after: zero, waiting: zero, failed: some(1), unranked: zero};
const pupil = (place: number, name: string, sex = 'F') => ({student_id: name, place, name, sex, class: '4e Péd', percent: '81,5', mention: 'Excellent'});
const columns = [{code: 'P1', label: '1re période'}, {code: 'TG', label: 'Année (total général)'}];
const api = vi.hoisted(() => ({getHonoursSections: vi.fn(), getHonours: vi.fn(), downloadHonours: vi.fn(async () => undefined)}));
vi.mock('../src/api', () => api);
import {HonoursTab} from '../src/pedagogy_honours';

const answer = (code: string, column: string) => code === 'MATERNELLE'
  ? {section: {code, label: 'Maternelle', marked: false}, year: '2026-2027', column: {code: 'TG', label: ''}, counts: {...counts, enrolled: zero}, best: [], groups: [], classes: [{id: 'm', label: '1re mat', titular: '', ready: false, why: 'L’année scolaire n’est pas encore finie', counts, best: []}]}
  : {section: {code, label: 'Secondaire', marked: true}, year: '2026-2027', column: {code: column, label: ''}, counts, best: [pupil(1, 'ANNA'), pupil(2, 'BEN', 'M')], groups: [{label: 'Pédagogie', best: [pupil(1, 'ANNA')]}, {label: 'Scientifique', best: [pupil(1, 'BEN', 'M')]}],
    classes: [{id: 'a', label: '4e Péd', titular: 'M. X', ready: true, why: null, counts, best: [pupil(1, 'ANNA')]}, {id: 'b', label: '8e EB', titular: '', ready: false, why: 'Résultats pas encore proclamés', counts, best: []}]};

const open = async () => {
  api.getHonoursSections.mockResolvedValue({items: [{code: 'MATERNELLE', label: 'Maternelle', classes: 1, marked: false, columns: [{code: 'TG', label: 'Fin d’année'}]}, {code: 'SECONDAIRE', label: 'Secondaire', classes: 2, marked: true, columns}]});
  api.getHonours.mockImplementation(async (_t: string, code: string, column: string) => answer(code, column));
  render(<HonoursTab token="t"/>);
  await screen.findByRole('region', {name: 'Les meilleurs élèves'});
};
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe('palmarès', () => {
  it('opens on a section with marks and shows its best pupils, the class missing named', async () => {
    await open();
    const best = screen.getByRole('region', {name: 'Les meilleurs élèves'});
    expect(within(best).getAllByRole('listitem').map(x => x.textContent)).toEqual(['1reANNA4e Péd · Excellent81,5 %', '2eBEN4e Péd · Excellent81,5 %']);
    expect(screen.getByText('Une classe n’est pas encore dans le palmarès')).toBeTruthy();
  });
  it('opens an option to its pupils', async () => {
    await open();
    const options = screen.getByRole('region', {name: 'Les meilleurs par option'});
    fireEvent.click(within(options).getByRole('button', {name: /Scientifique/}));
    expect(within(options).getAllByText('BEN')).toHaveLength(1);
  });
  it('prints both papers of the section and of the period chosen', async () => {
    await open();
    fireEvent.change(screen.getByLabelText('Résultats de'), {target: {value: 'P1'}});
    fireEvent.click(await screen.findByRole('button', {name: 'Imprimer le tableau d’honneur'}));
    await waitFor(() => expect(api.downloadHonours).toHaveBeenCalledWith('t', 'best', 'SECONDAIRE', 'P1', 'tableau-honneur-secondaire-P1.pdf'));
  });
  it('the maternelle has no period, no best pupils, and says when its palmarès is prepared', async () => {
    await open();
    fireEvent.click(screen.getByRole('button', {name: 'Maternelle'}));
    expect(await screen.findByText(/pendant le dernier mois de l’année/)).toBeTruthy();
    expect(screen.queryByRole('button', {name: 'Imprimer le palmarès'})).toBeNull();
    expect(screen.queryByLabelText('Résultats de')).toBeNull();
    expect(api.getHonours).toHaveBeenLastCalledWith('t', 'MATERNELLE', 'TG', expect.anything());
  });
});
