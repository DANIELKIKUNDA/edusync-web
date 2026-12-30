// @vitest-environment jsdom
import React from 'react';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';

const ask = vi.fn(), examples = vi.fn();
vi.mock('../src/api', () => ({askQuestion: (...a: unknown[]) => ask(...a), questionExamples: (...a: unknown[]) => examples(...a)}));
import {QuestionBox, QuestionButton} from '../src/questions_box';
import {UserFacingError} from '../src/platform/errors';
import {takeUnpaid} from '../src/unpaid_nav';

const ANSWER = {sentence: '2 élèves ne sont pas en ordre pour septembre.', figures: [{title: 'Pas en ordre', detail: '', value: '2'}], rows: [{title: 'KABONGO Amani', detail: '7e A', value: '20 000 FC'}],
  total_rows: 2, notes: ['J’ai lu : « septembre » pour « septanbre ».'], screen: {key: 'UNPAID', label: 'Voir « Qui n’a pas payé ? »', period_order: 1}, understood: true, proposed: []};
beforeEach(() => { sessionStorage.clear(); ask.mockReset(); examples.mockReset(); examples.mockResolvedValue({items: ['Qui est absent aujourd’hui ?']}); });
afterEach(cleanup);
const type = (text: string) => { fireEvent.change(screen.getByLabelText('Posez votre question', {selector: 'input'}), {target: {value: text}}); fireEvent.click(screen.getByRole('button', {name: 'Demander'})); };

it('shows the answer, what was corrected, how many more there are, and opens the same list', async () => {
  ask.mockResolvedValue(ANSWER); const open = vi.fn();
  render(<QuestionBox token="t" modules={['home', 'finance']} onOpen={open}/>);
  type('qui n’a pas payé septanbre');
  expect(await screen.findByText(ANSWER.sentence)).toBeTruthy();
  expect(screen.getByText('KABONGO Amani')).toBeTruthy(); expect(screen.getByText(/J’ai lu/)).toBeTruthy(); expect(screen.getByText(/Et 1 de plus/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', {name: /Qui n’a pas payé/}));
  expect(open).toHaveBeenCalledWith('finance'); expect(takeUnpaid()).toMatchObject({periodOrder: 1});
});

it('asked while the session is being taken back: it waits and leaves with the new session', async () => {
  ask.mockRejectedValueOnce(new UserFacingError('Réessayez dans un instant.', 'SESSION_RESTORING')).mockResolvedValue(ANSWER);
  const view = render(<QuestionBox token="ancien" modules={['finance']} onOpen={vi.fn()}/>);
  type('qui n’a pas payé'); view.rerender(<QuestionBox token="nouveau" modules={['finance']} onOpen={vi.fn()}/>);
  expect(await screen.findByText(ANSWER.sentence, {}, {timeout: 3000})).toBeTruthy(); expect(ask).toHaveBeenLastCalledWith('nouveau', 'qui n’a pas payé');
});

it('the star of the top bar opens the same box, and an answer about a pupil opens the record', async () => {
  ask.mockResolvedValue({...ANSWER, screen: {key: 'STUDENT', label: 'Ouvrir sa fiche', period_order: null, student_id: 's1'}}); const open = vi.fn();
  render(<QuestionButton token="t" modules={['students']} onOpen={open}/>);
  fireEvent.click(screen.getByRole('button', {name: 'Poser une question'})); type('combien de mois Kasongo a payé');
  fireEvent.click(await screen.findByRole('button', {name: 'Ouvrir sa fiche'}));
  expect(open).toHaveBeenCalledWith('students'); expect(sessionStorage.getItem('edusync.students.open')).toBe('s1'); expect(screen.queryByRole('dialog')).toBeNull();
});

it('never offers a screen the person does not have', async () => {
  ask.mockResolvedValue(ANSWER);
  render(<QuestionBox token="t" modules={['home']} onOpen={vi.fn()}/>);
  type('qui n’a pas payé');
  await screen.findByText(ANSWER.sentence); expect(screen.queryByRole('button', {name: /Qui n’a pas payé/})).toBeNull();
});

it('one tap on an example asks it', async () => {
  ask.mockResolvedValue({...ANSWER, rows: [], total_rows: 0});
  render(<QuestionBox token="t" modules={['finance']} onOpen={vi.fn()}/>);
  fireEvent.click(await screen.findByRole('button', {name: 'Qui est absent aujourd’hui ?'}));
  await waitFor(() => expect(ask).toHaveBeenCalledWith('t', 'Qui est absent aujourd’hui ?'));
});

it('a late answer never replaces the one to the last question', async () => {
  let first: (v: unknown) => void = () => {}; ask.mockImplementationOnce(() => new Promise(r => { first = r; })).mockResolvedValueOnce({...ANSWER, sentence: 'La seconde.'});
  render(<QuestionBox token="t" modules={['finance']} onOpen={vi.fn()}/>);
  type('première'); fireEvent.click(await screen.findByRole('button', {name: 'Qui est absent aujourd’hui ?'}).catch(() => screen.getByLabelText('Posez votre question', {selector: 'input'})));
  fireEvent.submit(screen.getByLabelText('Posez votre question', {selector: 'input'}).closest('form')!);
  expect(await screen.findByText('La seconde.')).toBeTruthy();
  first({...ANSWER, sentence: 'La première, en retard.'}); await Promise.resolve();
  expect(screen.queryByText('La première, en retard.')).toBeNull();
});
