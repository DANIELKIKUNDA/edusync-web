import {describe, expect, it} from 'vitest';
import {feesDone, feesOfChange} from '../src/class_change_fees';

describe('changement de classe : les frais', () => {
  it('dit le mois du nouveau prix avant de confirmer', () => {
    expect(feesOfChange('2026-11-15')).toContain('à partir de novembre, l’élève paie le prix de la nouvelle classe');
    expect(feesOfChange('2026-10-02')).toContain('à partir d’octobre');
    expect(feesOfChange('')).toBe('');
  });
  it('dit après ce qui a été fait, et seulement cela', () => {
    expect(feesDone({since: '2026-11-01', new_price: 8, stopped: 1, kept: 0, advance: true})).toBe('Nouveau prix à partir de novembre. Le trop-payé est gardé comme avance de la famille.');
    expect(feesDone({since: '2026-11-01', new_price: 0, stopped: 0, kept: 0, advance: false})).toBe('');
    expect(feesDone(undefined)).toBe('');
  });
});
