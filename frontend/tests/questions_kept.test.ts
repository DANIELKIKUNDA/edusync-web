// The device answers as the server does from the same figures: contracts/QUESTION_ANSWERS.json is written and checked by
// backend/tests/test_questions_kept.py. Then what only a device can say: how old a figure is, and when Internet is needed.
import {readFileSync} from 'node:fs';
import {describe, expect, it} from 'vitest';
import {DeviceSchoolReads} from '../src/offline/school_reads';
import type {Answer} from '../src/questions';
import {answerKept, examplesKept, keptSince} from '../src/questions_kept';
import type {Pocket} from '../src/questions_pocket';

const file = (name: string) => JSON.parse(readFileSync(new URL(`../../contracts/${name}.json`, import.meta.url), 'utf8'));
type Case = {question: string; before: string[]; goes_on: boolean; answer: Answer};
const {pocket: own, copies, pupils, cases} = file('QUESTION_ANSWERS') as {pocket: Partial<Pocket>; copies: Record<string, unknown>; pupils: Record<string, string>[]; cases: Case[]};
const pocket = {...own, reading: file('QUESTION_POCKET').shared.reading} as Pocket;
const NOW = new Date(2026, 11, 30, 16, 0), KEPT = new Date(2026, 11, 30, 14, 5).getTime();

/** The application without network: the copies, and nothing else. */
const device = (kept: Record<string, unknown> = copies, at = KEPT) => (year: string) => new DeviceSchoolReads('t', year, (async (path: string) => {
  const url = new URL(path, 'http://x'), word = url.searchParams.get('q');
  const body = url.pathname.endsWith('/schooling/students') ? {items: pupils.filter(p => Object.values(p).join(' ').toLowerCase().includes(word!))} : kept[path];
  if (!body) throw new Error('Connexion impossible.');
  return new Response(JSON.stringify(body), {headers: {'X-EduSync-Cached-At': String(at)}});
}) as unknown as typeof fetch);
const ask = (text: string, before: string[] = [], reads = device(), now = NOW, p = pocket) => answerKept(p, reads, text, before, now);

it('the same figures give the same answer, word for word, as on the server', async () => {
  const wrong: unknown[] = [], serverOnly = /^Vouliez-vous demander ceci/;          // the server looks for near questions; the device says it does not
  for (const c of cases) {
    const got = await ask(c.question, c.before);
    if (!got) { wrong.push({question: c.question, got}); continue; }
    const mine = {sentence: got.sentence, figures: got.figures, rows: got.rows, total_rows: got.total_rows, notes: got.notes.filter(n => !/^Sans Internet|^Avec Internet/.test(n)), screen: got.screen, understood: got.understood};
    const {sentence, figures, rows, total_rows, notes, screen, understood} = c.answer, theirs = {sentence, figures, rows, total_rows, notes: notes.filter(n => !serverOnly.test(n)), screen, understood};
    if (JSON.stringify(mine) !== JSON.stringify(theirs) || (understood && got.goes_on !== c.goes_on)) wrong.push({question: c.question, theirs, mine});
  }
  expect(wrong.slice(0, 4)).toEqual([]); expect(wrong.length).toBe(0); expect(cases.length).toBeGreaterThan(70);
});

describe('what only the device says', () => {
  it('every figure comes with its hour, or its day when it is older', async () => {
    expect((await ask('Combien d’élèves avons-nous ?'))!.notes[0]).toContain('chiffres de 14 h 05');
    expect((await ask('combien de classes', [], device(), NOW, {...pocket, at: KEPT}))!.notes[0]).toContain('chiffres de 14 h 05');     // these come with the lessons
    expect(keptSince(KEPT, new Date(2026, 11, 31, 8))).toContain('chiffres du 30/12/2026 à 14 h 05');
  });
  it('the next day: the list of yesterday, with its date; the month up to yesterday; nothing for a today that is not kept', async () => {
    const next = new Date(2026, 11, 31, 8);
    expect((await ask('qui n’a pas payé septembre', [], device(), next))!.notes[0]).toContain('30/12/2026');
    const month = (await ask('combien est entré ce mois', [], device(), next))!;
    expect(month.notes.join(' ')).toContain('Compté jusqu’au 30/12/2026');
    expect(await ask('combien est entré aujourd’hui', [], device(), next)).toBeNull(); expect(await ask('qui est absent aujourd’hui', [], device(), next)).toBeNull();
  });
  it('what is not kept needs Internet: never a figure guessed, never a zero', async () => {
    for (const q of ['combien d’élèves inscrits en septembre', 'combien d’élèves avions-nous en octobre', 'qui est absent la semaine passée']) expect(await ask(q)).toBeNull();
    for (const q of ['Combien d’élèves avons-nous ?', 'qui n’a pas payé', 'combien est entré ce mois', 'Fais le point', 'combien doit Kabongo Amani']) expect(await ask(q, [], device({}))).toBeNull();
    const francs = Object.fromEntries(Object.entries(copies).filter(([k]) => !k.includes('currency=USD')));
    expect(await ask('qui n’a pas payé septembre', [], device(francs))).toBeNull();               // the dollars are not known: no half figure
  });
  it('« Fais le point » says which line is missing', async () => {
    const {['/api/v1/stewardship/stock/low-alerts?limit=30&offset=0']: _stock, ...rest} = copies; void _stock;
    const a = (await ask('Fais le point', [], device(rest)))!;
    expect(a.rows.find(r => r.title === 'Stocks')!.detail).toBe('Il faut Internet pour ce chiffre.'); expect(a.rows.find(r => r.title === 'Argent encaissé')!.detail).toContain('L’école a encaissé');
  });
  it('a right that is not held gives no figure, even when a copy is there', async () => {
    const p = {...pocket, figures: {...pocket.figures, may: pocket.figures.may.filter(t => t !== 'RECEIVED')}};
    const a = (await ask('combien est entré ce mois', [], device(), NOW, p))!;
    expect(a.understood).toBe(false); expect(a.sentence).toContain('ne donne pas accès'); expect(a.rows).toEqual([]);
  });
  it('a class followed through another right only gives no figure', async () => {
    const scope = {...pocket.figures.scope, HEADCOUNT: {whole: false, classes: ['p1']}}, p = {...pocket, figures: {...pocket.figures, scope}};
    expect((await ask('combien d’élèves en 7e A', [], device(), NOW, p))!.understood).toBe(false);
  });
  it('only what can be answered without network is proposed', async () => {
    const a = (await ask('Combien d’élèves avons-nous ?'))!;
    expect(a.proposed).toContain('Et les filles ?'); expect(a.proposed.join()).not.toContain('inscrits'); expect(examplesKept(pocket).length).toBeGreaterThan(3);
  });
});
