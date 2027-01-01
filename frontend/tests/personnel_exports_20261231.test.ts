import {expect, test} from 'vitest';
import {IncompleteRegister, registerRows} from '../src/offline/personnel_exports';

const items = [{employee_no: 'P-001', last_name: 'KABILA', middle_name: 'MWAMBA', first_name: 'Joseph', category: 'ENSEIGNANT', status: 'ACTIVE', phone: '+243 81',
  qualification: 'D6', has_linked_access: true, assignments: [{is_primary: false, function_label: 'Surveillant', scope_value: 'PRIMAIRE'}, {is_primary: true, function_label: 'Titulaire', scope_value: null}]},
  {employee_no: 'P-002', last_name: 'ILUNGA', category: 'OUVRIER', status: 'ACTIVE', phone: null, assignments: []}];

test('le registre de l’appareil a les colonnes et les mots du serveur', () => {
  expect(registerRows({items, total: 2}, 'pdf')).toEqual([['P-001', 'KABILA MWAMBA Joseph', 'ENSEIGNANT', 'ACTIVE', '+243 81', 'Titulaire', 'École', 'Oui'],
    ['P-002', 'ILUNGA', 'OUVRIER', 'ACTIVE', '', '', 'École', 'Non']]);
  expect(registerRows({items, total: 2}, 'xlsx')[0]).toEqual(['P-001', 'KABILA MWAMBA Joseph', 'ENSEIGNANT', 'ACTIVE', '+243 81', 'D6', 'Titulaire', 'École', 'Oui']);
  expect(() => registerRows({items, total: 250}, 'pdf')).toThrow(IncompleteRegister);
});
