// « Comment… ? » without network (owner's document, 31/12/2026). The lessons and every word that recognises them come from the server
// (GET /questions/lessons, kept on the device); this file only reads them the same way as backend/…/questions/domain/words.py and guides.py.
// contracts/QUESTION_POCKET.json, checked on both sides, holds questions and the lesson each must give.
import type {Answer, Lesson} from './questions';

type Found = {title: string; actions: string; objects: string; answer: Answer};
export type Pocket = {items: (Lesson & Found & {question: string; then: string[]})[]; others: Found[]; examples: string[]; list: Answer; unknown: Answer;
  words: {offered: number; learning: string[]; about_us: string[]; silent: string[]; phrases: {words: string[]; learn: boolean}[]; taught: {said: string[]; means: string[]; whole: boolean}[]}};

const SOUNDS = [['eaux', 'o'], ['eau', 'o'], ['aux', 'o'], ['au', 'o'], ['ph', 'f'], ['qu', 'k'], ['ck', 'k'], ['ch', '9'], ['gn', '8'], ['aient', 'e'], ['ait', 'e'], ['ais', 'e'], ['ai', 'e'], ['ei', 'e'], ['ez', 'e'], ['er', 'e'],
  ['om', 'on'], ['am', 'an'], ['em', 'an'], ['en', 'an'], ['ym', 'in'], ['im', 'in'], ['y', 'i'], ['h', ''], ['q', 'k'], ['w', 'v']];
const plain = (text: string) => text.replace(/œ/gi, 'oe').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();

export function tokens(text: string): string[] {
  const words = plain(text.replace(/(^|[^\p{L}\p{N}_])(?:qu|[cdjlmnst])['’`]/giu, '$1 ')).match(/[a-z0-9]+/g) ?? [];
  return words.map(w => w.replace(/^(\d{1,2})(?:e|er|ere|re|eme|iem|ieme|em|nd|nde)$/, '$1e'));
}
function sound(word: string): string {
  let w = plain(word);
  for (const [written, said] of SOUNDS) w = w.split(written).join(said);
  w = w.replace(/c(?=[ei])/g, 's').replace(/c/g, 'k').replace(/z/g, 's').replace(/(.)\1+/g, '$1');
  return w.slice(0, 2) + w.slice(2).replace(/[estdx]+$/, '');
}
function distance(a: string, b: string, limit: number): number {
  if (Math.abs(a.length - b.length) > limit) return limit + 1;
  let before: number[] = [], line = Array.from({length: b.length + 1}, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const now = [i];
    for (let j = 1; j <= b.length; j++) {
      let best = Math.min(line[j] + 1, now[j - 1] + 1, line[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) best = Math.min(best, before[j - 2] + 1);
      now.push(best);
    }
    if (Math.min(...now) > limit) return limit + 1;
    before = line; line = now;
  }
  return line[b.length];
}
function nearest(word: string, known: string[]): string | null {
  if (word.length < 4 || /\d/.test(word)) return null;
  const words = known.filter(k => k.length >= 4), said = sound(word);
  let alike = said.length >= 3 ? words.filter(k => sound(k) === said) : [];
  if (!alike.length && word.length >= 5) alike = words.filter(k => distance(word, k, 1) <= 1);
  if (!alike.length && said.length >= 6) alike = words.filter(k => distance(said, sound(k), 1) <= 1);
  const scored = alike.map(k => ({k, far: distance(word, k, 9)})).sort((a, b) => a.far - b.far);
  return !scored.length || (scored.length > 1 && scored[0].far === scored[1].far) ? null : scored[0].k;
}
const withoutElision = (w: string) => w.length >= 5 && 'dlnsjcmt'.includes(w[0]) ? w.slice(1) : '';

function asTaught(words: string[], taught: Pocket['words']['taught']): string[] {
  for (const s of taught) {
    const n = s.said.length, here = (i: number) => s.said.every((w, k) => words[i + k] === w);
    if (s.whole) { if (words.length === n && here(0)) return [...s.means]; continue; }
    const out: string[] = [];
    for (let i = 0; i < words.length;) if (here(i)) { out.push(...s.means); i += n; } else out.push(words[i++]);
    words = out;
  }
  return words;
}

/** The lesson asked for; `null`: not a « how » question, a figure is needed. */
export function explain(pocket: Pocket, text: string): Answer | null {
  const {learning, about_us, silent, phrases, taught} = pocket.words;
  const words = asTaught(tokens(text), taught), content = [...new Set(words.filter(w => !silent.includes(w)))];
  for (const p of phrases) if (p.words.every(w => words.includes(w)) && content.every(w => p.words.includes(w) || about_us.includes(w))) return p.learn ? pocket.list : null;
  let asked: string[];
  if (content.some(w => learning.includes(w))) {
    asked = words.filter(w => !learning.includes(w) && !about_us.includes(w));
    if (content.every(w => learning.includes(w) || about_us.includes(w))) return pocket.list;
  } else if (words.includes('comment') || (words.length > 0 && nearest(words[0], ['comment']))) asked = words.filter(w => !silent.includes(w) && w !== 'comment');
  else return null;
  const all: Found[] = [...pocket.items, ...pocket.others], known = [...new Set(all.flatMap(g => `${g.actions} ${g.objects}`.split(' ')))];
  const read = new Set(asked.map(w => known.includes(w) ? w : nearest(w, known) ?? nearest(withoutElision(w), known)));
  const fits = (g: Found) => g.actions.split(' ').some(w => read.has(w)) && g.objects.split(' ').some(w => read.has(w));
  const mine = pocket.items.filter(fits);
  if (mine.length === 1) return {...mine[0].answer, proposed: mine[0].then};
  const near = pocket.items.filter(g => `${g.actions} ${g.objects}`.split(' ').some(w => read.has(w)));
  const offered = (mine.length ? mine : (near.length ? near : pocket.items).slice(0, pocket.words.offered)).map(g => g.question);
  return {...(mine.length ? pocket.unknown : pocket.others.find(fits)?.answer ?? pocket.unknown), proposed: offered};
}
