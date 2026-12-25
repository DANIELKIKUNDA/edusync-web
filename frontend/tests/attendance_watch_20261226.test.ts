// « Élèves à suivre » (25/12/2026): a contact noted without network moves the pupil at once; the list opens without network.
import {expect, test} from 'vitest';
import {CONTACTS_PATH, watchWithUnsent, type WatchedPupil} from '../src/attendance';
import {offlineWriteKind} from '../src/offline/outbox';
import {cacheableSchoolPath} from '../src/platform/offline_session';

const pupil = (id: string): WatchedPupil => ({student_id: id, name: id, class_id: 'c', class_label: '1re', signs: [], to_contact: true, contact: null, may_contact: true, justify: null, family: null, message: null});

test('a contact waiting on the phone moves only his pupil', () => {
  const list = watchWithUnsent({today: '2026-12-21', items: [pupil('A'), pupil('B')]}, [{class_id: 'c', student_id: 'A', how: 'UNREACHABLE', note: ''}, {class_id: 'c', student_id: 'A', how: 'CALL', note: 'vu'}]);
  expect(list.items.map(p => p.to_contact)).toEqual([false, true]);
  expect(list.items[0].contact).toMatchObject({how: 'Appelée', note: 'vu', unsent: true, on: '2026-12-21'});
});
test('the list is kept on the device, the contact waits for the network, the PDF does not', () => {
  expect(cacheableSchoolPath('/api/v1/pedagogy/attendance/watch')).toBe(true);
  expect(cacheableSchoolPath('/api/v1/pedagogy/attendance/register/00000000-0000-0000-0000-000000000000/pdf')).toBe(false);
  expect(offlineWriteKind(CONTACTS_PATH)).toBeTruthy();
});
