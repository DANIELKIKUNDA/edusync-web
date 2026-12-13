// Captures pour le propriétaire (13/12/2026 : « je peux voir les captures avant de continuer ») — joué seul, à la demande
// (workflow « Robot bulletins », grep « captures »). Chaque écran nouveau, sur téléphone, pour chaque rôle.
import {test, expect} from './fixtures';
import {mkdirSync} from 'node:fs';
import {join} from 'node:path';
import type {Page} from '@playwright/test';

const DIR = join(process.env.ROBOT_OUT || 'robot-bulletins', 'captures');
mkdirSync(DIR, {recursive: true});
const snap = async (page: Page, name: string) => { await page.waitForTimeout(2500); await page.screenshot({path: join(DIR, `${name}.png`), fullPage: true}); };
const go = async (page: Page, label: string) => {
  const nav = page.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: label});
  if (await nav.isVisible().catch(() => false)) return nav.click();
  await page.getByRole('button', {name: 'Tous les modules'}).click();
  await page.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: label, exact: true}).click();
};

test('captures — les nouveaux écrans, rôle par rôle', async ({phone}) => {
  test.skip(!process.env.ROBOT_CAPTURES, 'à la demande seulement (grep « captures »)');
  const admin = await phone('admin', 'captures-admin');
  await go(admin, 'Paramètres');
  await admin.getByText('Qui voit quoi', {exact: true}).locator('visible=true').first().click();
  await expect(admin.getByRole('region', {name: 'Modèles prêts'})).toBeVisible();
  await snap(admin, '1-parametres-qui-voit-quoi');
  await admin.getByRole('region', {name: 'Modèles prêts'}).getByRole('button', {name: /Collaboratif/}).click();
  await expect(admin.getByRole('region', {name: 'Modèles prêts'}).getByRole('button', {name: /Collaboratif/})).toContainText('Choisi');
  await snap(admin, '2-qui-voit-quoi-collaboratif-choisi');

  const titular = await phone('titulaire', 'captures-titulaire');
  await expect(titular.getByRole('region', {name: 'Ma classe'}).or(titular.getByRole('region', {name: 'Mes cours'})).first()).toBeVisible({timeout: 30_000});
  await snap(titular, '3-accueil-titulaire-mes-cours-ma-classe-paiements');
  const pay = titular.getByRole('region', {name: 'Paiements de mes classes'});
  if (await pay.isVisible().catch(() => false)) {
    const more = pay.getByRole('button', {name: /^Voir toutes les classes/});
    if (await more.isVisible().catch(() => false)) await more.click();
    await pay.getByRole('button').filter({hasText: '2e CG'}).first().click();
    await snap(titular, '4-paiements-de-la-classe-sans-montant');
  }

  // étape 4 : « une cote à la fois » — le guide, l'écran avec le grand pavé, le bilan
  await titular.keyboard.press('Escape');                    // close the class sheet opened above
  await new (await import('./pages/my_classes')).MyClassesPage(titular).open();
  await (await (await import('./pages/my_classes')).MyClassesPage.card(titular, '1re CG C')).locator('.pt-courses-go button').first().click();
  await expect(titular.getByText('Première fois ici ? 3 conseils')).toBeVisible({timeout: 20_000});
  await snap(titular, '7-une-cote-a-la-fois-guide');
  await titular.getByRole('button', {name: 'J’ai compris'}).click();
  const keys = titular.getByRole('group', {name: 'Clavier des cotes'});
  await keys.getByRole('button', {name: '1', exact: true}).click(); await keys.getByRole('button', {name: '4', exact: true}).click();
  await snap(titular, '8-une-cote-a-la-fois-pave');
  while (await keys.isVisible().catch(() => false)) await keys.getByRole('button', {name: /^Suivant/}).click();
  await snap(titular, '9-une-cote-a-la-fois-bilan');

  const discipline = await phone('discipline', 'captures-discipline');
  await expect(discipline.getByRole('region', {name: 'Conduite de la semaine'})).toBeVisible({timeout: 30_000});
  await snap(discipline, '5-accueil-directeur-de-discipline');

  const prefet = await phone('prefet', 'captures-prefet');
  await prefet.waitForTimeout(5000);
  await snap(prefet, '6-accueil-prefet-sans-finance');
});
