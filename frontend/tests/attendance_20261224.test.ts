// Présences, étape 1 (24/12/2026): days, the copy of yesterday, the calls waiting on the phone.
import {expect, test} from 'vitest';
import {dayWithUnsent, forToday, sheetWithUnsent, shift, shiftMonth, toCallFirst, unsentOf, weekOf, whatHappened, type ClassCall, type DayCalls, type DayClass} from '../src/attendance';
import {offlineWriteKind} from '../src/offline/outbox';
import {cacheableSchoolPath} from '../src/platform/offline_session';

const cls = (id: string, more: Partial<DayClass> = {}): DayClass => ({class_id: id, label: id, section_label: '', titular: null, mine: false, pupils: 3, may_call: true, moments: ['ENTRY'], calls: {}, ...more});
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
  const past = day({day: '2026-12-18'}); expect(forToday(past, '2026-12-18')).toBe(past);
});
test('a call made without network shows at once, then the server’s one wins', () => {
  const u = unsentOf([{status: 'PENDING', path: '/api/v1/pedagogy/attendance/calls', body: JSON.stringify(call)}, {status: 'CONFLICT', path: '/api/v1/pedagogy/attendance/calls', body: '{}'}]);
  const d = dayWithUnsent(day(), u);
  expect(d.classes[0].calls.ENTRY).toMatchObject({absent: 1, late: 1, unsent: true}); expect(d.summary).toMatchObject({wanted: 1, done: 1, absent: 1, late: 1, present: 2});
  expect(dayWithUnsent(day({classes: [cls('A', {calls: {ENTRY: done}})]}), u).classes[0].calls.ENTRY).toBe(done);
});
test('a correction made without network is applied on the call waiting before it', () => {
  const sheet = {...day(), class: {id: 'A', label: 'A', titular: null}, moments: ['ENTRY'], may_call: true, too_late: false, pupils: [], calls: {}} as unknown as ClassCall;
  const s = sheetWithUnsent(sheet, {calls: [call], corrections: [{class_id: 'A', day: '2026-12-21', moment: 'ENTRY', student_id: '1', status: 'LATE', reason: 'Arrivé en retard'}]});
  expect(s.calls.ENTRY!.marks).toEqual({1: 'LATE', 2: 'LATE', 3: 'PRESENT'});
});
test('the missing calls first, his own class before the others', () => {
  expect(toCallFirst([cls('done', {mine: true, calls: {ENTRY: done}}), cls('other'), cls('mine', {mine: true})]).map(c => c.class_id)).toEqual(['mine', 'other', 'done']);
});
test('what happened to a pupil', () => {
  const p = {student_id: '1', name: 'X', absent_days: ['2026-12-21'], late_days: ['2026-12-23'], left_early: []};
  expect(whatHappened(p, true)).toBe('absent · en retard'); expect(whatHappened(p, false)).toMatch(/^absent lun\. 21 · en retard mer\. 23$/);
});
test('the call is kept without network; the settings are not; the screens open from the phone', () => {
  expect(offlineWriteKind('/api/v1/pedagogy/attendance/calls')?.[0]).toBe('ATTENDANCE'); expect(offlineWriteKind('/api/v1/pedagogy/attendance/corrections')?.[0]).toBe('ATTENDANCE');
  expect(offlineWriteKind('/api/v1/pedagogy/attendance/settings')).toBeNull();
  const id = '11111111-2222-3333-4444-555555555555';
  for (const p of ['day', 'settings', 'report', `class/${id}`, `register/${id}`]) expect(cacheableSchoolPath(`/api/v1/pedagogy/attendance/${p}`), p).toBe(true);
});
