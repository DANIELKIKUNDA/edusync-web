// « Modules à la carte » (propriétaire, 23/12/2026) — une école qui a pris la Pédagogie sans la Finance.
// Sur téléphone, personne n'y voit d'argent : ni menu, ni carte, ni bouton ; un élève s'y inscrit sans parler de frais.
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality} from './fixtures';

const MONEY = /\b(frais|caisse|encaiss\w*|paiements?|payer|payé\w*|impayés?|recouvrement|tarifs?|arriérés?|finances?)\b/i;
async function noMoney(page: Page, where: string) {
  const text = await page.locator('body').innerText();
  expect.soft(text.split('\n').filter(l => MONEY.test(l)), `${where} : aucun mot d'argent`).toEqual([]);
}
async function openModule(page: Page, name: string) {
  const quick = page.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name, exact: true});
  // the bar says « Élèves », the menu « Élèves & inscriptions »: wait for the bar before looking elsewhere
  if (await quick.waitFor({timeout: 10_000}).then(() => true, () => false)) { await quick.click(); return; }
  await page.getByRole('button', {name: 'Tous les modules'}).click();
  await page.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name, exact: true}).click();
}

async function fillEnrollment(desk: Page, name: string) {
  await openModule(desk, 'Élèves');
  await desk.getByRole('tab', {name: /^Inscri/}).or(desk.getByRole('button', {name: /^Inscri/})).locator('visible=true').first().click();
  await desk.getByRole('button', {name: /Nouvelle inscription/}).locator('visible=true').first().click();
  await desk.getByRole('button', {name: /Créer un nouveau foyer/}).click();
  await desk.getByLabel('Nom complet').fill(`Parent ${name}`);
  await desk.getByRole('button', {name: 'Continuer'}).click();
  await desk.getByLabel(/^Nom \*/).fill(name); await desk.getByLabel(/^Postnom \*/).fill('ROBOT'); await desk.getByLabel(/^Prénom \*/).fill('Amani');
  await desk.getByRole('radio', {name: /Féminin|Fille/}).or(desk.getByRole('button', {name: /Féminin|Fille/})).first().click();
  const cls = desk.locator('.enr-class');
  if (await cls.locator('select').count()) await cls.locator('select').first().selectOption({label: '1re A'});
  else { await cls.getByRole('button').or(cls.getByRole('combobox')).first().click(); await desk.getByText('1re A', {exact: true}).locator('visible=true').last().click(); }
  await desk.getByRole('button', {name: 'Continuer'}).click();
}

test('modules à la carte — école sans Finance : aucun argent à l\'écran, inscription sans frais', async ({phone}) => {
  const owner = await phone('sf_promoteur', 'sans-finance-promoteur');
  await test.step('le promoteur : accueil et menu sans argent', async () => {
    await owner.waitForTimeout(2500);
    await noMoney(owner, 'accueil du promoteur');
    await phoneQuality(owner, 'Accueil sans Finance');
    await owner.getByRole('button', {name: 'Tous les modules'}).click();
    await expect(owner.getByRole('dialog', {name: 'Menu EduSync'})).toBeVisible();
    await noMoney(owner, 'menu du promoteur');
  });

  const desk = await phone('sf_inscrit', 'sans-finance-inscription');
  await test.step('inscrire un élève : foyer, enfant, vérification — aucun frais demandé', async () => {
    await noMoney(desk, 'accueil de la personne qui inscrit');
    await fillEnrollment(desk, 'SANSFRAIS');
    const go = desk.getByRole('button', {name: /^Valider 1 inscription/});
    await expect(go).toBeEnabled({timeout: 30_000});
    await noMoney(desk, 'vérification avant l\'inscription');
    await phoneQuality(desk, 'Inscription sans frais');
    await go.click();
    await expect(desk.getByText(/est inscrit/).first()).toBeVisible({timeout: 30_000});
  });
  await test.step('la fiche de l\'élève : pas d\'onglet « Frais »', async () => {
    await desk.getByRole('tab', {name: /Annuaire/}).or(desk.getByRole('button', {name: /Annuaire/})).locator('visible=true').first().click();
    await desk.locator('button.kp-row').filter({hasText: 'SANSFRAIS'}).first().click();                  // the line, not the green message that also says the name
    const sheet = desk.getByRole('dialog').filter({hasText: 'SANSFRAIS'});
    await expect(sheet.getByText('Historique').first()).toBeVisible();
    await noMoney(desk, 'fiche de l\'élève');
    await desk.keyboard.press('Escape');
  });
  await test.step('sans internet : l\'accueil et l\'inscription ne parlent toujours pas d\'argent', async () => {
    await desk.context().setOffline(true);
    await desk.reload(); await desk.waitForTimeout(3000);
    await noMoney(desk, 'accueil hors connexion');
    await fillEnrollment(desk, 'HORSLIGNE');
    const go = desk.getByRole('button', {name: /^Valider 1 inscription/});
    await expect(go).toBeEnabled({timeout: 30_000});
    await noMoney(desk, 'vérification hors connexion');
    await go.click();
    await expect(desk.getByText(/enregistrée sur cet appareil/).first()).toBeVisible({timeout: 30_000});
    await noMoney(desk, 'inscription gardée sur l\'appareil');
    await desk.context().setOffline(false);
  });

  const admin = await phone('sf_admin', 'sans-finance-admin');
  await test.step('Paramètres : aucune rubrique de frais, de tarifs ou de paiement', async () => {
    await openModule(admin, 'Paramètres');
    await expect(admin.getByText('Structure & classes').locator('visible=true').first()).toBeVisible();
    await noMoney(admin, 'Paramètres');
  });
});
