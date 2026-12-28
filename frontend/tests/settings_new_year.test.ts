// « Préparer la nouvelle année »: which year is taken over, and what the person reads.
import {expect, it} from 'vitest';
import {carriedWords, yearBefore} from '../src/settings_new_year';
import type {AcademicYear} from '../src/api';

const y = (label: string, status = 'CLOSED') => ({id: label, label, code: label, start_date: `${label.slice(0, 4)}-09-01`, status}) as AcademicYear;

it('the closest year before, never a later one', () => {
  const years = [y('2028-2029', 'PREPARED'), y('2025-2026'), y('2026-2027', 'ACTIVE'), y('2027-2028', 'PREPARED')];
  expect(yearBefore(years, years[3])?.label).toBe('2026-2027');
  expect(yearBefore(years, years[0])?.label).toBe('2027-2028');
  expect(yearBefore(years, years[1])).toBeUndefined();
});

it('says only what there is, in the singular and the plural', () => {
  expect(carriedWords({CLASSES: 12, PRICES: 1, ARRIVALS: 1, DISCOUNTS: 0, PROGRAMMES: 2})).toEqual(['12 classes', '1 prix', '1 règle d’arrivée en cours d’année', '2 programmes de cours']);
});
