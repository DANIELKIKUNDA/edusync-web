// @vitest-environment jsdom
import {readFileSync} from 'node:fs';
import React from 'react';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';

const ask = vi.fn(), examples = vi.fn(), lessons = vi.fn(), keep = vi.fn(), pdf = vi.fn();
vi.mock('../src/api', () => ({askQuestion: (...a: unknown[]) => ask(...a), myLessons: (...a: unknown[]) => lessons(...a), keepLessons: (...a: unknown[]) => keep(...a), recoveryDirectionReportPdf: (...a: unknown[]) => pdf(...a), questionExamples: (...a: unknown[]) => examples(...a)}));
import {QuestionBox, QuestionButton} from '../src/questions_box';
import {UserFacingError} from '../src/platform/errors';
import {takeUnpaid} from '../src/unpaid_nav';

const ANSWER = {sentence: '2 élèves ne sont pas en ordre pour septembre.', figures: [{title: 'Pas en ordre', detail: '', value: '2'}], rows: [{title: 'KABONGO Amani', detail: '7e A', value: '20 000 FC'}],
  total_rows: 2, notes: ['J’ai lu : « septembre » pour « septanbre ».'], screen: {key: 'UNPAID', label: 'Voir « Qui n’a pas payé ? »', period_order: 1}, understood: true, proposed: []};
beforeEach(() => { sessionStorage.clear(); localStorage.clear(); lessons.mockReset(); keep.mockReset(); keep.mockResolvedValue(true); pdf.mockReset(); ask.mockReset(); examples.mockReset(); examples.mockResolvedValue({items: ['Qui est absent aujourd’hui ?']}); });
afterEach(cleanup);
const menu = (...keys: string[]) => keys.map(key => ({key, label: key === 'finance' ? 'Centre financier' : key}));
const type = (text: string) => { fireEvent.change(screen.getByLabelText('Posez votre question', {selector: 'input'}), {target: {value: text}}); fireEvent.click(screen.getByRole('button', {name: 'Demander'})); };

