// From the words typed to a question, on the device: the rules of backend/…/questions/domain/understanding.py and follow_up.py, step by step,
// with the words the server sent (ReadingTable). contracts/QUESTION_READING.json holds every sentence of the training book and what the
// server reads in it; frontend/tests/questions_reading.test.ts checks that the device reads the same. A word not explained stops it here too.
import {asTaught, nearest, plain, tokens, withoutElision, type Saying} from './questions_words';

export type SchoolClass = {id: string; label: string; section_code: string; section_label: string; option?: string; option_code?: string};
export type Fee = {id: string; label: string; periods: [number, string][]};
export type SchoolWords = {classes: SchoolClass[]; fees: Fee[]};
export type ReadingTable = {ideas: Record<string, string>; months: Record<string, number>; month_label: Record<string, string>; sections: Record<string, string>; currencies: Record<string, string>; spans: Record<string, string>;
  stopping: string; silent: string; learning: string; about_us: string; ordinals: Record<string, string>; said: [string, string][]; phrases: {words: string[]; topic: string}[]; can: Record<string, string[]>;
  limit_said: Record<string, string>; sums: string; counted: string; of: string; has: string; links: string; shown_as: Record<string, string>;
  ages: [string, number, number, number, number][]; age_words: string; numbers: Record<string, number>; tranches: Record<string, number>; parts: string; crowd: string; one: string};
export type Question = {topic: string; wanted: 'NUMBER' | 'AMOUNT' | 'LIST' | 'RATE' | 'AGE'; classes: SchoolClass[]; place: string; month: number | null; fee: Fee | null; span: string | null; gender: 'F' | 'M' | null; events: string[];
  currency: string | null; name: string; months: boolean; rank: 'CLASS' | 'PUPIL' | null; ages?: [number, number] | null /* youngest, oldest: 99 is « and over » */; tranche?: number | null; staff: string | null; guide: string[]; corrected: [string, string][]};
export type Unclear = {unknown: string[]; reason: 'TOPIC' | 'WORDS' | 'CLASS' | 'FILTER'};
export type Read = Question | Unclear;
export const isQuestion = (r: Read): r is Question => 'topic' in r;

const question = (topic: string, wanted: Question['wanted'], more: Partial<Question> = {}): Question => ({topic, wanted, classes: [], place: '', month: null, fee: null, span: null, gender: null, events: [], currency: null,
  name: '', months: false, rank: null, staff: null, guide: [], corrected: [], ...more});
const unclear = (unknown: string[] = [], reason: Unclear['reason'] = 'TOPIC'): Unclear => ({unknown, reason});
const own = <T,>(o: Record<string, T>, k: string): T | undefined => Object.prototype.hasOwnProperty.call(o, k) ? o[k] : undefined;
const PEOPLE = ['PUPIL', 'GIRL', 'BOY'], STAFF = ['STAFF', 'TEACHER', 'OFFICE', 'WORKER'];

type Reading = {options: string[]; ages: [number, number] | null; tranche: number | null; ideas: Set<string>; month: number | null; sections: Set<string>; currency: string | null; span: string | null; fee: Fee | null; classes: SchoolClass[]; place: string; unknown: string[];
  corrected: [string, string][]; noSuchClass: string; stopped: boolean; months: boolean; onePupil: boolean; moneyFirst: boolean};

export class Reader {
  private ideaOf: Record<string, string> = {};
  private known: string[];
  private silent: Set<string>; private stopping: Set<string>; private learning: Set<string>; private aboutUs: Set<string>;
  private sums: Set<string>; private counted: Set<string>; private of: Set<string>; private has: Set<string>; private links: Set<string>;
  private said: [RegExp, string][];
  private ageWords: Set<string>; private parts: Set<string>; private crowd: Set<string>; private one: Set<string>; private noOption: Set<string>; private allNoOption: string[];
  private agesSaid: [RegExp, number, number, number, number][]; private spelt: RegExp;

