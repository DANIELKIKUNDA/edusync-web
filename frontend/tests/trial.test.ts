import {describe, expect, it} from 'vitest';
import {formula} from '../src/opening/request';
import {left, longDay, price, toCall} from '../src/platform/trial';

describe('the free trial', () => {
  it('says the days that remain', () => {
    expect([30, 2, 1, 0].map(d => left({days_left: d}))).toEqual(['Encore 30 jours gratuits', 'Encore 2 jours gratuits', 'Dernier jour gratuit', 'Essai gratuit terminé']);
    expect(longDay('2027-01-27')).toBe('27 janvier 2027');
  });
  it('says the price, and whom to call', () => {
    expect(price({monthly_price: '50'})).toBe('50 $ par mois'); expect(price({monthly_price: null})).toBe('Prix à convenir');
    expect([8, 7, 0].map(d => toCall({days_left: d}))).toEqual([false, true, true]);
  });
  it('announces before the trial the prices the server says after it', () => {
    const f = (finance: boolean, pedagogy: boolean, parents: boolean) => formula({finance, pedagogy, parents})?.price;
    expect([f(true, false, false), f(false, true, false), f(true, true, false), f(true, false, true), f(false, true, true), f(true, true, true)]).toEqual([30, 30, 50, 45, 45, 75]);
  });
});