it('shows the answer, what was corrected, how many more there are, and opens the same list', async () => {
  ask.mockResolvedValue(ANSWER); const open = vi.fn();
  render(<QuestionBox token="t" person="m1" menu={menu('home', 'finance')} onOpen={open}/>);
  type('qui n’a pas payé septanbre');
  expect(await screen.findByText(ANSWER.sentence)).toBeTruthy();
  expect(screen.getByText('KABONGO Amani')).toBeTruthy(); expect(screen.getByText(/J’ai lu/)).toBeTruthy(); expect(screen.getByText(/Et 1 de plus/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button', {name: /Qui n’a pas payé/}));
  expect(open).toHaveBeenCalledWith('finance'); expect(takeUnpaid()).toMatchObject({periodOrder: 1});
});

it('asked while the session is being taken back: it waits and leaves with the new session', async () => {
  ask.mockRejectedValueOnce(new UserFacingError('Réessayez dans un instant.', 'SESSION_RESTORING')).mockResolvedValue(ANSWER);
  const view = render(<QuestionBox token="ancien" person="m1" menu={menu('finance')} onOpen={vi.fn()}/>);
  type('qui n’a pas payé'); view.rerender(<QuestionBox token="nouveau" person="m1" menu={menu('finance')} onOpen={vi.fn()}/>);
  expect(await screen.findByText(ANSWER.sentence, {}, {timeout: 3000})).toBeTruthy(); expect(ask).toHaveBeenLastCalledWith('nouveau', 'qui n’a pas payé', []);
});

it('the star of the top bar opens the same box, and an answer about a pupil opens the record', async () => {
  ask.mockResolvedValue({...ANSWER, screen: {key: 'STUDENT', label: 'Ouvrir sa fiche', period_order: null, student_id: 's1'}}); const open = vi.fn();
  render(<QuestionButton token="t" person="m1" menu={menu('students')} onOpen={open}/>);
  fireEvent.click(screen.getByRole('button', {name: 'Poser une question'})); type('combien de mois Kasongo a payé');
  fireEvent.click(await screen.findByRole('button', {name: 'Ouvrir sa fiche'}));
  expect(open).toHaveBeenCalledWith('students'); expect(sessionStorage.getItem('edusync.students.open')).toBe('s1'); expect(screen.queryByRole('dialog')).toBeNull();
});

it('never offers a screen the person does not have', async () => {
  ask.mockResolvedValue(ANSWER);
  render(<QuestionBox token="t" person="m1" menu={menu('home')} onOpen={vi.fn()}/>);
  type('qui n’a pas payé');
  await screen.findByText(ANSWER.sentence); expect(screen.queryByRole('button', {name: /Qui n’a pas payé/})).toBeNull();
});

it('the place of the examples is kept until they come: « Demander » does not move under the finger', async () => {
  let come: (v: unknown) => void = () => {}; examples.mockImplementation(() => new Promise(r => { come = r; }));
  const {container} = render(<QuestionBox token="t" person="m1" menu={menu('finance')} onOpen={vi.fn()}/>);
  expect(container.querySelector('.qa-waiting')).toBeTruthy();
  come({items: ['Qui est absent aujourd’hui ?']});
  await screen.findByRole('button', {name: 'Qui est absent aujourd’hui ?'}); expect(container.querySelector('.qa-waiting')).toBeNull();
});

it('one tap on an example asks it', async () => {
  ask.mockResolvedValue({...ANSWER, rows: [], total_rows: 0});
  render(<QuestionBox token="t" person="m1" menu={menu('finance')} onOpen={vi.fn()}/>);
  fireEvent.click(await screen.findByRole('button', {name: 'Qui est absent aujourd’hui ?'}));
  await waitFor(() => expect(ask).toHaveBeenCalledWith('t', 'Qui est absent aujourd’hui ?', []));
});

it('a late answer never replaces the one to the last question', async () => {
  let first: (v: unknown) => void = () => {}; ask.mockImplementationOnce(() => new Promise(r => { first = r; })).mockResolvedValueOnce({...ANSWER, sentence: 'La seconde.'});
  render(<QuestionBox token="t" person="m1" menu={menu('finance')} onOpen={vi.fn()}/>);
  type('première'); fireEvent.click(await screen.findByRole('button', {name: 'Qui est absent aujourd’hui ?'}).catch(() => screen.getByLabelText('Posez votre question', {selector: 'input'})));
  fireEvent.submit(screen.getByLabelText('Posez votre question', {selector: 'input'}).closest('form')!);
  expect(await screen.findByText('La seconde.')).toBeTruthy();
  first({...ANSWER, sentence: 'La première, en retard.'}); await Promise.resolve();
  expect(screen.queryByText('La première, en retard.')).toBeNull();
});

it('« et en 7e ? » leaves with the question before; a question not understood does not break the conversation', async () => {
  ask.mockResolvedValueOnce({...ANSWER, sentence: 'Un.'}).mockResolvedValueOnce({...ANSWER, sentence: 'Pas compris.', understood: false, screen: null}).mockResolvedValueOnce({...ANSWER, sentence: 'Trois.', goes_on: true}).mockResolvedValueOnce({...ANSWER, sentence: 'Quatre.'});
  render(<QuestionBox token="t" person="m1" menu={menu('finance')} onOpen={vi.fn()}/>);
  type('qui n’a pas payé'); await screen.findByText('Un.'); type('blabla'); await screen.findByText('Pas compris.');
  type('et en 7e'); await screen.findByText('Trois.'); expect(ask).toHaveBeenLastCalledWith('t', 'et en 7e', ['qui n’a pas payé']); expect(screen.getByText(/suite de votre question/)).toBeTruthy();
  type('et en 8e'); await screen.findByText('Quatre.'); expect(ask).toHaveBeenLastCalledWith('t', 'et en 8e', ['qui n’a pas payé', 'et en 7e']);
});

it('the list to keep is the one of the answer: same currency, same fee, same month', async () => {
  pdf.mockResolvedValue(new Blob(['%PDF'])); URL.createObjectURL = () => 'blob:x'; const shown = vi.fn(); window.addEventListener('edusync:pdf-preview', shown);
  ask.mockResolvedValue({...ANSWER, documents: [{key: 'UNPAID_PDF', label: 'Télécharger la liste', currency: 'CDF', fee_id: 'f1', period_order: 1}]});
  render(<QuestionBox token="t" person="m1" menu={menu('finance')} onOpen={vi.fn()}/>);
  type('qui n’a pas payé'); fireEvent.click(await screen.findByRole('button', {name: 'Télécharger la liste'}));
  await waitFor(() => expect(shown).toHaveBeenCalled()); expect(pdf).toHaveBeenCalledWith('t', {currency: 'CDF', feeTypeId: 'f1', periodOrder: 1});
});

it('a lesson lights the real button, waits for the person to touch it, and is remembered', async () => {
  const rects = vi.spyOn(HTMLElement.prototype, 'getClientRects').mockReturnValue([{}] as unknown as DOMRectList);
  lessons.mockResolvedValue({items: [{title: 'Ouvrir la caisse', steps: ['Ouvrez « Finances », puis « Caisse ».', 'Touchez « Ouvrir ma caisse ».'], screen: {key: 'CASH', label: 'Ouvrir la caisse', period_order: null}}]});
  ask.mockResolvedValue({...ANSWER, rows: [], figures: [], total_rows: 0, screen: {key: 'LESSONS', label: 'Voir mes leçons', period_order: null}});
  const cash = vi.fn();
  render(<><button>Centre financier</button><button onClick={cash}>Caisse</button><button>Ouvrir ma caisse</button><QuestionButton token="t" person="m1" menu={menu('finance')} onOpen={vi.fn()}/></>);
  fireEvent.click(screen.getByRole('button', {name: 'Poser une question'})); type('apprends-moi');
  fireEvent.click(await screen.findByRole('button', {name: /Ouvrir la caisse.*Commencer/}));
  const teacher = screen.getByRole('region', {name: 'Leçon : Ouvrir la caisse'});
  expect(teacher.textContent).toContain('Étape 1 sur 2'); expect(teacher.textContent).toContain('Centre financier'); expect(document.querySelector('.qa-light')).toBeTruthy(); expect(cash).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', {name: 'Centre financier'})); await new Promise(r => setTimeout(r, 300)); expect(teacher.textContent).toContain('Étape 1 sur 2');
  fireEvent.click(screen.getByRole('button', {name: 'Caisse'})); await waitFor(() => expect(teacher.textContent).toContain('Étape 2 sur 2'));
  fireEvent.click(screen.getByRole('button', {name: 'J’ai compris'})); expect(JSON.parse(localStorage.getItem('edusync.lessons.m1')!)).toEqual(['Ouvrir la caisse']);
  rects.mockRestore();
});

it('without network: a figure comes from the copies with its hour, « comment » from the lessons, and what is not kept says so', async () => {
  const read = (n: string) => JSON.parse(readFileSync(`../contracts/${n}.json`, 'utf8')), {shared, people} = read('QUESTION_POCKET'), {pocket, copies} = read('QUESTION_ANSWERS');
  lessons.mockResolvedValue({...people.caisse.pocket, ...pocket, items: people.caisse.pocket.items, reading: shared.reading}); ask.mockRejectedValue(new UserFacingError('Connexion impossible.'));
  const off = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false), net = vi.fn(async (path: string) => {
    if (!copies[path]) throw new Error('Connexion impossible.');
    return new Response(JSON.stringify(copies[path]), {headers: {'X-EduSync-Cached-At': String(Date.now())}});
  });
  vi.stubGlobal('fetch', net);
  try {
    render(<QuestionBox token="t" person="m1" menu={menu('finance', 'headcounts')} onOpen={vi.fn()}/>);
    expect(await screen.findByRole('button', {name: 'Combien est entré aujourd’hui ?'})).toBeTruthy();
    type('combien de filles avons-nous');
    expect(await screen.findByText(/663 filles fréquentent l’école/)).toBeTruthy(); expect(screen.getByText(/chiffres de \d+ h \d\d/).className).toContain('qa-offline');
    expect(screen.queryByText(/Cette réponse est-elle juste/)).toBeNull();                    // it could not be sent
    type('et les garçons'); expect(await screen.findByText(/660 garçons/)).toBeTruthy(); expect(screen.getByText(/suite de votre question/)).toBeTruthy();
    type('coment ouvrir la caise');
    expect(await screen.findByText('Ouvrir la caisse', {selector: '.qa-sentence'})).toBeTruthy(); expect(screen.getByRole('button', {name: /Montrez-moi/})).toBeTruthy();
    type('combien d’élèves inscrits en septembre');
    expect(await screen.findByText(/Il faut Internet pour cette question/)).toBeTruthy(); expect(screen.queryByText('Ouvrir la caisse', {selector: '.qa-sentence'})).toBeNull();
  } finally { off.mockRestore(); vi.unstubAllGlobals(); }
});

it('the lessons are kept as soon as the button is there, before any question — asked again until the session is ready, then never more', async () => {
  keep.mockRejectedValueOnce(new Error('session')).mockResolvedValueOnce(false /* the device's own copy */).mockResolvedValue(true);
  const at = (token: string) => <QuestionButton token={token} person="m1" menu={menu('students')} onOpen={vi.fn()}/>;
  const {rerender} = render(at('t')); await waitFor(() => expect(keep).toHaveBeenCalledTimes(3), {timeout: 4000});      // the same session, without touching anything
  rerender(at('newer')); await new Promise(r => setTimeout(r, 30)); expect(keep).toHaveBeenCalledTimes(3);
});
