// The device reads every sentence of the training book as the server does: contracts/QUESTION_READING.json is written and checked by
// backend/tests/test_questions_reading.py.
import {readFileSync} from 'node:fs';
import {expect, it} from 'vitest';
import {isQuestion, Reader, type Read, type ReadingTable, type SchoolWords} from '../src/questions_reading';

const file = (name: string) => JSON.parse(readFileSync(new URL(`../../contracts/${name}.json`, import.meta.url), 'utf8'));
const {said, talks} = file('QUESTION_READING') as {said: Record<string, object>; talks: {before: string[]; text: string; read: object; goes_on: boolean}[]};
const {shared} = file('QUESTION_POCKET') as {shared: {reading: ReadingTable; school: SchoolWords}};
const reader = new Reader(shared.reading, shared.school, [{said: ['sous'], means: ['argent'], whole: false}, {said: ['bic', 'rouge'], means: ['combien', 'eleves'], whole: true}]);

const told = (q: Read): object => !isQuestion(q) ? q : Object.fromEntries(Object.entries({...q, classes: q.classes.map(c => c.id), fee: q.fee?.id ?? null})
  .filter(([k, v]) => k === 'topic' || k === 'wanted' || !(v === null || v === '' || v === false || (Array.isArray(v) && !v.length))));
const sorted = (o: object) => JSON.stringify(Object.entries(o).sort(([a], [b]) => a < b ? -1 : 1));

it('every sentence of the book is read as on the server', () => {
  const wrong = Object.entries(said).flatMap(([text, read]) => { const got = told(reader.understand(text)); return sorted(got) === sorted(read) ? [] : [{text, read, got}]; });
  expect(wrong.slice(0, 12)).toEqual([]); expect(wrong.length).toBe(0); expect(Object.keys(said).length).toBeGreaterThan(1000);
});
it('« et en 7e ? » goes on from the same question as on the server', () => {
  const wrong = talks.flatMap(t => { const {q, goesOn} = reader.inConversation(t.text, t.before); return sorted(told(q)) === sorted(t.read) && goesOn === t.goes_on ? [] : [{...t, got: told(q), goesOn}]; });
  expect(wrong).toEqual([]);
});
