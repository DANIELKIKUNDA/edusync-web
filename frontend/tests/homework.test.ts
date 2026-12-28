// Devoirs: the days proposed, and what waits on this phone shown at once.
import {expect, it} from 'vitest';
import {dayWord, nextDays, withUnsent} from '../src/pedagogy_homework';
import {offlineWriteKind} from '../src/offline/outbox';

const ID = '11111111-1111-4111-8111-111111111111';

it('proposes the next days, never a Sunday', () => {
  expect(nextDays('2026-10-16')).toEqual(['2026-10-17', '2026-10-19', '2026-10-20']);        // a Friday
  expect(dayWord('2026-10-17', '2026-10-16')).toBe('demain');
});

it('a homework written or withdrawn without network shows at once', () => {
  const given = [{id: ID, class_id: 'c', course_code: 'k', course_label: 'Maths', body: 'a', given_on: '2026-10-15', due_on: '2026-10-17'}];
  const body = JSON.stringify({class_id: 'c', course_code: 'f', body: 'Lire', due_on: '2026-10-19'});
  const rows = [{status: 'PENDING', path: '/api/v1/pedagogy/homework', body}, {status: 'PENDING', path: `/api/v1/pedagogy/homework/${ID}/withdraw`, body: '{}'}, {status: 'CONFLICT', path: '/api/v1/pedagogy/homework', body}];
  const out = withUnsent(given, rows, () => 'Français', '2026-10-16');
  expect(out.map(x => [x.course_label, x.unsent])).toEqual([['Français', true]]);
});

it('both gestures may wait on the phone', () => {
  expect(offlineWriteKind('/api/v1/pedagogy/homework')?.[1]).toBe('Devoir donné');
  expect(offlineWriteKind(`/api/v1/pedagogy/homework/${ID}/withdraw`)?.[1]).toBe('Devoir retiré');
});
