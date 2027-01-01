// « Comment… ? » without network (owner's document, 31/12/2026). The lessons and every word that recognises them come from the server
// (GET /questions/lessons, kept on the device); this file only finds the lesson the same way as backend/…/questions/domain/guides.py.
// contracts/QUESTION_POCKET.json, checked on both sides, holds questions and the lesson each must give.
import type {Answer, Lesson} from './questions';
import type {KeptFigures} from './questions_kept';
import {isQuestion, Reader, type Read, type ReadingTable, type SchoolWords} from './questions_reading';
import {nearest, withoutElision, type Saying} from './questions_words';

type Found = {title: string; actions: string; objects: string; answer: Answer};
export type Pocket = {items: (Lesson & Found & {question: string; then: string[]})[]; others: Found[]; examples: string[]; list: Answer; unknown: Answer;
  offered: number; taught: Saying[]; reading: ReadingTable; school: SchoolWords; figures: KeptFigures; at?: number | null /* when this copy was made */};

/** The lesson that « Comment… ? » asks for (`asked`: its words). */
export function lesson(pocket: Pocket, asked: string[]): Answer {
  const all: Found[] = [...pocket.items, ...pocket.others], known = [...new Set(all.flatMap(g => `${g.actions} ${g.objects}`.split(' ')))];
  const read = new Set(asked.map(w => known.includes(w) ? w : nearest(w, known) ?? nearest(withoutElision(w), known)));
  const fits = (g: Found) => g.actions.split(' ').some(w => read.has(w)) && g.objects.split(' ').some(w => read.has(w));
  const mine = pocket.items.filter(fits);
  if (mine.length === 1) return {...mine[0].answer, proposed: mine[0].then};
  const near = pocket.items.filter(g => `${g.actions} ${g.objects}`.split(' ').some(w => read.has(w)));
  const offered = (mine.length ? mine : (near.length ? near : pocket.items).slice(0, pocket.offered)).map(g => g.question);
  return {...(mine.length ? pocket.unknown : pocket.others.find(fits)?.answer ?? pocket.unknown), proposed: offered};
}

/** Reads a question with the words kept on the device. */
export const readerOf = (pocket: Pocket) => new Reader(pocket.reading, pocket.school, pocket.taught);
/** A lesson, or the list of them; `null`: the question asks for something else. */
export function lessonFor(pocket: Pocket, q: Read): Answer | null {
  return !isQuestion(q) ? null : q.topic === 'GUIDE' ? lesson(pocket, q.guide) : q.topic === 'LEARN' ? pocket.list : null;
}
export const explain = (pocket: Pocket, text: string) => lessonFor(pocket, readerOf(pocket).understand(text));
