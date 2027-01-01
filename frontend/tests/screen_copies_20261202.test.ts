// Owner mission 2026-12-02: the device keeps the daily screens at the EXACT address each screen asks.
import {describe, expect, it} from 'vitest';
import {dailyScreens, headcountScreens, sectionScreens, unpaidScreens} from '../src/offline/screen_copies';

const Y = '1410c757-8f23-41be-9b75-30c74a6c8257';
const now = new Date(2026, 11, 2, 9, 0);

describe('écrans du jour', () => {
  it('le chargé financier : recouvrement de l’année, journée de caisse du jour, sessions du mois', () => {
    const u = dailyScreens(['finance.recovery.monthly.read', 'finance.cash.other.read', 'finance.cash.read', 'finance.receipts.read'], Y, now);
    expect(u).toContain(`/api/v1/finance/recovery/classes?year_id=${Y}`);
    expect(u).toContain('/api/v1/finance/cash/day?day=2026-12-02');
    expect(u).toContain('/api/v1/finance/cash/day-summary?day=2026-12-02');
    expect(u).toContain('/api/v1/finance/cash/sessions?start=2026-12-01&end=2026-12-02&limit=20&offset=0');
    expect(u).toContain('/api/v1/finance/checkout/receipt-queue?status=PENDING&limit=50&offset=0');
  });
  it('rien que le rôle ne peut pas lire', () => {
    expect(dailyScreens(['students.read'], Y, now).some(x => x.includes('/finance/'))).toBe(false);
  });
  it('prépare le rapport du jour selon la permission correspondante', () => {
    const preview = '/api/v1/finance/cash/day/report-preview?day=2026-12-02';
    expect(dailyScreens(['finance.reports.daily.generate'], Y, now)).toContain(preview);
    expect(dailyScreens(['finance.recovery.monthly.read'], Y, now)).not.toContain(preview);
  });
  it('prépare les dépôts et mouvements dans le périmètre du guichet', () => {
    const permissions = ['contributions.read', 'contributions.register.read', 'headcounts.movements.read'];
    const urls = dailyScreens(permissions, Y, now);
    expect(urls).toContain('/api/v1/effectifs/contribution-types');
    expect(urls).toContain(`/api/v1/effectifs/deposits?scope=ALL&year_id=${Y}&limit=100&offset=0`);
    const sections = {school_wide: false, sections: [{code: 'SECONDAIRE'}]};
    expect(sectionScreens(sections, Y, 'headcounts.movements.read')).toContain(
      `/api/v1/effectifs/movements?scope=SECONDAIRE&year_id=${Y}&limit=50&offset=0`);
    expect(sectionScreens(sections, Y, 'contributions.register.read')).toContain(
      `/api/v1/effectifs/contribution-register?scope=SECONDAIRE&year_id=${Y}`);
  });
  it('prépare les documents uniquement pour les formats et sections autorisés', () => {
    const permissions = ['headcounts.read', 'headcounts.by_class.read', 'headcounts.export',
      'contributions.register.read', 'contributions.register.export_xlsx'];
    expect(dailyScreens(permissions, Y)).toContain(
      `/api/v1/effectifs/counts/offline-copy?format=pdf&group_by=class&scope=ALL&year_id=${Y}`);
    expect(dailyScreens(permissions, Y)).toContain(
      `/api/v1/effectifs/deposits/offline-copy?scope=ALL&year_id=${Y}`);
    expect(dailyScreens(['headcounts.read', 'headcounts.by_class.read'], Y).some(path => path.includes('offline-copy'))).toBe(false);
    expect(sectionScreens({sections:[{code:'SECONDAIRE'}]}, Y, 'headcounts.by_class.read', permissions)).toContain(
      `/api/v1/effectifs/counts/offline-copy?format=xlsx&group_by=class&scope=SECONDAIRE&year_id=${Y}`);
  });
  it('prépare chaque année d’effectifs avec ses droits et ses propres clés', () => {
    const permissions = ['headcounts.read', 'headcounts.by_class.read', 'headcounts.movements.read', 'headcounts.export'];
    const old = 'annee-de-recette';
    const paths = headcountScreens(permissions, old);
    expect(paths).toContain(`/api/v1/effectifs/overview?scope=ALL&year_id=${old}`);
    expect(paths).toContain(`/api/v1/effectifs/movements?scope=ALL&year_id=${old}&limit=50&offset=0`);
    expect(paths).toContain(`/api/v1/effectifs/counts/offline-copy?format=pdf&group_by=class&scope=ALL&year_id=${old}`);
    expect(paths.every(path => path.includes('year_id='+old))).toBe(true);
    expect(paths.some(path => path.includes('by_option'))).toBe(false);
  });
  it('le préfet limité au secondaire : les effectifs de sa section', () => {
    expect(sectionScreens({school_wide: false, sections: [{code: 'SECONDAIRE'}]}, Y, 'headcounts.by_class.read')).toEqual([
      `/api/v1/effectifs/overview?scope=SECONDAIRE&year_id=${Y}`, `/api/v1/effectifs/counts?group_by=class&scope=SECONDAIRE&year_id=${Y}`]);
    expect(sectionScreens({school_wide: true, sections: [{code: 'SECONDAIRE'}]}, Y, 'headcounts.by_class.read')).toContain(
      '/api/v1/effectifs/counts?group_by=class&scope=SECONDAIRE&year_id='+Y);
  });
});

