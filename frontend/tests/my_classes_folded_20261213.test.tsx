// @vitest-environment jsdom
// 13/12/2026 (owner, « niveau zéro »): each class of « Mes classes » is folded and says what is left; opened, each course
// says « n à donner » or « fini ».
import React from 'react';
import {render, screen, fireEvent} from '@testing-library/react';
import {expect, it, vi} from 'vitest';

const mine = {classes: [
  {class_id: 'a', label: '1re A', section_label: 'Primaire', courses: [{course_code: 'FR', label: 'Français'}, {course_code: 'MA', label: 'Mathématiques'}]},
  {class_id: 'b', label: '2e A', section_label: 'Primaire', courses: [{course_code: 'FR', label: 'Français'}]}], titular_of: []};
vi.mock('../src/api', async (orig) => ({...(await orig() as object),
  getMyTeaching: async () => mine,
  getMyGradesTodo: async () => ({teaches: true, items: [{class_id: 'a', class_label: '1re A', course_code: 'FR', course_label: 'Français', period: 'P1', missing: 3}]})}));
vi.mock('../src/pedagogy_cache', () => ({cachedMine: () => null, prefetchMine: async () => mine}));

it('« Mes classes » : classes fermées, ce qui reste, puis les cours', async () => {
  const {MyClassesTab} = await import('../src/pedagogy_teachers');
  render(<MyClassesTab token="t"/>);
  expect(await screen.findByText('1 à finir')).toBeTruthy();
  expect(screen.getByText('Tout est donné')).toBeTruthy();
  expect(screen.queryByRole('button', {name: /Mathématiques/})).toBeNull();          // folded
  fireEvent.click(screen.getByRole('button', {name: /1re A/}));
  expect(screen.getByRole('button', {name: 'Français · 3 à donner'})).toBeTruthy();
  expect(screen.getByRole('button', {name: 'Mathématiques · fini'})).toBeTruthy();
});
