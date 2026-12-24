// Présences, étape 1 (24/12/2026): days, the copy of yesterday, the calls waiting on the phone.
import {expect, test} from 'vitest';
import {dayWithUnsent, expected, findPupils, forToday, howComputed, sheetWithUnsent, shift, shiftMonth, toCallFirst, toJustify, unsentOf, weekOf, whatHappened, type ClassCall, type DayCalls, type DayClass} from '../src/attendance';
import {offlineWriteKind} from '../src/offline/outbox';
import {cacheableSchoolPath} from '../src/platform/offline_session';

const cls = (id: string, more: Partial<DayClass> = {}): DayClass => ({class_id: id, label: id, section_label: '', titular: null, mine: false, pupils: 3, may_call: true, may_entrust: false, cover: null, moments: ['ENTRY'], calls: {}, ...more});
const day = (more: Partial<DayCalls> = {}): DayCalls => ({day: '2026-12-21', today: '2026-12-21', closed: null, back_on: null, follows: false, may_configure: false,
  calendar: {'2026-12-21': null, '2026-12-22': 'Congé de Noël', '2027-01-09': 'Congé de Noël', '2027-01-11': null}, classes: [cls('A')], summary: {} as DayCalls['summary'], ...more});
const call = {class_id: 'A', day: '2026-12-21', moment: 'ENTRY' as const, pupils: ['1', '2', '3'], absent: ['1'], late: ['2']};
const done = {absent: 0, late: 0, called: 3, by: 'X', at: ''};