describe('« Qui n’a pas payé ? »', () => {
  const months = ['Septembre', 'Octobre', 'Novembre', 'Décembre', 'Janvier'].map((label, i) => ({order: i + 1, label}));
  const fees = [{id: 'f1', periods: months}, {id: 'f2', periods: months}];
  const u = unpaidScreens(fees, Y, '2026-09-01', now);
  it('même adresse que le panneau (année, devise, frais, période, date du jour)', () => {
    expect(u[0]).toBe(`/api/v1/finance/recovery/direction-report?year_id=${Y}&currency=CDF&as_of=2026-12-02`);
    expect(u).toContain(`/api/v1/finance/recovery/direction-report?year_id=${Y}&currency=CDF&fee_type_id=f1&period_order=3&as_of=2026-12-02`);
  });
  it('par frais, seulement les mois échus (septembre à novembre au 2 décembre) — économie de données', () => {
    expect(u.filter(x => x.includes('fee_type_id=f1&period_order'))).toHaveLength(3);
    expect(u.some(x => x.includes('fee_type_id=f1&period_order=4'))).toBe(false);
    const whole = u.filter(x => !x.includes('fee_type_id') && x.includes('period_order'));
    expect(whole.filter(x => x.includes('currency=CDF'))).toHaveLength(5);
    expect(whole.filter(x => x.includes('currency=USD'))).toHaveLength(5);          // 01/01/2027: « qui n’a pas payé septembre ? » must know there is nothing in dollars
  });
});

describe('« Suivi des frais » d’un membre limité à une section', () => {
  it('chaque lecture est préparée avec sa section, une seule fois par section', async () => {
    const {feeSectionScreens} = await import('../src/offline/screen_copies');
    const u = feeSectionScreens([{section_id: 'prim'}, {section_id: 'prim'}, {section_id: null}]);
    expect(u.slice(0, 6)).toEqual(['/api/v1/finance/fees/taxonomy?currency=CDF&section_id=prim', '/api/v1/finance/fees/overview?currency=CDF&section_id=prim',
      '/api/v1/finance/fees/students?currency=CDF&section_id=prim&limit=200',
      // robot hors connexion (31/12/2026): the other currency too, after the school's own, then « Situation »
      '/api/v1/finance/fees/taxonomy?currency=USD&section_id=prim', '/api/v1/finance/fees/overview?currency=USD&section_id=prim',
      '/api/v1/finance/fees/students?currency=USD&section_id=prim&limit=200']);
    expect(u).toContain('/api/v1/finance/fees/students?currency=CDF&section_id=prim&status=PARTIAL&limit=200');
    expect(new Set(u).size).toBe(u.length);
  });
});