  constructor(private t: ReadingTable, private school: SchoolWords, private taught: Saying[] = []) {
    for (const [idea, words] of Object.entries(t.ideas)) for (const w of words.split(' ')) this.ideaOf[w] = idea;
    this.known = [...new Set([...Object.keys(this.ideaOf), ...Object.keys(t.months), ...Object.keys(t.sections), ...Object.keys(t.currencies), ...Object.keys(t.spans)])];
    const set = (s: string) => new Set(s.split(' '));
    this.silent = set(t.silent); this.stopping = set(t.stopping); this.learning = set(t.learning); this.aboutUs = set(t.about_us);
    this.sums = set(t.sums); this.counted = set(t.counted); this.of = set(t.of); this.has = set(t.has); this.links = set(t.links);
    this.ageWords = set(t.age_words); this.parts = set(t.parts); this.crowd = set(t.crowd); this.one = set(t.one);
    this.noOption = new Set([...this.known, ...this.silent, ...this.stopping, ...this.parts, 'comment']); this.allNoOption = [...this.noOption];
    this.agesSaid = t.ages.map(([p, ...more]) => [new RegExp(p), ...more]); this.spelt = new RegExp(`\\b(${Object.keys(t.numbers).join('|')})(?= ans?\\b)`, 'g');
    this.said = t.said.map(([said, read]) => [new RegExp(said, 'g'), read.replace(/\\(\d)/g, '$$$1')]);
  }

  /** « Et en 7e ? »: the question before, with what this one changes. */
  inConversation(text: string, before: string[]): {q: Read; goesOn: boolean} {
    const q = this.understand(text), alone = {q, goesOn: false};
    if (!before.length) return alone;
    const words = this.reworded(asTaught(tokens(text), this.taught));
    if (isQuestion(q) && !this.links.has(words[0] ?? '')) return alone;
    const previous = this.inConversation(before[before.length - 1], before.slice(0, -1)).q;
    if (!isQuestion(previous) || ['GUIDE', 'LEARN', 'BRIEFING'].includes(previous.topic)) return alone;
    const r = this.read(words);
    if ([...r.ideas].some(i => ![...PEOPLE, 'CLASS', 'COUNT', 'WHO'].includes(i)) || r.months || r.stopped || r.noSuchClass) return alone;
    let name = '';
    if (r.unknown.length) {
      if (previous.topic !== 'PUPIL_ACCOUNT' || !r.unknown.every(w => /^[a-z]{3,}$/.test(w))) return alone;
      name = r.unknown.join(' ');
    }
    const gender = this.gender(r), classes = this.inSections(r), place = this.place(r);
    if (place && !classes.length) return {q: unclear([place], 'CLASS'), goesOn: false};
    if (!(name || gender || classes.length || r.month || r.span || r.fee || r.currency || r.ages || r.tranche)) return alone;
    const changed: Question = {...previous, ages: r.ages ?? previous.ages ?? null, tranche: r.tranche ?? (r.fee || r.month ? null : previous.tranche ?? null), corrected: r.corrected, name: name || previous.name, gender: gender ?? previous.gender, fee: r.fee ?? previous.fee, currency: r.currency ?? previous.currency,
      classes: classes.length ? classes : previous.classes, place: place || previous.place, rank: classes.length ? null : previous.rank};
    if (r.month || r.span) { changed.month = r.month; changed.span = r.span; }
    const refused = this.beyond(changed, r);
    return refused.length ? {q: unclear(refused, 'FILTER'), goesOn: false} : {q: changed, goesOn: true};
  }

  understand(text: string): Read {
    const words = asTaught(tokens(text), this.taught), said = this.reworded(words), content = words.filter(w => !this.silent.has(w));
    for (const p of this.t.phrases) if (p.words.every(w => words.includes(w)) && content.every(w => p.words.includes(w) || this.aboutUs.has(w))) return question(p.topic, 'LIST');
    if (content.some(w => this.learning.has(w))) {
      const rest = words.filter(w => !this.learning.has(w) && !this.aboutUs.has(w));
      return content.some(w => !this.learning.has(w) && !this.aboutUs.has(w)) ? question('GUIDE', 'LIST', {guide: rest}) : question('LEARN', 'LIST');
    }
    if ((words.includes('comment') && said.includes('comment')) || (said.length > 0 && nearest(said[0], ['comment'])))
      return question('GUIDE', 'LIST', {guide: words.filter(w => !this.silent.has(w) && w !== 'comment')});
    if (said.join(' ') !== words.join(' ')) {
      const kept = said.filter(w => !this.silent.has(w));
      for (const p of this.t.phrases) if (p.words.every(w => said.includes(w)) && kept.every(w => p.words.includes(w) || this.aboutUs.has(w))) return question(p.topic, 'LIST');
    }
    return this.question(this.read(said));
  }

