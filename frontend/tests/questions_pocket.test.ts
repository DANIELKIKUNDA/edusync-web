// The same questions, the same lessons as the server: contracts/QUESTION_POCKET.json is written and checked by backend/tests/test_questions_pocket.py.
import {readFileSync} from 'node:fs';
import {expect, it} from 'vitest';
import {explain, type Pocket} from '../src/questions_pocket';

type Case = {question: string; network?: boolean; list?: boolean; lesson?: string; refused?: string | null; offered?: string[]};
const {shared, people} = JSON.parse(readFileSync(new URL('../../contracts/QUESTION_POCKET.json', import.meta.url), 'utf8')) as {shared: Partial<Pocket>; people: Record<string, {pocket: Pocket; cases: Case[]}>};

for (const [who, {pocket: own, cases}] of Object.entries(people)) it(`without network, ${who}: the lesson the server gives`, () => {
  const pocket = {...own, ...shared} as Pocket;
  const wrong = cases.flatMap(c => {
    const got = explain(pocket, c.question);
    const same = c.network ? got === null : c.list ? got === pocket.list : c.lesson ? got?.lesson === true && got.sentence === pocket.items.find(i => i.title === c.lesson)!.answer.sentence
      : got !== null && !got.lesson && JSON.stringify(got.proposed) === JSON.stringify(c.offered) && got.sentence === (c.refused ? pocket.others.find(o => o.title === c.refused)!.answer : pocket.unknown).sentence;
    return same ? [] : [{...c, got: got?.sentence}];
  });
  expect(wrong).toEqual([]); expect(cases.length).toBeGreaterThan(80);
});
