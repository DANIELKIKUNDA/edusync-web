// Reading a question as it is typed, the very way of backend/…/questions/domain/words.py: accents, apostrophes, « 7ème », usual spelling mistakes.
export type Saying = {said: string[]; means: string[]; whole: boolean};
const SOUNDS = [['eaux', 'o'], ['eau', 'o'], ['aux', 'o'], ['au', 'o'], ['ph', 'f'], ['qu', 'k'], ['ck', 'k'], ['ch', '9'], ['gn', '8'], ['aient', 'e'], ['ait', 'e'], ['ais', 'e'], ['ai', 'e'], ['ei', 'e'], ['ez', 'e'], ['er', 'e'],
  ['om', 'on'], ['am', 'an'], ['em', 'an'], ['en', 'an'], ['ym', 'in'], ['im', 'in'], ['y', 'i'], ['h', ''], ['q', 'k'], ['w', 'v']];
export const plain = (text: string) => text.replace(/œ/gi, 'oe').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();

export function tokens(text: string): string[] {
  const words = plain(text.replace(/(^|[^\p{L}\p{N}_])(?:qu|[cdjlmnst])['’`]/giu, '$1 ')).match(/[a-z0-9]+/g) ?? [];
  return words.map(w => w.replace(/^(\d{1,2})(?:e|er|ere|re|eme|iem|ieme|em|nd|nde)$/, '$1e'));
}
export function sound(word: string): string {
  let w = plain(word);
  for (const [written, said] of SOUNDS) w = w.split(written).join(said);
  w = w.replace(/c(?=[ei])/g, 's').replace(/c/g, 'k').replace(/z/g, 's').replace(/(.)\1+/g, '$1');
  return w.slice(0, 2) + w.slice(2).replace(/[estdx]+$/, '');
}
export function distance(a: string, b: string, limit: number): number {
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
export function nearest(word: string, known: string[]): string | null {
  if (word.length < 4 || /\d/.test(word)) return null;
  const words = known.filter(k => k.length >= 4), said = sound(word);
  let alike = said.length >= 3 ? words.filter(k => sound(k) === said) : [];
  if (!alike.length && word.length >= 5) alike = words.filter(k => distance(word, k, 1) <= 1);
  if (!alike.length && said.length >= 6) alike = words.filter(k => distance(said, sound(k), 1) <= 1);
  const scored = alike.map(k => ({k, far: distance(word, k, 9)})).sort((a, b) => a.far - b.far);
  return !scored.length || (scored.length > 1 && scored[0].far === scored[1].far) ? null : scored[0].k;
}
export const withoutElision = (w: string) => w.length >= 5 && 'dlnsjcmt'.includes(w[0]) ? w.slice(1) : '';

export function asTaught(words: string[], taught: Saying[]): string[] {
  for (const s of taught) {
    const n = s.said.length, here = (i: number) => s.said.every((w, k) => words[i + k] === w);
    if (s.whole) { if (words.length === n && here(0)) return [...s.means]; continue; }
    const out: string[] = [];
    for (let i = 0; i < words.length;) if (here(i)) { out.push(...s.means); i += n; } else out.push(words[i++]);
    words = out;
  }
  return words;
}