  private reworded(words: string[]): string[] {
    let said = words.join(' ');
    this.said.forEach(([pattern, read], i) => {
      said = i ? said.replace(pattern, read) : said.replace(pattern, (m: string) => { const at = m.indexOf(' '); return `${m.slice(0, at)} ${this.t.ordinals[m.slice(at + 1)]}`; });
    });
    return said.split(' ').filter(Boolean);
  }

  private gender(r: Reading): 'F' | 'M' | null { const g = r.ideas.has('GIRL'), b = r.ideas.has('BOY'); return g && !b ? 'F' : b && !g ? 'M' : null; }

  private question(r: Reading): Read {
    if (r.noSuchClass) return unclear([r.noSuchClass], 'CLASS');
    if ((r.sections.size || r.options.length) && !this.inSections(r).length) return unclear([this.place(r)], 'CLASS');
    const has = (i: string) => r.ideas.has(i);
    let topic = this.topic(r);
    const named = this.isAName(r, topic);
    if (r.unknown.length && !named) return unclear(r.unknown, 'WORDS');
    if (named) topic = 'PUPIL_ACCOUNT'; else if (topic === 'PUPIL_ACCOUNT') topic = null;
    if (has('PARENT') && !['UNPAID', 'IN_ORDER', 'RECEIVED'].includes(topic ?? '')) return unclear(['parents'], 'WORDS');
    if (!topic) return has('DESK') ? unclear(['caisse'], 'WORDS') : unclear();
    const q = question(topic, this.wanted(r, topic), {classes: this.inSections(r), place: this.place(r), month: r.month, fee: r.fee, span: r.span, currency: r.currency, months: r.months, corrected: r.corrected,
      name: named ? r.unknown.join(' ') : '', gender: this.gender(r), ages: r.ages, tranche: r.tranche});
    const codes = (kinds: [string, string][]) => kinds.filter(([i]) => has(i)).map(([, code]) => code);
    if (topic === 'STAFF') {
      const kinds = codes([['TEACHER', 'ENSEIGNANT'], ['OFFICE', 'ADMINISTRATIF'], ['WORKER', 'OUVRIER']]);
      if (kinds.length > 1) return unclear(['plusieurs catégories d’agents à la fois'], 'FILTER');
      q.staff = kinds[0] ?? null;
    }
    if (has('MOST')) q.rank = has('CLASS') ? 'CLASS' : 'PUPIL';
    if (topic === 'DEPARTURES') q.events = codes([['DROPOUT', 'ABANDON'], ['TRANSFER', 'TRANSFER'], ['DEATH', 'DEATH']]);
    if (topic === 'ABSENCES') q.events = codes([['ABSENT', 'ABSENT'], ['LATE', 'LATE'], ['PRESENT', 'PRESENT']]);
    const refused = this.beyond(q, r);
    return refused.length ? unclear(refused, 'FILTER') : q;
  }

