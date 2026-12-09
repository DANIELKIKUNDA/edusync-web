import {describe, expect, it} from 'vitest';
import {dispositionName, namedBlob, pdfFileName} from '../src/document_io';
import {familyDirectoryDocument} from '../src/offline/student_exports';

// Owner, 2026-12-09: « pourquoi quand on télécharge le PDF son nom change ? on lui attribue un code ? »
describe('nom du PDF téléchargé',()=>{
  it('lit le nom donné par le serveur',()=>{
    expect(dispositionName('inline; filename="synthese_section_CDF.pdf"')).toBe('synthese_section_CDF.pdf');
    expect(dispositionName("attachment; filename*=UTF-8''r%C3%A9gistre.pdf")).toBe('régistre.pdf');
    expect(dispositionName(null)).toBeNull();
  });

  it('garde ce nom avec le document jusqu’au bouton « Télécharger »',async()=>{
    const r=new Response(new Blob(['%PDF-1.4'],{type:'application/pdf'}),{headers:{'Content-Disposition':'inline; filename="journal_caisse_2026-12-09.pdf"'}});
    const blob=await namedBlob(r);
    expect(pdfFileName(blob,'Journal de caisse')).toBe('journal_caisse_2026-12-09.pdf');
  });

  it('sans nom du serveur : le titre et la date, jamais un code',()=>{
    expect(pdfFileName(new Blob(['x']),'Synthèse par section',new Date(2026,11,9))).toBe('Synthese_par_section_2026-12-09.pdf');
  });

  it('les listes fabriquées sans réseau ont aussi un vrai nom',async()=>{
    const file=await familyDirectoryDocument('pdf','École test',[['F1','Famille','Parent','0990','Rue','1']]) as File;
    expect(file.name).toBe('repertoire_des_familles.pdf');
  });
});
