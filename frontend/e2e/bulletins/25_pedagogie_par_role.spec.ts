// Acheter la Pédagogie ne l'ouvre pas à tout le monde (propriétaire, 30/12/2026) : elle va d'office au préfet, aux directeurs et
// aux enseignants. Le promoteur et l'administrateur ne la voient pas, sauf si l'école le décide.
import {mkdirSync} from 'node:fs';
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality} from './fixtures';

const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/pedagogie-par-role`; mkdirSync(OUT, {recursive: true});
async function menu(page: Page) {
  await page.getByRole('button', {name: 'Tous les modules'}).click();
  const m = page.getByRole('dialog', {name: 'Menu EduSync'}); await expect(m).toBeVisible();
  return m;
}
async function noPedagogy(page: Page, who: string) {
  const bar = page.getByRole('navigation', {name: 'Navigation rapide'}); await expect(bar).toBeVisible({timeout: 30_000});
  for (const word of ['Présences', 'Cotes', 'Appel']) await expect(bar.getByRole('button', {name: word, exact: true}), `${who} : pas de « ${word} » en bas`).toHaveCount(0);
  const m = await menu(page);
  for (const word of ['Pédagogie', 'Présences', 'Cotes', 'Bulletins', 'Conduite']) await expect(m.getByRole('button', {name: word, exact: true}), `${who} : pas de « ${word} » au menu`).toHaveCount(0);
  return m;
}

test('pédagogie par rôle — ni le promoteur ni l’administrateur ne la voient d’office ; le préfet l’a', async ({phone}) => {
  const owner = await phone('sf_promoteur', 'pedagogie-promoteur');
  await test.step('le promoteur : pas de pédagogie, et ses cartes d’effectifs vont deux par deux', async () => {
    const m = await noPedagogy(owner, 'promoteur');
    await owner.screenshot({path: `${OUT}/01-menu-promoteur.png`});
    await m.getByRole('button', {name: 'Effectifs & dépôts', exact: true}).click();
    await expect(owner.locator('.fxKpis > button').first()).toContainText('Élèves actifs', {timeout: 30_000});
    await phoneQuality(owner, 'Effectifs du promoteur');
    await owner.screenshot({path: `${OUT}/02-effectifs.png`, fullPage: true});
  });
  await test.step('l’administrateur : pas de pédagogie ; son accueil dit quels comptes créer et y mène', async () => {
    const admin = await phone('sf_admin', 'pedagogie-admin');
    await noPedagogy(admin, 'administrateur');
    await admin.keyboard.press('Escape');
    await expect(admin.getByText('Comptes de la pédagogie')).toBeVisible({timeout: 30_000});
    await admin.screenshot({path: `${OUT}/03-accueil-admin.png`, fullPage: true}); await phoneQuality(admin, 'Accueil de l’administrateur');
    await admin.getByRole('button', {name: /Créer les comptes/}).or(admin.getByRole('button', {name: /Comptes de la pédagogie/})).first().click();
    await expect(admin.getByRole('heading', {name: /Accès/}).first()).toBeVisible({timeout: 30_000});
  });
  await test.step('le préfet : elle est là dès la première connexion', async () => {
    const prefet = await phone('prefet', 'pedagogie-prefet');
    await expect((await menu(prefet)).getByRole('button', {name: 'Pédagogie', exact: true})).toBeVisible();
  });
});