  /** What the topic cannot be limited to: refused aloud, never dropped. */
  private beyond(q: Question, r: Reading): string[] {
    if (q.rank && !(q.topic === 'UNPAID' || (q.topic === 'HEADCOUNT' && q.rank === 'CLASS'))) return ['« le plus »'];
    if (r.ideas.has('COMPARE') && !['RECEIVED', 'SPENT'].includes(q.topic)) return ['la comparaison, que je fais seulement pour l’argent encaissé et dépensé'];
    const limits = [q.classes.length && 'classes', q.month && 'month', q.fee && 'fee', q.currency && 'currency', q.gender && 'gender', q.ages && 'ages', q.tranche && 'tranche', q.span].filter((x): x is string => !!x), can = new Set(this.t.can[q.topic]);
    if (q.topic === 'HEADCOUNT' && (q.ages || q.wanted === 'AGE') && (q.month || q.span === 'LAST_MONTH' || q.rank)) return ['l’âge à une autre date qu’aujourd’hui'];
    if (q.month && q.tranche) return ['un mois et une tranche à la fois'];
    if (q.months && q.topic !== 'PUPIL_ACCOUNT') return ['le nombre de mois, que je compte seulement pour un élève nommé'];
    if (['UNPAID', 'IN_ORDER'].includes(q.topic) && (r.ideas.has('IN_ORDER') || r.ideas.has('OWE'))) can.add('TODAY');
    return limits.filter(k => !can.has(k)).map(k => this.t.limit_said[k]);
  }

  // ------------------------------------------------------------------------------------------------------ reading the words
  private read(all: string[]): Reading {
    const r: Reading = {options: [], ages: null, tranche: null, ideas: new Set(), month: null, sections: new Set(), currency: null, span: null, fee: null, classes: [], place: '', unknown: [], corrected: [], noSuchClass: '', stopped: false, months: false,
      onePupil: all.includes('eleve') || all.includes('enfant'), moneyFirst: false};
    const first = all.find(w => this.sums.has(w) || PEOPLE.includes(own(this.ideaOf, w) ?? ''));
    r.moneyFirst = first !== undefined && this.sums.has(first);
    const words = this.optionsOut(this.agesOut(this.trancheOut(this.feesOut(all, r), r), r), r), last: Record<string, string> = {mois: 'LAST_MONTH', semaine: 'LAST_WEEK'};
    let aMonth = false;
    for (let i = 0; i < words.length;) {
      const w = words[i], next = words[i + 1] ?? '', previous = words[i - 1] ?? '';
      if (/^\d+e$/.test(w)) { i = this.aClass(words, i, r); continue; }
      if (own(last, w) && ['dernier', 'derniere', 'passe', 'passee'].includes(next)) {
        if (!(words.includes('compare') || words.includes('comparer')) || r.span === null) if (!this.once(r, 'span', last[w])) r.unknown.push(w);
        i += 2; continue;
      }
      if (['le', 'la', 'les'].includes(w) && next === 'plus') { r.ideas.add('MOST'); i += 2; continue; }
      if (w === 'section' && words.includes('plus')) r.unknown.push(w);
      if (w === 'par' && (next === 'classe' || next === 'classes')) { i += 2; continue; }
      if (w === 'par' && ['option', 'options', 'filiere', 'filieres'].includes(next)) { r.ideas.add('OPTION'); i += 2; continue; }
      if (w === 'depuis' && (next === 'rentree' || (next === 'la' && words[i + 2] === 'rentree'))) { i += 1; continue; }
      if ((this.counted.has(w) && !this.of.has(previous)) || (this.silent.has(w) && !this.known.includes(w))) { i += 1; continue; }
      if ((w === 'recu' || w === 'recus') && this.of.has(previous)) { r.unknown.push('reçu'); r.stopped = true; i += 1; continue; }
      if (w === 'mois') {
        const before = words.slice(0, i).reverse().find(x => x !== 'de' && x !== 'd') ?? '', named = words.slice(i + 1).find(x => !['de', 'd', 'du'].includes(x)) ?? '';
        if (['combien', 'quel', 'quels', 'nombre', 'les', 'des'].includes(before) && !(['les', 'des'].includes(before) && own(this.t.months, named))) r.months = true; else aMonth = true;
      } else if (this.stopping.has(w) || (this.known.includes(w) && !this.take(w, r))) { r.unknown.push(w); r.stopped = true; }
      else if (!this.known.includes(w) && !this.silent.has(w)) {
        const bare = withoutElision(w), meant = nearest(w, this.known) ?? (bare ? (own(this.ideaOf, bare) ? bare : nearest(bare, this.known)) : null);
        if (meant && this.take(meant, r)) r.corrected.push([w, meant]); else r.unknown.push(w);
      }
      i += 1;
    }
    this.settle(r);
    if (aMonth && r.month === null && r.span === null) r.span = 'MONTH';
    return r;
  }

