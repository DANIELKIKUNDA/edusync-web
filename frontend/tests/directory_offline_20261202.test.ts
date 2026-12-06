import {filterFamilies, filterReceiptQueue, filterSchoolRegister, filterStaffDirectory} from '../src/offline/directory';
// Owner mission 2026-12-02: the pupil directory is searched on the device when the server cannot answer.
import {describe, expect, it} from 'vitest';
import {filterDirectory, keptDirectory, directoryPageUrl} from '../src/offline/directory';

const pupils = [
  {id: '1', matricule: 'IMP-1', last_name: 'ILUNGA', middle_name: 'KABUDJI', first_name: 'Élève', class_id: 'c1', section_id: 's1', status: 'ACTIVE', gender: 'M', family_phone: '+243 812 345 678'},
  {id: '2', matricule: 'IMP-2', last_name: 'KALALA', middle_name: 'TSHIMBE', first_name: 'Grâce', class_id: 'c2', section_id: 's1', status: 'ACTIVE', gender: 'F', guardians: [{full_name: 'Maman Sheka', phone: '0990000001'}]},
  {id: '3', matricule: 'IMP-3', last_name: 'KASONGO', middle_name: 'ILUNGA', first_name: '', class_id: 'c3', section_id: 's2', status: 'ABANDON', gender: 'M'},
];
const f = (q: string) => filterDirectory(pupils, new URLSearchParams(q)).items.map(p => p.id);

describe('recherche dans l’annuaire sans réseau', () => {
  it('par nom, sans tenir compte des accents ni des majuscules', () => {
    expect(f('q=ilunga')).toEqual(['1', '3']);
    expect(f('q=grace kalala')).toEqual(['2']);
  });
  it('par matricule, par responsable, par téléphone', () => {
    expect(f('q=IMP-2')).toEqual(['2']);
    expect(f('q=sheka')).toEqual(['2']);
    expect(f('q=0812345678')).toEqual(['1']);
  });
  it('mêmes filtres que le serveur : classe, section, statut, sexe', () => {
    expect(f('section_id=s1')).toEqual(['1', '2']);
    expect(f('q=ilunga&status=ACTIVE')).toEqual(['1']);
    expect(f('gender=F')).toEqual(['2']);
  });
  it('pages comme le serveur', () => {
    expect(filterDirectory(pupils, new URLSearchParams('limit=2&offset=0'))).toMatchObject({has_more: true, limit: 2});
  });
});

describe('annuaire gardé page par page', () => {
  it('rassemble les pages jusqu’à la dernière', async () => {
    const pages: Record<string, string> = {
      [directoryPageUrl(0)]: JSON.stringify({items: [{id: 'a'}], has_more: true}),
      [directoryPageUrl(200)]: JSON.stringify({items: [{id: 'b'}], has_more: false}),
    };
    expect((await keptDirectory(async u => pages[u] ?? null))?.map(p => p.id)).toEqual(['a', 'b']);
    expect(await keptDirectory(async () => null)).toBeNull();
  });
});


it('filtre le personnel hors connexion seulement lorsque la copie est complète', () => {
  const items = [
    {employee_no: 'A01', last_name: 'Exemple', first_name: 'Émilie', category: 'ENSEIGNANT', status: 'ACTIVE'},
    {employee_no: 'B01', last_name: 'Exemple', first_name: 'Émilie', category: 'ADMINISTRATIF', status: 'ACTIVE'},
  ];
  const query = new URLSearchParams({q: 'emilie', category: 'ENSEIGNANT', status: 'ACTIVE', limit: '1', offset: '0'});
  expect(filterStaffDirectory({items, total: 2}, query)).toMatchObject({items: [items[0]], total: 1});
  expect(filterStaffDirectory({items, total: 3}, query)).toBeNull();
});


it('recherche un responsable dans une page suivante sans masquer une copie interrompue', () => {
  const first = {items: [{display_name: 'Foyer A'}], offset: 0, has_more: true};
  const last = {items: [{display_name: 'Foyer B', guardians: [{full_name: 'Émilie Exemple'}]}], offset: 50, has_more: false};
  const query = new URLSearchParams({q: 'emilie', limit: '50'});
  expect(filterFamilies([first], query)).toBeNull();
  expect(filterFamilies([first,last], query)).toMatchObject({items: last.items, has_more: false});
});


it('filtre les mouvements et les depots sur les lignes deja autorisees', () => {
  const first = {student_name: 'Eleve Alpha', matricule: 'M-1', event_type: 'TRANSFER', class_id: '6a', reason: 'Demande'};
  const second = {student_name: 'Eleve Beta', matricule: 'M-2', event_type: 'ABANDON', class_id: '6b'};
  const params = new URLSearchParams({q: 'demande', event_type: 'TRANSFER', class_id: '6a'});
  expect(filterSchoolRegister([first, second], 2, params, true)).toMatchObject({items: [first], total: 1});
  expect(filterSchoolRegister([first], 2, params, true)).toBeNull();
  const pageTwo = new URLSearchParams({limit: '1', offset: '1'});
  expect(filterSchoolRegister([first, second], 2, pageTwo, true))
    .toEqual({items:[second], total:2, limit:1, offset:1});
  const deposit = {student_name: 'Eleve Alpha', contribution_label: 'Banc', contribution_type_id: 'banc'};
  expect(filterSchoolRegister([deposit], 1, new URLSearchParams({q: 'banc', contribution_type_id: 'banc'}), false))
    .toMatchObject({items: [deposit], total: 1});
});


it('cherche un reçu imprimé dans les pages locales et rejette les copies dupliquées', () => {
  const first = {payment_id: 'ref-1', status: 'PENDING', receipt_number: 'REC-001', student: 'Exemple Un'};
  const second = {payment_id: 'ref-2', status: 'PRINTED', receipt_number: 'REC-002', student: 'Exemple Deux'};
  const counts = {PENDING: 1, PRINTED: 1, FAILED: 0, SUBMITTED: 0};
  const pages = [{items: [first], counts, has_more: true}, {items: [second], counts, has_more: false}];
  const params = new URLSearchParams({status: 'PRINTED', q: '002 deux'});
  expect(filterReceiptQueue(pages, params)).toMatchObject({items: [second], has_more: false});
  expect(filterReceiptQueue(pages.slice(0, 1), params)).toBeNull();
  expect(filterReceiptQueue([pages[0], {...pages[1], items: [first]}], params)).toBeNull();
});
