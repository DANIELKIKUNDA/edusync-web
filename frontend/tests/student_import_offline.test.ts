import 'fake-indexeddb/auto';
import {expect,it} from 'vitest';
import {strToU8,zipSync} from 'fflate';
import {checkStudentWorkbook} from '../src/offline/import_workbook';
import {clearPlatformSnapshots,studentImportDraft} from '../src/offline/store';

it('refuse un fichier simplement renommé et accepte un classeur à vérifier',async()=>{
  const workbook=new Blob([zipSync({
    '[Content_Types].xml':strToU8('<Types/>'),
    'xl/workbook.xml':strToU8('<workbook/>'),
  })]);
  await expect(checkStudentWorkbook(workbook)).resolves.toBeUndefined();
  await expect(checkStudentWorkbook(new Blob(['Fichier texte']))).rejects.toThrow(/classeur Excel lisible/);
});

it('restaure le fichier d’import pour sa session uniquement et le supprime avec les copies locales',async()=>{
  const entry={file:new Blob(['classeur fictif']),name:'recette.xlsx',year:'annee-recette',at:Date.now()};
  await studentImportDraft('session-recette',entry);
  const read=await studentImportDraft('session-recette');
  expect(read).toMatchObject({name:entry.name,year:entry.year,at:entry.at});
  expect(await read?.file.text()).toBe('classeur fictif');
  expect(await studentImportDraft('autre-session')).toBeNull();
  await clearPlatformSnapshots();
  expect(await studentImportDraft('session-recette')).toBeNull();
});
