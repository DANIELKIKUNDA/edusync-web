import {describe, expect, it} from 'vitest';
import {strFromU8, unzipSync} from 'fflate';
import {PDFDocument} from 'pdf-lib';
import {studentDirectoryDocument} from '../src/offline/student_exports';

describe('exports locaux de l’annuaire',()=>{
  it('conserve les accents et le matricule comme texte dans un vrai classeur Excel',async()=>{
    const doc=await studentDirectoryDocument('xlsx','École test & association',[
      {matricule:'000041',last_name:'Élève <recette>',first_name:'Fictif',family_name:'=TEST()'},
    ]);
    const workbook=unzipSync(new Uint8Array(await doc.arrayBuffer()));
    const xml=strFromU8(workbook['xl/worksheets/sheet1.xml']);
    expect(xml).toContain('École test &amp; association');
    expect(xml).toContain('Élève &lt;recette&gt; Fictif');
    expect(xml).toContain('000041');
    expect(xml).toContain('=TEST()');
    expect(xml).not.toContain('<f>');
  });

  it('crée plusieurs pages et tolère les valeurs hors du jeu de caractères PDF',async()=>{
    const rows=Array.from({length:125},(_,i)=>({matricule:String(i),last_name:'Élève fictif',first_name:'文',class_label:'1re secondaire'}));
    const doc=await studentDirectoryDocument('pdf','École de recette',rows);
    const pdf=await PDFDocument.load(await doc.arrayBuffer());
    expect(pdf.getPageCount()).toBeGreaterThan(1);
  });
});
