// Fiche de stock sans réseau (robot hors connexion, nuit du 31/12/2026: « Imprimer la fiche de stock » asked for the network).
// The device draws it from the copy of the stock list it keeps — only when that copy holds every article (the server's sheet
// lists them all) — with the server's title, columns and order (article, then code). Quantities are copied as written.
import {tableDocument, type PrintedSchool, type SchoolInput} from './student_exports';

type Item = {code: string; label: string; item_kind?: string; unit?: string | null; quantity: string | number; low_threshold: string | number};
export type StockCopy = {items: Item[]; total?: number; school?: PrintedSchool | null};

export class IncompleteStock extends Error {
  constructor() { super('La liste gardée sur l’appareil n’a pas tous les articles : imprimez la fiche au retour du réseau.'); }
}
const byLabel = (a: Item, b: Item) => a.label.localeCompare(b.label, 'fr') || a.code.localeCompare(b.code, 'fr');
const text = (v: unknown) => (v === null || v === undefined ? '' : String(v));

export function stockRows(copy: StockCopy, format: 'pdf' | 'xlsx'): string[][] {
  if (typeof copy.total === 'number' && copy.total > copy.items.length) throw new IncompleteStock();
  return [...copy.items].sort(byLabel).map(r => format === 'pdf'
    ? [r.code, r.label, text(r.unit), text(r.quantity), text(r.low_threshold)]
    : [r.code, r.label, text(r.item_kind), text(r.unit), text(r.quantity), text(r.low_threshold)]);
}

export function stockSheetDocument(format: 'pdf' | 'xlsx', copy: StockCopy, name: SchoolInput = 'EduSync') {
  const school = copy.school?.name ? copy.school : name;          // the letterhead the server sent with the list
  return format === 'pdf'
    ? tableDocument('pdf', school, 'Fiche de stock', ['Code', 'Article', 'Unité', 'Disponible', 'Seuil'], [80, 200, 80, 80, 80], stockRows(copy, 'pdf'))
    : tableDocument('xlsx', school, 'Stock', ['Code', 'Article', 'Type', 'Unité', 'Quantité', 'Seuil faible'], [70, 180, 90, 70, 70, 70], stockRows(copy, 'xlsx'));
}
