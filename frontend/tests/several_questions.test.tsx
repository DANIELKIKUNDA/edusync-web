// @vitest-environment jsdom
import React from 'react';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';

const preview = vi.fn();
vi.mock('../src/document_io', () => ({previewPdf: (...a: unknown[]) => preview(...a)}));
import SeveralQuestionsButton, {SeveralQuestions} from '../src/several_questions';

const ANSWER = {sentence: '2 écoles organisent Mécanique Automobile.', figures: [], rows: [{title: 'Lycée Mapendo', detail: 'Lubumbashi', value: '', share: null}], total_rows: 1, notes: [], screen: null, understood: true, proposed: ['Combien d’élèves avons-nous ?']};
const calls: [string, unknown][] = []; let status = 200;
beforeEach(() => {
  calls.length = 0; status = 200; preview.mockReset();
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    calls.push([path, init?.body && JSON.parse(String(init.body))]);
    if (path.endsWith('/examples')) return new Response(JSON.stringify({items: ['Quelles options sont organisées ?']}));
    return path.endsWith('/print') ? new Response('%PDF') : new Response(JSON.stringify(status === 200 ? ANSWER : {detail: 'Refusé.'}), {status});
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const type = (text: string) => { fireEvent.change(screen.getByLabelText('Posez votre question', {selector: 'input'}), {target: {value: text}}); fireEvent.click(screen.getByRole('button', {name: 'Demander'})); };

it('asks about the schools of the organisation, and prints the answer', async () => {
  render(<SeveralQuestions token="t" space="organisation"/>);
  type('combien d’écoles organisent la mécanique auto');
  expect(await screen.findByText(ANSWER.sentence)).toBeTruthy(); expect(screen.getByText('Lycée Mapendo')).toBeTruthy();
  expect(calls.some(([p, b]) => p.endsWith('/organisation/questions') && (b as {question: string}).question.includes('mécanique'))).toBe(true);
  fireEvent.click(screen.getByRole('button', {name: 'Imprimer la réponse'})); await waitFor(() => expect(preview).toHaveBeenCalled());
  expect(calls[calls.length - 1][0]).toContain('/organisation/questions/print');
});

it('the platform has its own door, opened by the floating button', async () => {
  render(<SeveralQuestionsButton token="t" space="platform"/>);
  fireEvent.click(screen.getByRole('button', {name: 'Poser une question'}));
  fireEvent.click(await screen.findByRole('button', {name: 'Quelles options sont organisées ?'}));
  expect(await screen.findByText(ANSWER.sentence)).toBeTruthy(); expect(calls.some(([p]) => p.endsWith('/platform/questions/ask'))).toBe(true);
});

it('a refusal is said, never an empty answer', async () => {
  status = 403; render(<SeveralQuestions token="t" space="platform"/>); type('combien d’écoles');
  expect(await screen.findByText('Refusé.')).toBeTruthy(); expect(screen.queryByRole('article')).toBeNull();
});
