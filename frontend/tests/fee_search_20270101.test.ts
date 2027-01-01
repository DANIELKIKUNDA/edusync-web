import {expect, test} from 'vitest';
import {searchOnDevice} from '../src/offline/fee_search';

const rows = [{matricule: 'EL-001', student_name: 'KASONGO MBUYI Daniel', remaining: '15000.00'}, {matricule: 'EL-002', student_name: 'ILUNGA Éric', remaining: '0.00'}];

test('la recherche de l’appareil suit celle du serveur : matricule ou nom, majuscules ignorées, montants intacts', () => {
  expect(searchOnDevice({items: rows, total: 2}, 'kasongo')).toEqual({items: [rows[0]], total: 1});
  expect(searchOnDevice({items: rows, total: 2}, 'el-002')?.items[0].remaining).toBe('0.00');
  expect(searchOnDevice({items: rows, total: 2}, 'éric')?.total).toBe(1);
});

test('une liste gardée incomplète ne donne jamais une fausse réponse', () => {
  expect(searchOnDevice({items: rows, total: 350}, 'kasongo')).toBeNull();
});
