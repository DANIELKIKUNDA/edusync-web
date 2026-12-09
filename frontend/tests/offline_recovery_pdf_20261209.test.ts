import {describe, expect, it} from 'vitest';
import {PDFDocument} from 'pdf-lib';
import {strFromU8, unzipSync} from 'fflate';
import {classRegisterDocument, money, monthlyDocument, summaryDocument} from '../src/offline/recovery_exports';

// Owner, 2026-12-09: « le responsable financier doit aussi, comme les autres, avoir des PDF sans réseau ». Fictitious school.
const SCHOOL = {name: 'ÉCOLE FICTIVE', address: 'Av. Essai 1', city: 'Ville Test', province: 'Province Test', phone: '+243 990 000 000', email: 'ecole@exemple.test'};
const row = (label: string) => ({label, month_label: label, debtors: 6, in_order: 4, not_in_order: 2, expected: '210000', cash_collected: '150000',
  outside_cash: '0', regularized_total: '150000', remaining: '60000', recovery_rate: '71.4'});
const TABLE = {school: SCHOOL, academic_year: {label: '2026-2027'}, currency: 'CDF', items: [row('Septembre'), row('Octobre')], total: row('Total')};

async function a4(blob: Blob) {
  const pdf = await PDFDocument.load(await blob.arrayBuffer());
  const {width, height} = pdf.getPage(0).getSize();
  return [Math.round(width), Math.round(height)];
}
const sheet = async (blob: Blob) => strFromU8(unzipSync(new Uint8Array(await blob.arrayBuffer()))['xl/worksheets/sheet1.xml']);

describe('Recouvrement sans réseau : les PDF du responsable financier', () => {
  it('suivi mensuel : A4, nom de fichier lisible, année et devise', async () => {
    const pdf = await monthlyDocument('pdf', TABLE);
    expect(await a4(pdf)).toEqual([842, 595]);
    expect((pdf as File).name).toBe('suivi_mensuel_du_recouvrement.pdf');
    const xml = await sheet(await monthlyDocument('xlsx', TABLE));
    expect(xml).toContain('ÉCOLE FICTIVE');
    expect(xml).toContain('Année scolaire : 2026-2027 · Devise : CDF');
    expect(xml).toContain('TOTAL');
  });

  it('synthèse : dit quel frais et quelle période elle compte', async () => {
    const data = {...TABLE, title: 'Synthèse du recouvrement — école', scope: 'Frais : Minerval · Période : Octobre'};
    expect(await a4(await summaryDocument('pdf', 'school', data))).toEqual([842, 595]);
    const xml = await sheet(await summaryDocument('xlsx', 'school', data));
    expect(xml).toContain('Frais : Minerval · Période : Octobre');
    expect(xml).toContain('Section');
  });

  it('registre de classe : une colonne par mois, plus de 26 colonnes possibles', async () => {
    const columns = Array.from({length: 30}, (_, i) => ({key: `k${i}`, label: `M${i}`, parent: 'Minerval'}));
    const data = {school: SCHOOL, academic_year: {label: '2026-2027'}, class_label: '7A', columns,
      students: [{student_id: 's1', student_name: 'KABONGO Amani', matricule: 'R-1', enrolled_on: '2026-09-02', cells: {k0: {paid: '30000'}, k1: {status_label: 'Non concerné'}}}],
      footer: {by_student: {s1: '30000'}}};
    const pdf = await classRegisterDocument('pdf', data);
    expect(await a4(pdf)).toEqual([842, 595]);
    const xml = await sheet(await classRegisterDocument('xlsx', data));
    expect(xml).toContain('r="AH');                 // 34 columns: AA… exist, no broken cell reference
    expect(xml).toContain('02/09/2026');
    expect(xml).toContain('Non concerné');
  });

  it('montants en francs congolais', () => {
    expect(money('150000')).toBe('150 000 FC');
    expect(money('12.5', 'USD')).toBe('12,5 USD');
    expect(money(null)).toBe('');
  });
});
