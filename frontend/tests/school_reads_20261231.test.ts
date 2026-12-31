// Les chiffres de l'école lisibles sans internet (31/12/2026) : la porte de l'appareil, même sens que SchoolReads du serveur.
import {describe, expect, it} from 'vitest';
import {addMoney, covers, DeviceSchoolReads, OfflinePeriodError, sumDays, sumDaysByFee} from '../src/offline/school_reads';
import {dailyScreens} from '../src/offline/screen_copies';

const DAYS = {from: '2026-09-01', to: '2026-12-31',
  received: [{day: '2026-12-22', currency: 'CDF', amount: '50000.00'}, {day: '2026-12-27', currency: 'CDF', amount: '20000.00'},
    {day: '2026-12-27', currency: 'USD', amount: '5.00'}, {day: '2026-12-30', currency: 'CDF', amount: '0.10'}, {day: '2026-12-30', currency: 'CDF', amount: '0.20'}],
  received_by_fee: [{day: '2026-12-27', currency: 'CDF', fee: 'Minerval', amount: '20000.00'}, {day: '2026-12-30', currency: 'CDF', fee: 'Minerval', amount: '0.30'},
    {day: '2026-12-30', currency: 'CDF', fee: 'Frais divers', amount: '-1500.50'}],
  expenses: [{day: '2026-12-30', currency: 'CDF', amount: '2500.00'}]};

describe('l’argent, exact au centime', () => {
  it('addition décimale sans erreur de virgule flottante', () => {
    expect(addMoney('0.10', '0.20')).toBe('0.30');
    expect(addMoney('20000.00', '-1500.50')).toBe('18499.50');
    expect(addMoney('-1', '0.5')).toBe('-0.50');
  });
  it('n’importe quelle période = la somme de ses jours, par devise', () => {
    expect(sumDays(DAYS.received, '2026-12-25', '2026-12-31')).toEqual({CDF: '20000.30', USD: '5.00'});
    expect(sumDays(DAYS.received, '2026-12-22', '2026-12-22')).toEqual({CDF: '50000.00'});
    expect(sumDaysByFee(DAYS.received_by_fee, '2026-12-01', '2026-12-31')).toEqual([
      {currency: 'CDF', fee: 'Minerval', amount: '20000.30'}, {currency: 'CDF', fee: 'Frais divers', amount: '-1500.50'}]);
  });
  it('une période hors des jours gardés n’est pas devinée', () => {
    expect(covers(DAYS, '2026-08-01', '2026-12-31')).toBe(false);
    expect(covers(DAYS, '2026-10-01', '2026-10-31')).toBe(true);
  });
});

const fakeFetch = (answers: Record<string, unknown>, cachedAt?: number) => (async (url: string) => {
  const path = String(url).split('?')[0]; const body = answers[path];
  return new Response(JSON.stringify(body ?? {}), {status: body ? 200 : 404, headers: {'Content-Type': 'application/json', ...(cachedAt ? {'X-EduSync-Cached-At': String(cachedAt)} : {})}});
}) as unknown as typeof fetch;

describe('la porte de l’appareil', () => {
  it('reçu, dépensé : depuis les jours gardés, avec l’heure de la copie', async () => {
    const reads = new DeviceSchoolReads('t', 'y1', fakeFetch({'/api/v1/finance/recovery/cash-days': DAYS}, 1767182700000));
    expect(await reads.received('2026-12-25', '2026-12-31')).toEqual({value: {CDF: '20000.30', USD: '5.00'}, at: 1767182700000});
    expect((await reads.received('2026-12-01', '2026-12-31', 'Minerval')).value).toEqual({CDF: '20000.30'});
    expect((await reads.spent('2026-12-30', '2026-12-30')).value).toEqual({CDF: '2500.00'});
    await expect(reads.received('2026-08-01', '2026-08-31')).rejects.toBeInstanceOf(OfflinePeriodError);
  });
  it('« Qui n’a pas payé ? » : le rapport même de l’écran, sans l’année', async () => {
    const reads = new DeviceSchoolReads('t', 'y1', fakeFetch({'/api/v1/finance/recovery/direction-report': {academic_year: {id: 'y1'}, summary: {not_in_order: 9}}}));
    expect((await reads.due('CDF', null, null)).value).toEqual({summary: {not_in_order: 9}});
  });
  it('l’appareil garde la lecture jour par jour pour qui supervise les caisses', () => {
    const who = ['finance.recovery.monthly.read', 'finance.cash.other.read'];
    expect(dailyScreens(who, 'y1')).toContain('/api/v1/finance/recovery/cash-days?year_id=y1');
    expect(dailyScreens(['finance.recovery.monthly.read'], 'y1').some(u => u.includes('cash-days'))).toBe(false);
  });
});
