// « Il ne sait plus se connecter » (propriétaire, 27/12/2026) — sur téléphone : le Manager envoie un lien de mot de passe à un membre
// qui a déjà activé son compte ; « Mot de passe oublié » dit quoi faire quand rien n'arrive.
import {mkdirSync} from 'node:fs';
import {test, expect, phoneQuality, school} from './fixtures';
import {PlatformPage} from './pages/platform';

const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/mot-de-passe`; mkdirSync(OUT, {recursive: true});

test('plateforme — envoyer un lien de mot de passe à un membre', async ({browser}, info) => {
  const page = await (await browser.newContext({...info.project.use})).newPage(); const platform = new PlatformPage(page);
  await platform.signIn(school.accounts.pf_secours);
  await page.getByRole('button', {name: 'Tous les modules'}).click();
  await page.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: /quipe/}).click();
  await page.getByText('Robot Oubli').first().click();
  await expect(page.getByRole('heading', {name: 'Robot Oubli', level: 2})).toBeVisible();
  await page.screenshot({path: `${OUT}/01-fiche.png`});
  await phoneQuality(page, 'Fiche membre');
  await page.getByRole('button', {name: 'Envoyer un lien de mot de passe'}).click();
  const box = page.getByRole('dialog', {name: 'Envoyer un lien de mot de passe'});
  await box.getByLabel(/Motif/).fill('Mot de passe perdu');
  await page.screenshot({path: `${OUT}/02-lien.png`});
  await platform.confirmed(() => box.getByRole('button', {name: 'Envoyer le lien'}).click(), page.getByText('Lien envoyé par e-mail'));
});

test('connexion — mot de passe oublié : que faire si rien n’arrive', async ({browser}, info) => {
  const page = await (await browser.newContext({...info.project.use})).newPage();
  await page.goto('/'); await page.getByRole('button', {name: /Mot de passe oublié/}).click();
  await expect(page.getByText(/Demandez le lien à un Manager Système/)).toBeVisible();
  await page.getByPlaceholder('nom@ecole.cd').fill('robot-oubli@exemple.test');
  await page.getByRole('button', {name: 'Envoyer le lien'}).click();
  await expect(page.getByText(/Rien reçu après 5 minutes/)).toBeVisible();
  await page.screenshot({path: `${OUT}/03-oublie.png`});
});
