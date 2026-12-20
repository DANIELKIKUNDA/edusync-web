// @vitest-environment jsdom
import React from 'react';
import {readFileSync} from 'node:fs';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import {cleanup, render, screen, waitFor, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import SchoolingPage from '../src/schooling';
import {filterDirectory, filterFamilies} from '../src/offline/directory';

const pupil = {id: 'p1', school_id: 's', family_id: 'f1', family_name: 'Famille KASONGO', matricule: 'M-1', last_name: 'KASONGO', middle_name: 'TEST', first_name: 'Aline', status: 'ABANDON', profile_completeness: 60, version: 1,
  class_label: '3e A', birth_date: '2015-03-04', guardians: [{id: 'g', full_name: 'PAPA KASONGO', role: 'PERE', phone: null, is_primary: true}],
  enrollments: [{id: 'e', academic_year_label: '2026-2027', class_label: '3e A', enrollment_kind: 'NEW'}], history: []};
const family = {id: 'f1', code: 'F-1', display_name: 'Famille KASONGO', contact_status: 'TO_COMPLETE', child_count: 1, guardians: [], children: [pupil]};
const summary = {total_students: 9, active_students: 8, profiles_to_complete: 7, new_enrollments: 6, reenrollments: 5, families: 4, families_to_complete: 3, guardians: 1,
  large_family_candidates: 0, staff_children: 2, abandoned: 1, transferred: 0};
let asked: string[];
beforeEach(() => {
  asked = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const u = new URL(String(input), 'http://x'); const p = u.pathname.replace(/.*\/api\/v1/, ''); asked.push(p + u.search);
    const body = p === '/schooling/summary' ? summary : p === '/schooling/students/p1' ? pupil : p === '/schooling/families/f1' ? family
      : p === '/schooling/students' ? {items: [pupil], limit: 50, offset: 0, has_more: false} : p === '/schooling/families' ? {items: [family], limit: 50, offset: 0, has_more: false}
      : /selector|classes|years/.test(p) ? [] : {items: []};
    return new Response(JSON.stringify(body), {status: 200, headers: {'Content-Type': 'application/json'}});
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const open = () => render(<SchoolingPage token="t" schoolName="École" permissions={['students.read', 'families.read']}/>);

it.each([
  ['Élèves actifs : 8', '/schooling/students', {status: 'ACTIVE'}], ['Nouvelles inscriptions : 6', '/schooling/students', {kind: 'NEW'}],
  ['Réinscriptions : 5', '/schooling/students', {kind: 'REENROLLMENT'}], ['Enfants d’agents : 2', '/schooling/students', {kind: 'STAFF_CHILD'}],
  ['Abandons et transferts : 1', '/schooling/students', {kind: 'MOVED'}], ['Familles de l’année : 4', '/schooling/families', {enrolled_only: 'true'}],
  ['Contacts à compléter : 3', '/schooling/families', {enrolled_only: 'true', contact_status: 'TO_COMPLETE'}],
])('la carte « %s » ouvre sa propre liste', async (name, path, want) => {
  open();
  const card = await screen.findByRole('button', {name: new RegExp(`^${name}\\.`)}); asked = [];
  await userEvent.click(card);
  await waitFor(() => {
    const own = asked.filter(x => x.startsWith(`${path}?`)).map(x => Object.fromEntries(new URL(x, 'http://x').searchParams));
    expect(own.at(-1)).toMatchObject(want);
  });
});

it('fiche élève puis fiche famille : au centre, en mots simples, et on passe de l’une à l’autre', async () => {
  const {container} = open();
  await userEvent.click(await screen.findByRole('button', {name: /KASONGO TEST Aline/}));
  let card = await screen.findByRole('dialog', {name: /KASONGO TEST Aline/});
  expect(container.contains(card)).toBe(false);
  for (const word of ['Abandon', 'Père', '04/03/2015']) expect(card.textContent).toContain(word);
  expect(card.textContent).not.toMatch(/ABANDON|PERE/);
  expect(card.textContent).toContain('Il manque : le sexe, le lieu de naissance, la nationalité, l’adresse, l’école précédente.');
  await userEvent.click(within(card).getByRole('tab', {name: 'Historique'}));
  expect(card.textContent).toContain('Nouvelle inscription');
  await userEvent.click(within(card).getByRole('tab', {name: 'Profil'}));
  await userEvent.click(within(card).getByRole('button', {name: /Famille KASONGO/}));
  card = await screen.findByRole('dialog', {name: 'Fiche de Famille KASONGO'});
  expect(screen.getAllByRole('dialog')).toHaveLength(1);
  await userEvent.click(within(card).getByRole('button', {name: /Aline/}));
  await screen.findByRole('dialog', {name: /KASONGO TEST Aline/});
  await userEvent.keyboard('{Escape}');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
});

it('un contact à compléter se complète dans la fiche de la famille', async () => {
  render(<SchoolingPage token="t" schoolName="École" permissions={['students.read', 'families.read', 'families.responsibles.add']}/>);
  await userEvent.click(await screen.findByRole('button', {name: /Famille KASONGO/}));
  const card = await screen.findByRole('dialog', {name: 'Fiche de Famille KASONGO'});
  expect(card.textContent).toContain('Il manque : le nom d’un responsable et un téléphone.');
  await userEvent.click(within(card).getByRole('button', {name: 'Compléter'}));
  await userEvent.type(within(card).getByLabelText('Nom du responsable *'), 'PAPA KASONGO');
  await userEvent.click(within(card).getByRole('button', {name: 'Enregistrer'}));
  expect(within(card).getByRole('alert').textContent).toContain('numéro de téléphone');
  await userEvent.type(within(card).getByLabelText('Téléphone *'), '0990000000');
  await userEvent.click(within(card).getByRole('button', {name: 'Enregistrer'}));
  await waitFor(() => expect(asked).toContain('/schooling/families/f1/guardians'));
});

it('sans internet, les mêmes listes ; jamais une liste fausse', () => {
  const all = [{id: 1, status: 'ACTIVE', enrollment_kind: 'NEW', profile_completeness: 90}, {id: 2, status: 'ABANDON', enrollment_kind: 'REENROLLMENT', profile_completeness: 10, staff_child: true},
    {id: 3, status: 'ACTIVE', enrollment_kind: 'TRANSFER_IN', profile_completeness: 20}];
  const ids = (kind: string) => filterDirectory(all, new URLSearchParams({kind})).items.map(x => x.id);
  expect(['NEW', 'REENROLLMENT', 'STAFF_CHILD', 'MOVED', 'TO_COMPLETE', 'INCONNU'].map(ids)).toEqual([[1, 3], [2], [2], [2], [3], []]);
  const page = (items: any[]) => [{items, offset: 0, has_more: false}]; const year = new URLSearchParams({enrolled_only: 'true'});
  expect(filterFamilies(page([{code: 'A', current_children: 1}, {code: 'B', current_children: 0}]), year)?.items.map(x => x.code)).toEqual(['A']);
  expect(filterFamilies(page([{code: 'A'}]), year)).toBeNull();
});

// 2026-12-19: the list of classes opened behind « Changer de classe » — found by the robot, invisible to jsdom.
it('la fiche reste sous tout ce qui s’ouvre depuis elle', () => {
  const level = (file: string, rule: string) => { const css = readFileSync(`src/${file}`, 'utf8'); const at = css.indexOf(rule); expect(at, rule).toBeGreaterThan(-1); return Number(/z-index:\s*(\d+)/.exec(css.slice(at, css.indexOf('}', at)))?.[1]); };
  const record = level('platform/record_window.css', '.drawerBackdrop.rw-backdrop{');
  const above = [level('platform/record_window.css', '~.nestedModal{'), level('class_select.css', '.cs-panel{position:fixed'), level('styles.css', '.pdfv-backdrop'), level('documents.css', '.docViewerBackdrop'),
    level('decision_wizard.css', '.dw-backdrop'), level('platform/shell.css', '.es-modal-backdrop{position')];
  for (const z of above) expect(z).toBeGreaterThan(record);
});
// Owner, 2026-12-20: no menu to discover, every action of the pupil's record is a button in sight.
it('la fiche élève montre chaque action en bouton, sans menu', () => {
  const source = readFileSync('src/schooling.tsx', 'utf8');
  for (const label of ['Changer de classe', 'Transfert', 'Suspendre', 'Déclarer abandon', 'Réintégrer']) expect(source).toMatch(new RegExp(`<button[^\n]{0,200}>${label}</button>`));
  expect(source).not.toContain('Changer la situation');
});
