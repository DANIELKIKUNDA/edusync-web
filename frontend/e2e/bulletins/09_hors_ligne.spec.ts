// Étape 3 (11/12/2026, « tout le module 100 % hors ligne ») — partie 1 : le téléphone a préparé ses copies avec le réseau ;
// le réseau coupé, les écrans de la Pédagogie s'ouvrent quand même : classes, résultats, ce qui manque, conduite.
import {test, expect, school} from './fixtures';
import {BulletinsPage} from './pages/bulletins';
import {ConductPage} from './pages/conduct';

test('sans réseau — le titulaire ouvre sa classe, ses résultats et la conduite', async ({phone}) => {
  const page = await phone('titulaire', 'hors-ligne-titulaire');
  const b = new BulletinsPage(page);
  await test.step('avec le réseau : on ouvre la classe une fois, le téléphone garde ses copies', async () => {
    await b.openClass(school.titulaire_proclaims[0]);
    await page.waitForTimeout(25_000);                  // the background preparation of the Pédagogie copies
  });
  await page.context().setOffline(true);
  await test.step('réseau coupé : la classe et ses résultats s\'ouvrent', async () => {
    await b.openClass(school.titulaire_proclaims[0]);
    await expect(page.locator('.pgb-stats')).toBeVisible();
  });
  await test.step('réseau coupé : la conduite de la classe s\'ouvre', async () => {
    await new ConductPage(page).open(school.marks.class);
  });
  await page.context().setOffline(false);
});

test('sans réseau — le préfet ouvre une classe du secondaire et ses résultats', async ({phone}) => {
  const page = await phone('prefet', 'hors-ligne-prefet');
  const b = new BulletinsPage(page);
  await page.waitForTimeout(25_000);
  await page.context().setOffline(true);
  await b.openClass(school.prefet_classes[0]);
  await expect(page.locator('.pgb-stats')).toBeVisible();
  await page.context().setOffline(false);
});
