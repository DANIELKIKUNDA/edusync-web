import {expect, test} from 'vitest';
import {IncompleteStock, stockRows, stockSheetDocument} from '../src/offline/stock_exports';

const items = [{code: 'C2', label: 'Craie', item_kind: 'CONSUMABLE', unit: 'boîte', quantity: '4.000', low_threshold: '5.000'},
  {code: 'A1', label: 'Agrafes', item_kind: 'CONSUMABLE', unit: null, quantity: '12', low_threshold: '2'},
  {code: 'C1', label: 'Craie', item_kind: 'SALE_PRODUCT', unit: 'boîte', quantity: '0', low_threshold: '1'}];

test('la fiche de l’appareil suit la fiche du serveur : article puis code, colonnes, quantités telles quelles', () => {
  expect(stockRows({items, total: 3}, 'pdf')).toEqual([['A1', 'Agrafes', '', '12', '2'], ['C1', 'Craie', 'boîte', '0', '1'], ['C2', 'Craie', 'boîte', '4.000', '5.000']]);
  expect(stockRows({items, total: 3}, 'xlsx')[0]).toEqual(['A1', 'Agrafes', 'CONSUMABLE', '', '12', '2']);
});

test('une liste gardée incomplète ne donne jamais une fausse fiche', async () => {
  expect(() => stockRows({items, total: 120}, 'pdf')).toThrow(IncompleteStock);
  const pdf = await stockSheetDocument('pdf', {items, total: 3}, 'École');
  expect(pdf.name).toBe('fiche_de_stock.pdf');
  expect(new TextDecoder().decode(new Uint8Array(await pdf.arrayBuffer()).slice(0, 5))).toBe('%PDF-');
});
