// @vitest-environment jsdom
// 2027-01-02: a renewed session never reloads a screen being filled in; a screen that could not load tries again.
import {renderHook} from '@testing-library/react';
import {readFileSync} from 'node:fs';
import {expect, it} from 'vitest';
import {useEntryKey} from '../src/platform/entry_key';

it('suit la clé tant que rien n’est chargé, puis ne bouge plus', () => {
  const h = renderHook(({t, ok}) => useEntryKey(t, ok), {initialProps: {t: 'a', ok: false}});
  h.rerender({t: 'b', ok: false}); expect(h.result.current).toBe('b');
  h.rerender({t: 'b', ok: true}); h.rerender({t: 'c', ok: true}); expect(h.result.current).toBe('b');
});

it.each(['pedagogy_reprise', 'attendance_screens', 'pedagogy_bulletins', 'pedagogy_deliberation', 'pedagogy_teachers', 'settings_maintenance', 'settings_page',
  'settings_payment', 'settings_tariffs', 'visibility_policy', 'parents_school', 'parents_reminders'])('%s protège la saisie', f => {
  expect(readFileSync(`src/${f}.tsx`, 'utf8')).toMatch(/useEntryKey\(token, /);
});