test('days, weeks and months', () => {
  expect(shift('2026-12-31', 1)).toBe('2027-01-01');
  expect(weekOf('2026-12-24')).toEqual({since: '2026-12-21', until: '2026-12-26'});
  expect(weekOf('2026-12-27').since).toBe('2026-12-21');
  expect(shiftMonth('2027-01', -1)).toBe('2026-12');
});
test('yesterday’s copy opened without network: its calls do not pass for today’s, the holidays are known', () => {
  const d = forToday(day({classes: [cls('A', {calls: {ENTRY: done}})]}), '2026-12-22');
  expect(d.classes[0].calls).toEqual({}); expect(d.closed).toBe('Congé de Noël'); expect(d.back_on).toBe('2027-01-11');
  const sheet = {...day(), classes: undefined, excused: {1: {id: 'x', reason: 'Maladie', until: '2026-12-21'}, 2: {id: 'y', reason: 'Deuil', until: '2026-12-23'}}} as unknown as ClassCall;
  delete (sheet as {classes?: unknown}).classes; expect(Object.keys(forToday(sheet, '2026-12-22').excused)).toEqual(['2']);       // an excuse that ended is over
  const past = day({day: '2026-12-18'}); expect(forToday(past, '2026-12-18')).toBe(past);
});
test('a call made without network shows at once, then the server’s one wins', () => {
  const u = unsentOf([{status: 'PENDING', path: '/api/v1/pedagogy/attendance/calls', body: JSON.stringify(call)}, {status: 'CONFLICT', path: '/api/v1/pedagogy/attendance/calls', body: '{}'}]);
  const d = dayWithUnsent(day(), u);
  expect(d.classes[0].calls.ENTRY).toMatchObject({absent: 1, late: 1, unsent: true}); expect(d.summary).toMatchObject({wanted: 1, done: 1, absent: 1, late: 1, present: 2});
  expect(dayWithUnsent(day({classes: [cls('A', {calls: {ENTRY: done}})]}), u).classes[0].calls.ENTRY).toBe(done);
});
test('a correction made without network is applied on the call waiting before it', () => {
  const sheet = {...day(), class: {id: 'A', label: 'A', titular: null}, moments: ['ENTRY'], may_call: true, too_late: false, pupils: [], excused: {}, calls: {}} as unknown as ClassCall;
  const s = sheetWithUnsent(sheet, {calls: [call], excuses: [{class_id: 'A', student_id: '1', starts_on: '2026-12-21', ends_on: '2026-12-22', reason: 'SICK', note: ''}], corrections: [{class_id: 'A', day: '2026-12-21', moment: 'ENTRY', student_id: '1', status: 'LATE', reason: 'Arrivé en retard'}]});
  expect(s.calls.ENTRY!.marks).toEqual({1: 'LATE', 2: 'LATE', 3: 'PRESENT'});
  expect(s.excused['1']).toMatchObject({reason: 'Maladie', unsent: true});
  expect(expected({...sheet, excused: s.excused}, 'ENTRY', '1')).toBe('ABSENT'); expect(expected(sheet, 'ENTRY', '1')).toBe('PRESENT');
  expect(expected({...sheet, calls: {ENTRY: {by: null, at: '', marks: {2: 'ABSENT'}}}}, 'EXIT', '2')).toBe('ABSENT');        // absent this morning
});
test('the missing calls first, his own class before the others', () => {
  expect(toCallFirst([cls('done', {mine: true, calls: {ENTRY: done}}), cls('other'), cls('mine', {mine: true})]).map(c => c.class_id)).toEqual(['mine', 'other', 'done']);
});
test('the calculation is written as teachers do', () => {
  const f = {rolls: 20, called: 800, present: 740, absent: 60, late: 3, presence_rate: 92.5, absence_rate: 7.5, late_rate: 0.4, average: 37, average_enrolled: 40};
  expect(howComputed(f, false)).toBe('800 présences possibles − 60 absences = 740 présences ; 740 ÷ 20 jours = 37');
});
test('what happened to a pupil', () => {
  const p = {student_id: '1', name: 'X', absent_days: ['2026-12-21'], late_days: ['2026-12-23'], left_early: [], justified: {}};
  expect(whatHappened(p, true)).toBe('absent · en retard'); expect(whatHappened(p, false)).toMatch(/^absent lun\. 21 · en retard mer\. 23$/);
});
test('an absence without a reason yet', () => {
  const p = {student_id: '1', name: 'X', absent_days: ['2026-12-21', '2026-12-22'], late_days: [], left_early: [], justified: {'2026-12-21': 'Maladie'}};
  expect(toJustify(p)).toEqual({from: '2026-12-22', to: '2026-12-22'}); expect(toJustify({...p, absent_days: ['2026-12-21']})).toBeNull();
  expect(whatHappened(p, true)).toBe('absent · justifié : Maladie');
});
test('the quick call: numbers of the list, or the first letters of a name', () => {
  const list = ['ILUNGA KABÉYA Alice', 'KABAMBA Jean', 'MUTOMBO Éric'].map((name, i) => ({student_id: String(i + 1), name, gender: null, n: i + 1}));
  const ids = (q: string) => findPupils(list, q).map(p => p.student_id);
  expect(ids('3 1, 3 99')).toEqual(['3', '1']); expect(ids('kab')).toEqual(['1', '2']); expect(ids('eric mut')).toEqual(['3']); expect(ids('  ')).toEqual([]); expect(ids('zz')).toEqual([]);
});
test('the call is kept without network; the settings are not; the screens open from the phone', () => {
  expect(offlineWriteKind('/api/v1/pedagogy/attendance/calls')?.[0]).toBe('ATTENDANCE'); expect(offlineWriteKind('/api/v1/pedagogy/attendance/corrections')?.[0]).toBe('ATTENDANCE'); expect(offlineWriteKind('/api/v1/pedagogy/attendance/excuses')?.[0]).toBe('ATTENDANCE');
  expect(offlineWriteKind('/api/v1/pedagogy/attendance/settings')).toBeNull();
  const id = '11111111-2222-3333-4444-555555555555';
  for (const p of ['day', 'settings', 'report', `class/${id}`, `register/${id}`]) expect(cacheableSchoolPath(`/api/v1/pedagogy/attendance/${p}`), p).toBe(true);
});