  /** Words whose sense depends on the others: « effectif du personnel », « articles finis », « frais d’inscription ». */
  private settle(r: Reading): void {
    const has = (i: string) => r.ideas.has(i), swap = (out: string, ...into: string[]) => { r.ideas.delete(out); into.forEach(i => r.ideas.add(i)); };
    if (has('OPTION') && r.options.length) r.ideas.delete('OPTION');
    if (r.ages && !STAFF.some(has)) r.ideas.add('PUPIL');
    const staff = STAFF.some(has);
    if (has('SIZE')) swap('SIZE', 'COUNT', ...(staff ? [] : ['PUPIL']));
    if (has('FINISHED')) {
      if (has('STOCK')) swap('FINISHED', 'LOW'); else if (has('PAY') || r.month !== null) swap('FINISHED', 'PAY'); else { r.unknown.push('fini'); r.stopped = true; }
    }
    if (has('STOCK') && has('ABSENT')) swap('ABSENT', 'LOW');
    const money = ['PAY', 'OWE', 'RECEIVED', 'IN_ORDER', 'LATE'].some(has);
    if (r.fee && !money && r.currency === null && tokens(r.fee.label).filter(t => !this.silent.has(t)).every(t => own(this.ideaOf, t) === 'ENROLLED')) { r.fee = null; r.ideas.add('ENROLLED'); }
    if (has('ENROLLED') && !money && !staff) r.ideas.add('PUPIL');
  }

  private take(w: string, r: Reading): boolean {
    const t = this.t, idea = own(this.ideaOf, w), section = own(t.sections, w), month = own(t.months, w), currency = own(t.currencies, w), span = own(t.spans, w);
    if (idea) r.ideas.add(idea); else if (section) r.sections.add(section);
    else if (month) return this.once(r, 'month', month); else if (currency) return this.once(r, 'currency', currency); else if (span) return this.once(r, 'span', span);
    else return false;
    return true;
  }
  /** « septembre et octobre »: the second month is not understood, rather than taking the place of the first. */
  private once<K extends 'month' | 'currency' | 'span'>(r: Reading, what: K, value: Reading[K]): boolean {
    if (r[what] !== null && r[what] !== value) return false;
    r[what] = value; return true;
  }

  private feesOut(words: string[], r: Reading): string[] {
    const fees = this.school.fees.map(f => ({f, all: tokens(f.label)})).sort((a, b) => b.all.filter(t => !this.silent.has(t)).length - a.all.filter(t => !this.silent.has(t)).length);
    for (const {f, all} of fees) {
      const name = all.filter(t => !this.silent.has(t));
      if (!name.length || name.every(t => { const i = own(this.ideaOf, t); return i !== undefined && i !== 'ENROLLED'; })) continue;
      const spots = name.map(t => words.findIndex(w => w === t || (!this.noOption.has(w) && nearest(w, [t]) !== null)));
      if (!spots.includes(-1) && new Set(spots).size === spots.length) { r.fee = f; return words.filter((_, i) => !spots.includes(i)); }
    }
    return [...words];
  }

  /** « la première tranche », « tranche 2 ». */
  private trancheOut(words: string[], r: Reading): string[] {
    for (let i = 0; i < words.length; i++) if (this.parts.has(words[i])) for (const j of [i - 1, i + 1]) {
      const n = own(this.t.tranches, words[j] ?? '');
      if (n) { r.tranche = n; return words.filter((_, k) => k !== i && k !== j); }
    }
    return words;
  }

