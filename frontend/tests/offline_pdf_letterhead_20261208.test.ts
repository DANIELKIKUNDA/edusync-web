import {describe, expect, it} from 'vitest';
import {PDFDocument} from 'pdf-lib';
import {familyDirectoryDocument, fullWidths, printedAt, schoolContactLines} from '../src/offline/student_exports';

// Owner, 2026-12-08: the lists printed without network carry the same letterhead as the server PDFs (fictitious school).
const SCHOOL={name:'ÉCOLE FICTIVE',address:"Av. Banc d'essai 1",city:'Ville Test',province:'Province Test',phone:'+243 990 000 000',email:'ecole@exemple.test',motto:'Travail'};

describe('PDF hors ligne : identité de l’école et page A4',()=>{
  it('écrit l’adresse puis le téléphone et l’e-mail, comme le registre de classe',()=>{
    expect(schoolContactLines(SCHOOL)).toEqual(["Av. Banc d'essai 1 - Ville Test - Province Test",'Tél. : +243 990 000 000 | E-mail : ecole@exemple.test']);
    expect(schoolContactLines({name:'X'})).toEqual([]);
  });

  it('étire les colonnes sur toute la largeur utile de la page paysage',()=>{
    const widths=fullWidths([93,145,153,100,185,98]);
    expect(widths.reduce((a,b)=>a+b,0)).toBeCloseTo(841.89-48,3);
  });

  it('date d’impression au format JJ/MM/AAAA à HH:MM',()=>{
    expect(printedAt(new Date(2026,11,8,9,5))).toBe('08/12/2026 à 09:05');
  });

  it('produit un A4 paysage avec l’identité complète ou le seul nom',async()=>{
    for(const school of [SCHOOL,'École seule']){
      const blob=await familyDirectoryDocument('pdf',school,[['F1','Famille test','Parent','0990','Rue 1','2']]);
      const pdf=await PDFDocument.load(await blob.arrayBuffer());
      const {width,height}=pdf.getPage(0).getSize();
      expect([Math.round(width),Math.round(height)]).toEqual([842,595]);
    }
  });
});
