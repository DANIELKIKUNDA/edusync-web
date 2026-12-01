import {describe, expect, it} from 'vitest';
import {completedSchoolMonthIndex, isCompletedSchoolMonth} from '../src/recovery_due';

describe('recouvrement scolaire après consommation du mois', () => {
  it('le 1er décembre, septembre à novembre sont échus mais pas décembre', () => {
    const day = new Date(2026, 11, 1, 12);
    expect(completedSchoolMonthIndex(day)).toBe(2);
    expect(isCompletedSchoolMonth('Septembre', day)).toBe(true);
    expect(isCompletedSchoolMonth('Novembre', day)).toBe(true);
    expect(isCompletedSchoolMonth('Décembre', day)).toBe(false);
  });

  it('le 1er janvier, décembre devient échu', () => {
    const day = new Date(2027, 0, 1, 12);
    expect(isCompletedSchoolMonth('Décembre', day)).toBe(true);
    expect(isCompletedSchoolMonth('Janvier', day)).toBe(false);
  });

  it('en septembre, aucun mois de la nouvelle année scolaire n’est encore échu', () => {
    const day = new Date(2026, 8, 15, 12);
    expect(completedSchoolMonthIndex(day)).toBe(-1);
    expect(isCompletedSchoolMonth('Septembre', day)).toBe(false);
  });
});
