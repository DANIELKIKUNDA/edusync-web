// Registre du personnel sans réseau (robot hors connexion, nuit du 31/12/2026: « Imprimer PDF » of Personnel asked for the
// network). The device draws it from the copy of the same list (same filters) it keeps — only when that copy holds every
// agent — with the server's columns and words (documents/personnel.py), the PDF with 8 columns, the Excel with 9.
import {tableDocument, type PrintedSchool, type SchoolInput} from './student_exports';

type Assignment = {is_primary?: boolean; function_label?: string | null; scope_value?: string | null};
type Staff = {employee_no?: string | null; last_name?: string | null; middle_name?: string | null; first_name?: string | null; category?: string | null;
  status?: string | null; phone?: string | null; qualification?: string | null; assignments?: Assignment[] | null; has_linked_access?: boolean};
export type StaffCopy = {items: Staff[]; total?: number; school?: PrintedSchool | null};

export class IncompleteRegister extends Error {
  constructor() { super('La liste gardée sur l’appareil n’a pas tout le personnel de ce filtre : imprimez le registre au retour du réseau.'); }
}
const primary = (s: Staff): Assignment => { const a = s.assignments ?? []; return a.find(x => x.is_primary) ?? a[0] ?? {}; };
const full = (s: Staff) => [s.last_name, s.middle_name, s.first_name].filter(Boolean).join(' ');

export function registerRows(copy: StaffCopy, format: 'pdf' | 'xlsx'): string[][] {
  if (typeof copy.total === 'number' && copy.total > copy.items.length) throw new IncompleteRegister();
  return copy.items.map(s => {
    const p = primary(s), account = s.has_linked_access ? 'Oui' : 'Non';
    return format === 'pdf'
      ? [s.employee_no ?? '', full(s), s.category ?? '', s.status ?? '', s.phone || '', p.function_label || '', p.scope_value || 'École', account]
      : [s.employee_no ?? '', full(s), s.category ?? '', s.status ?? '', s.phone || '', s.qualification || '', p.function_label || '', p.scope_value || 'École', account];
  });
}

export function registerDocument(format: 'pdf' | 'xlsx', copy: StaffCopy, name: SchoolInput = 'EduSync') {
  const school = copy.school?.name ? copy.school : name;          // the letterhead the server sent with the list
  return format === 'pdf'
    ? tableDocument('pdf', school, 'Registre du personnel', ['Matricule', 'Nom complet', 'Catégorie', 'Statut', 'Téléphone', 'Fonction', 'Périmètre', 'Compte'],
      [22, 43, 27, 22, 28, 42, 30, 18], registerRows(copy, 'pdf'))
    : tableDocument('xlsx', school, 'Registre du personnel', ['Matricule', 'Nom complet', 'Catégorie', 'Statut', 'Téléphone', 'Qualification', 'Fonction principale', 'Périmètre', 'Compte lié'],
      [16, 30, 18, 15, 18, 24, 28, 20, 14], registerRows(copy, 'xlsx'));
}
