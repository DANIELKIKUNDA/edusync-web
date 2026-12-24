// « Présences », étape 1 — l'appel (propriétaire, 24/12/2026), sur téléphone : l'école choisit ses jours ; le titulaire touche
// seulement les absents et les retards, aussi sans internet ; la direction lit les noms, les taux et le registre du mois.
import {join} from 'node:path';
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality} from './fixtures';
import {PedagogyPage} from './pages/pedagogy';

const shot = (page: Page, name: string) => page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', `presences-${name}.png`), fullPage: true});
const view = (page: Page, name: string) => page.getByRole('group', {name: 'Présences'}).getByRole('button', {name}).click();
const line = (page: Page, cls: string) => page.locator('.at-classes > li').filter({hasText: cls});

/** The robot runs any day of the year: on a Sunday or a public holiday it works on the last day of class. */
async function dayOfClass(page: Page) {
  for (let i = 0; i < 5; i++) {
    await expect(page.locator('.at-classes, .at-closed').first()).toBeVisible({timeout: 60_000});
    if (await page.locator('.at-classes').isVisible()) return;
    const before = await page.locator('.at-step b').innerText();
    await page.getByRole('button', {name: 'Jour précédent'}).click();
    await expect(page.locator('.at-step b')).not.toHaveText(before);
  }
}

