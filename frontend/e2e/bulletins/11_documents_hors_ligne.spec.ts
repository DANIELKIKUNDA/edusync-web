// Étape 3, partie 3 (11/12/2026, option A) — les documents sans réseau : le téléphone a gardé la copie des bulletins de
// sa classe ; le réseau coupé, le titulaire les imprime quand même (identiques à ceux du serveur, avec leur date).
import {test, expect, school} from './fixtures';
import {BulletinsPage} from './pages/bulletins';

test('sans réseau — le titulaire imprime les bulletins et la liste de proclamation de sa classe', async ({phone}) => {
  const page = await phone('titulaire', 'documents-hors-ligne');
  const b = new BulletinsPage(page);
  const cls = school.titulaire_proclaims[0];
  await b.openClass(cls);
  await page.waitForTimeout(40_000);                    // the background preparation, documents included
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
