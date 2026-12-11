// « Reprise en cours d'année » (propriétaire, 11/12/2026, maquette validée) — une école commence EduSync après quelques
// périodes : le titulaire recopie les bulletins papier élève par élève, sur son téléphone.
import {test, expect, school, phoneQuality} from './fixtures';
import {BulletinsPage} from './pages/bulletins';
import {ReprisePage} from './pages/reprise';

test('reprise en cours d\'année — le titulaire recopie les bulletins papier, élève par élève', async ({phone}) => {
  const page = await phone('titulaire', 'reprise');
  const b = new BulletinsPage(page);
  await b.openClass(school.reprise.class);
  const r = new ReprisePage(page);
  await test.step('l\'assistant propose « Recopier les bulletins papier » ; les périodes passées sont déjà cochées', async () => {
    await r.start();
    await phoneQuality(page, 'Reprise — bulletin d\'un élève');
  });
  await test.step('1er élève : trois cotes lues sur la ligne du bulletin, Entrée après chacune', async () => {
    await r.typeCells(['6', '7', '5']);
    await r.nextPupil();
  });
  await test.step('2e élève : une cote et un absent (« a »)', async () => {
    await r.typeCells(['8', 'a']);
  });
  await test.step('terminer : le bilan, puis les résultats de la classe', async () => {
    await r.finish();
    await expect(b.printButton).toBeVisible();
  });
});