  /** domain/who.py: numbers are ages only beside « ans », or in a question about the age. */
  private agesOut(words: string[], r: Reading): string[] {
    const text = words.join(' ').replace(this.spelt, w => String(this.t.numbers[w])), about = words.some(w => this.ageWords.has(w));
    for (const [pattern, young, more, old, less] of this.agesSaid) {
      const m = pattern.exec(text);
      if (!m || !(about || /\bans?\b/.test(m[0]))) continue;
      const first = young ? Number(m[young]) + more : 0, last = old ? Number(m[old]) + less : 99;
      if (first > last || (m[0].includes(' ou ') && young && old && last !== first + 1)) return words;
      r.ages = [first, last];
      return `${text.slice(0, m.index)} ${text.slice(m.index + m[0].length)}`.split(' ').filter(w => w && !this.ageWords.has(w));
    }
    return words;
  }

  /** domain/options.py: the options say which classes, and never for one person (a pupil may be called « Général »). */
  private optionsOut(words: string[], r: Reading): string[] {
    if (!words.some(w => w === 'en' || /^\d+e$/.test(w) || (this.crowd.has(own(this.ideaOf, w) ?? '') && !this.one.has(w)))) return words;
    const names = new Map<string, string[]>();
    for (const c of this.school.classes) if (c.option) names.set(c.option, [...new Set([...(names.get(c.option) ?? []), ...tokens(c.option), ...tokens(c.option_code ?? '')])]);
    let found = [...names.keys()];
    const spots = new Set<number>();
    words.forEach((w, i) => {
      if (this.noOption.has(w) || /\d/.test(w)) return;
      const bears = (o: string) => { const n = names.get(o)!; return n.includes(w) || (w.length >= 3 && n.some(x => x.startsWith(w))) || (nearest(w, this.allNoOption) === null && nearest(w, n) !== null); };
      const narrower = found.filter(bears);
      if (narrower.length) { found = narrower; spots.add(i); }
    });
    if (!spots.size) return words;
    r.options = found.sort((a, b) => a < b ? -1 : a > b ? 1 : 0);
    return words.filter((_, i) => !spots.has(i));
  }

  /** « 7e » = every 7e; « 7e A » = that one. */
  private aClass(words: string[], i: number, r: Reading): number {
    let found = this.school.classes.filter(c => tokens(c.label).includes(words[i])), j = i + 1;
    const said = [words[i]];
    while (found.length && j < words.length) {
      const w = words[j], section = own(this.t.sections, w);
      if (w === 'a' && j + 1 < words.length && this.has.has(words[j + 1])) break;            // « la 7e a combien d’élèves »: the verb
      const narrower = found.filter(c => tokens(c.label).slice(1).includes(w) || (!!section && c.section_code.toUpperCase() === section));
      if (!narrower.length) break;
      found = narrower; said.push(w); j++;
    }
    if (!found.length) { r.noSuchClass = words[i]; return j; }
    r.classes = [...r.classes, ...found.filter(c => !r.classes.some(x => x.id === c.id))];
    const name = said.map(w => own(this.t.sections, w) ? w : w === '1e' ? '1re' : w.length <= 3 && !/^\d/.test(w) ? w.toUpperCase() : w).join(' ');
    r.place = r.place ? `${r.place} et ${name}` : name;
    return j;
  }

