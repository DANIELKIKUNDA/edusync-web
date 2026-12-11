// Étape 3, partie 3 (11/12/2026, option A) — les documents sans réseau : le téléphone a gardé la copie des bulletins de
// sa classe ; le réseau coupé, le titulaire les imprime quand même (identiques à ceux du serveur, avec leur date).
import {test, expect, school} from './fixtures';
import {BulletinsPage} from './pages/bulletins';

test('sans réseau — le titulaire imprime les bulletins et la liste de proclamation de sa classe', async ({phone}) => {
  const page = await phone('titulaire', 'documents-hors-ligne');
  const b = new BulletinsPage(page);
  const cls = school.titulaire_proclaims[0];
  const classId = school.classes[cls].id;
  // the copy of this class's bulletins is ready when the device has read it (the class just opened comes first)
  const ready = page.waitForResponse(r => r.url().includes('/pedagogy/documents/offline-copy') && r.url().includes('kind=bulletins')
    && r.url().includes(classId) && r.ok(), {timeout: 240_000});
  await b.openClass(cls);
  // the round started at login may already have copied it (then « at most every 2 hours » holds it back): forget that,
  // and start a new round with this class first
  await page.evaluate(() => localStorage.removeItem('edusync.pedagogy.docs'));
  await page.reload();
  await ready;
  await page.waitForTimeout(3_000)
  await page.context().setOffline(true);
  await b.openClass(cls);
  await test.step('réseau coupé : « Bulletins officiels de la classe »', async () => {
    await b.printBulletins(`${cls} bulletins sans réseau`);
    await expect(page.getByText(/^Copie du /).first()).toBeVisible();
  });
  await test.step('réseau coupé : « Liste de proclamation »', async () => {
    await b.printProclamationList(`${cls} liste de proclamation sans réseau`);
  });
  await page.context().setOffline(false);
});