test('présences — jours d\'école, appel avec et sans internet, correction, absents, registre', async ({phone}) => {
  const boss = await phone('pr_etudes', 'presences-etudes');
  await test.step('le directeur des études choisit les jours : lundi-samedi, deux appels au primaire, jours fériés, congé de Noël', async () => {
    await new PedagogyPage(boss).tab('Présences');
    await view(boss, 'Jours d’école');
    await boss.getByRole('radio', {name: 'Du lundi au samedi'}).click();
    await expect(boss.getByRole('radio', {name: 'Du lundi au samedi'})).toBeChecked({timeout: 30_000});
    await boss.getByRole('radiogroup', {name: 'Appels par jour — Primaire'}).getByRole('radio', {name: 'Entrée et sortie'}).click();
    await expect(boss.getByRole('radiogroup', {name: 'Appels par jour — Primaire'}).getByRole('radio', {name: 'Entrée et sortie'})).toBeChecked({timeout: 30_000});
    await boss.getByRole('button', {name: 'Ajouter un congé'}).click();
    const sheet = boss.getByRole('dialog', {name: 'Ajouter un congé'});
    await sheet.getByRole('button', {name: 'Congé de Noël'}).click();
    await expect(sheet.getByLabel('Premier jour')).toHaveValue('2026-12-22'); await expect(sheet.getByLabel('Dernier jour')).toHaveValue('2027-01-09');
    await shot(boss, '1-conge');
    await sheet.getByRole('button', {name: 'Enregistrer'}).click();
    await expect(sheet).toBeHidden({timeout: 30_000});
    await expect(boss.locator('.at-off')).toContainText('Congé de Noël');
    await boss.getByRole('button', {name: 'Retirer Congé de Noël'}).click();          // the robot must be able to work in December
    await expect(boss.getByRole('button', {name: 'Retirer Congé de Noël'})).toHaveCount(0, {timeout: 30_000});
    await boss.getByRole('button', {name: 'Ajouter les jours fériés'}).click();
    await expect(boss.locator('.at-off')).toContainText('Fête du travail', {timeout: 30_000});
    await phoneQuality(boss, 'Jours d’école'); await shot(boss, '2-jours');
  });

  const page = await phone('pr_titulaire', 'presences-titulaire');
  await test.step('le titulaire voit ses deux classes et fait l\'appel de la 4e : 1 absent, 1 retard', async () => {
    await new PedagogyPage(page).tab('Présences');
    await dayOfClass(page);
    await expect(page.locator('.at-classes > li')).toHaveCount(2);                    // not the class of somebody else
    await phoneQuality(page, 'Appels du jour'); await shot(page, '3-classes');
    await line(page, '4e CG').getByRole('button', {name: /Faire l’appel/}).click();
    await page.getByRole('group', {name: /KABAMBA/}).getByRole('button', {name: 'Absent'}).click();
    await page.getByRole('group', {name: /LUKUSA/}).getByRole('button', {name: 'Retard'}).click();
    await expect(page.locator('.at-bar')).toContainText('4 présents, dont 1 en retard · 1 absent');
    await phoneQuality(page, 'Appel d’une classe'); await shot(page, '4-appel');
    await page.getByRole('button', {name: 'Appel terminé'}).click();
    await expect(line(page, '4e CG')).toContainText('1 absent, 1 en retard', {timeout: 30_000});
  });
  await test.step('l\'absent arrive : corrigé en deux touches', async () => {
    await line(page, '4e CG').getByRole('button', {name: /Voir l’appel/}).click();
    await page.getByRole('button', {name: /Corriger KABAMBA/}).click();
    await page.getByRole('dialog').getByRole('button', {name: 'Il est arrivé en retard'}).click();
    await expect(page.getByRole('button', {name: /Corriger KABAMBA/})).toHaveText('En retard', {timeout: 30_000});
    await shot(page, '5-corrige');
    await page.getByRole('button', {name: /Toutes les classes/}).click();
  });
  await test.step('sans internet : l\'appel de la 1re A est gardé sur le téléphone, puis envoyé', async () => {
    const entry = line(page, '1re A').getByRole('button', {name: /Faire l’appel \(entrée\)/});
    await entry.click(); await expect(page.locator('.at-pupils > li')).toHaveCount(5, {timeout: 30_000});
    await page.getByRole('button', {name: /Toutes les classes/}).click();
    await expect(entry).toBeVisible({timeout: 30_000}); await page.waitForTimeout(1_500);
    await page.context().setOffline(true);
    await entry.click();
    await page.getByRole('group', {name: /MUTOMBO/}).getByRole('button', {name: 'Absent'}).click({timeout: 30_000});
    await page.getByRole('button', {name: 'Appel terminé'}).click();
    await expect(line(page, '1re A')).toContainText('1 absent · gardé sur ce téléphone', {timeout: 30_000});
    await shot(page, '6-sans-internet');
    await page.context().setOffline(false);
    await expect(line(page, '1re A')).not.toContainText('gardé sur ce téléphone', {timeout: 90_000});
    await expect(line(page, '1re A')).toContainText('1 absent');
  });
  await test.step('le directeur des études suit sa section, le secondaire', async () => {
    await view(boss, 'Appel'); await dayOfClass(boss);
    await expect(boss.locator('.at-classes > li')).toHaveCount(1); await expect(line(boss, '4e CG')).toContainText('2 en retard', {timeout: 60_000});
  });
  const office = await phone('pr_admin', 'presences-direction');
  await test.step('la direction : appels faits, absents et retards par nom, registre et moyennes', async () => {
    await new PedagogyPage(office).tab('Présences'); await dayOfClass(office);
    await expect(office.getByLabel('Résumé du jour')).toContainText('2/5', {timeout: 60_000});             // the two classes of the primaire call twice
    await shot(office, '7-direction');
    await view(office, 'Absents et retards'); await office.getByRole('button', {name: 'La semaine'}).click();
    const report = office.locator('.at-report');
    const found = async () => (await report.innerText().catch(() => '')).includes('MUTOMBO');
    await expect.poll(found, {timeout: 15_000}).toBe(true).catch(() => office.getByRole('button', {name: 'Semaine précédente'}).click());   // robot on a Sunday or a holiday Monday
    await expect(report).toContainText('MUTOMBO', {timeout: 30_000}); await expect(report).toContainText(/KABAMBA[\s\S]*en retard/);
    await phoneQuality(office, 'Absents et retards'); await shot(office, '8-semaine');
    await view(office, 'Registre du mois');
    await office.getByLabel('Classe').selectOption({label: '4e CG'});
    await expect(office.getByLabel('Moyennes')).toContainText('moyenne du mois', {timeout: 30_000});
    await expect(office.getByRole('region', {name: 'Moyenne de chaque mois'})).toContainText('Moyenne générale', {timeout: 30_000});
    await phoneQuality(office, 'Registre du mois'); await shot(office, '9-registre');
  });
  await test.step('l\'accueil dit où en est l\'appel', async () => {
    await office.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: 'Accueil', exact: true}).click();
    await expect(office.getByRole('heading', {level: 2})).toBeVisible({timeout: 30_000}); await office.waitForTimeout(2_500);
    await phoneQuality(office, 'Accueil avec l’appel du jour'); await shot(office, '10-accueil');
  });
});