  // --------------------------------------------------------------------------------------------------------- what it is about
  private topic(r: Reading): string | null {
    const has = (i: string) => r.ideas.has(i), no = has('NOT'), asked = [...r.ideas].filter(i => i !== 'COUNT' && i !== 'WHO'), people = PEOPLE.some(has), only = (...of: string[]) => asked.every(i => of.includes(i));
    if (has('BRIEF')) return only('BRIEF') ? 'BRIEFING' : null;
    if (has('STOCK') || has('LOW')) return has('STOCK') && has('LOW') && only('STOCK', 'LOW') ? 'STOCK' : null;
    if (STAFF.some(has)) return only(...STAFF) && has('COUNT') ? 'STAFF' : null;
    const noMoney = r.fee === null && r.currency === null, money = has('PAY') || has('OWE') || !noMoney || r.tranche !== null;
    if (has('OPTION')) return only('OPTION', 'PUPIL', 'CLASS') ? 'OPTIONS' : null;
    if (has('AGE')) return only('AGE', 'CLASS', 'ENROLLED', ...PEOPLE) && !no && !money ? 'HEADCOUNT' : null;
    if (has('RECOVERY') || (has('RATE') && (money || has('IN_ORDER') || has('RECEIVED')) && !has('ABSENT') && !has('PRESENT'))) return !has('GIRL') && !has('BOY') && !r.ages ? 'RECOVERY' : null;
    if (has('RATE') && only('RATE', 'CLASS', 'PUPIL') && !r.ages && !r.classes.length && !r.sections.size) return r.month || r.span ? 'RECOVERY' : null;
    if (has('DESK') && !has('RECEIVED') && !has('SPENT')) return null;
    if (has('ABSENT') || has('PRESENT') || (has('LATE') && !money && r.month === null)) return no ? null : 'ABSENCES';
    if (has('SPENT')) return no ? null : 'SPENT';
    if (has('LATE')) return no ? null : 'UNPAID';
    if (has('OWE')) return !no ? 'UNPAID' : has('PAY') ? null : 'IN_ORDER';
    if (has('RECEIVED')) return no || (people && !has('PAY') && !r.moneyFirst) ? null : 'RECEIVED';
    if (has('PAY') || has('IN_ORDER')) return no ? 'UNPAID' : 'IN_ORDER';
    if (no) return null;
    if (has('ACCOUNT')) return 'PUPIL_ACCOUNT';
    if (has('DROPOUT') || has('TRANSFER') || has('DEATH')) return 'DEPARTURES';
    if (people && has('ENROLLED') && (r.month !== null || (r.span !== null && r.span !== 'YEAR'))) return noMoney ? 'ENROLLED' : null;
    if (people) return noMoney ? 'HEADCOUNT' : null;
    return has('CLASS') ? 'CLASSES' : null;
  }

  private isAName(r: Reading, topic: string | null): boolean {
    const group = ['GIRL', 'BOY', 'CLASS', 'PARENT'].some(i => r.ideas.has(i)) || (r.ideas.has('PUPIL') && !r.onePupil);
    return r.unknown.length > 0 && r.unknown.length <= 4 && !r.stopped && !group && !r.classes.length && !r.sections.size && ['UNPAID', 'IN_ORDER', 'PUPIL_ACCOUNT'].includes(topic ?? '') && r.unknown.every(w => /^[a-zç]{3,}$/.test(w));
  }

  private wanted(r: Reading, topic: string): Question['wanted'] {
    const has = (i: string) => r.ideas.has(i);
    if (topic === 'PUPIL_ACCOUNT') return has('OWE') && !r.months ? 'AMOUNT' : 'LIST';
    if (topic === 'RECEIVED' || topic === 'SPENT') return 'AMOUNT';
    if (has('AGE') && topic === 'HEADCOUNT') return 'AGE';
    if (topic === 'RECOVERY' || has('RATE')) return 'RATE';
    if (topic === 'ENROLLED') return 'NUMBER';
    if (topic === 'UNPAID' && has('COUNT') && (r.moneyFirst || (has('OWE') && !PEOPLE.some(has)))) return 'AMOUNT';
    return has('COUNT') ? 'NUMBER' : 'LIST';
  }

  private inSections(r: Reading): SchoolClass[] {
    return r.sections.size || r.options.length ? (r.classes.length ? r.classes : this.school.classes).filter(c => (!r.sections.size || r.sections.has(c.section_code.toUpperCase())) && (!r.options.length || r.options.includes(c.option ?? ''))) : r.classes;
  }
  /** « Mécanique » for « Mécanique générale » and « Mécanique automobile ». */
  private together(options: string[]): string {
    if (options.length < 2) return options.join('');
    return options[0].split(/\s+/).filter(w => options.every(o => plain(o).split(/\s+/).includes(plain(w)))).join(' ') || options.join(' et ');
  }
  private place(r: Reading): string { return [r.place, Object.entries(this.t.sections).filter(([, code]) => r.sections.has(code)).map(([label]) => label).join(' et '), this.together(r.options)].filter(Boolean).join(' '); }
}
