import {expect, test} from 'vitest';
import {periodBounds, periodicReportPath} from '../src/offline/screen_copies';
import {periodDisplay, periodicReportDocument, periodicReportRows, periodicTitle} from '../src/offline/report_exports';

test('le titre et la période disent exactement ce que dit le serveur', () => {
  expect(periodicTitle({title: 'Rapport financier consolidé'}, 'MENSUEL')).toBe('RAPPORT FINANCIER MENSUEL CONSOLIDÉ');
  expect(periodicTitle({title: 'Rapport des frais scolaires'}, 'JOURNALIER')).toBe('RAPPORT JOURNALIER DES FRAIS SCOLAIRES');
  expect(periodicTitle({title: 'Ventes'}, 'PERSONNALISE')).toBe('RAPPORT DE PÉRIODE — VENTES');
  expect(periodDisplay('2026-12-31', '2026-12-31')).toBe('jeudi, le 31/12/2026');
  expect(periodDisplay('2026-12-28', '2027-01-03')).toBe('Du 28/12/2026 au 03/01/2027');
});

test('les montants sont recopiés tels quels, FC et USD jamais additionnés', () => {
  const rows = periodicReportRows({profile: {}, start_date: '2026-12-31', end_date: '2026-12-31', totals: {CDF: '15000.00', USD: '20.50'},
    rows: [{paid_day: '2026-12-31', last_name: 'KASONGO', first_name: 'Daniel', class_label: '3e A', observation: 'Décembre', currency: 'CDF', amount: '15000.00'},
      {paid_day: '2026-12-31', last_name: 'MBUYI', observation: 'Tenue', currency: 'USD', amount: '20.50'}]});
  expect(rows).toEqual([['1', '31/12/2026', 'KASONGO Daniel', '3e A', 'Décembre', '15000.00', ''], ['2', '31/12/2026', 'MBUYI', '', 'Tenue', '', '20.50'],
    ['', '', 'TOTAL', '', '', '15000.00', '20.50']]);
});

test('le classeur est un vrai fichier Excel, et les copies couvrent jour, semaine et mois', async () => {
  const file = await periodicReportDocument({profile: {title: 'Rapport financier consolidé'}, start_date: '2026-12-01', end_date: '2026-12-31', totals: {}, rows: []}, 'MENSUEL');
  expect(file.name).toBe('rapport_financier_mensuel_consolide.xlsx');
  expect(new Uint8Array(await file.arrayBuffer()).slice(0, 2)).toEqual(new Uint8Array([0x50, 0x4b]));
  expect(periodBounds('HEBDOMADAIRE', '2026-12-31')).toEqual(['2026-12-28', '2027-01-03']);
  expect(periodBounds('MENSUEL', '2026-12-31')).toEqual(['2026-12-01', '2026-12-31']);
  expect(periodicReportPath('CONSOLIDE', 'JOURNALIER', '2026-12-31', '2026-12-31', '.xlsx'))
    .toBe('/finance/reports/periodic.xlsx?profile_code=CONSOLIDE&period_type=JOURNALIER&start=2026-12-31&end=2026-12-31');
});
