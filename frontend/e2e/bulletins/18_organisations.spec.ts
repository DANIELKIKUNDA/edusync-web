// « Organisations » (propriétaire, 26/12/2026) — sur téléphone : la plateforme crée une coordination, lui rattache deux écoles et
// lui donne deux personnes ; chacune entre dans son espace ; l'école lit ce qui est vu d'elle ; détachée, elle disparaît.
import type {Browser, Page} from '@playwright/test';
import {test, expect, phoneQuality, school} from './fixtures';
import {PlatformPage} from './pages/platform';
import {mkdirSync} from 'node:fs';

const NAME = 'Coordination Robot'; const FAMILIES = 'ÉCOLE ROBOT DES FAMILLES'; const PARENTS = 'ÉCOLE ROBOT DES PARENTS'; const GROUP = 'ÉCOLE ROBOT DU GROUPE';
const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/organisations`; mkdirSync(OUT, {recursive: true});
const shot = (p: Page, name: string) => p.screenshot({path: `${OUT}/${name}.png`, fullPage: true});
const bar = (p: Page) => p.getByRole('navigation', {name: 'Navigation rapide'});
const fresh = async (browser: Browser, use: any) => (await browser.newContext({...use})).newPage();
async function open(p: Page, name: string) {
  await expect(bar(p)).toBeVisible({timeout: 60_000});
  const quick = bar(p).getByRole('button', {name, exact: true});
  if (await quick.isVisible().catch(() => false)) return quick.click();
  await p.getByRole('button', {name: 'Tous les modules'}).click();
  await p.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name, exact: true}).click();
}
async function login(p: Page, a: {email: string; password: string}) {
  await p.goto('/'); await p.getByPlaceholder('nom@ecole.cd').fill(a.email); await p.locator('input[type=password]').fill(a.password);
  await p.getByRole('button', {name: 'Se connecter'}).click();
}

test('organisations — création, écoles, personnes, espace, école prévenue, détachement', async ({browser, phone}, info) => {
  const use = info.project.use; const console_ = await fresh(browser, use); const platform = new PlatformPage(console_);
  await platform.signIn(school.accounts.pf_gestion);
  await test.step('créer la coordination', async () => {
    await open(console_, 'Organisations');
    await expect(console_.getByText('Aucune organisation pour le moment.')).toBeVisible();
    await phoneQuality(console_, 'Organisations');
    await console_.getByRole('button', {name: 'Nouvelle organisation'}).click();
    const box = console_.getByRole('dialog', {name: 'Nouvelle organisation'});
    await box.getByRole('button', {name: 'Créer l’organisation'}).click();
    await expect(box.getByText('Écrivez le nom de l’organisation.')).toBeVisible();
    await box.getByLabel('Nom *').fill(NAME); await box.getByRole('radio', {name: /Coordination/}).check();
    await shot(console_, '01-creation');
    await platform.confirmed(() => box.getByRole('button', {name: 'Créer l’organisation'}).click(), console_.getByRole('heading', {name: NAME}));
  });
  await test.step('l’argent ne peut pas être ouvert', async () => {
    await expect(console_.getByRole('checkbox', {name: /Argent/})).toBeDisabled();
    await expect(console_.getByText('Jamais visible pour ce type d’organisation')).toBeVisible();
  });
  for (const name of [FAMILIES, PARENTS, GROUP]) await test.step(`rattacher ${name}`, async () => {
    await console_.getByRole('button', {name: 'Rattacher une école'}).click();
    await console_.getByRole('searchbox', {name: 'Chercher une école'}).fill(name);
    await console_.getByRole('dialog').getByRole('button', {name: new RegExp(name)}).click();
    await platform.confirmed(() => console_.getByRole('dialog').getByRole('button', {name: 'Rattacher', exact: true}).click(), console_.locator('.or-item').filter({hasText: name}));
  });
  let temporary = '';
  await test.step('ajouter une personne nouvelle, puis une personne qui a déjà un compte', async () => {
    const add = async (full: string, email: string) => {
      await console_.getByRole('button', {name: 'Ajouter une personne'}).click();
      const box = console_.getByRole('dialog', {name: 'Ajouter une personne'});
      await box.getByLabel('Nom complet *').fill(full); await box.getByLabel('Adresse e-mail *').fill(email);
      await platform.confirmed(() => box.getByRole('button', {name: 'Ajouter', exact: true}).click(), console_.getByRole('dialog', {name: 'Personne ajoutée'}));
    };
    await add('Robot Coordination', 'robot-coordination@exemple.test');
    temporary = await console_.locator('.sc-secret-box code').innerText();
    await console_.getByRole('button', {name: 'Terminé'}).click();
    await add('Robot Promoteur', school.accounts.ag_promoteur.email);
    await expect(console_.getByText(/a déjà un compte EduSync/)).toBeVisible();
    await console_.getByRole('button', {name: 'Terminé'}).click();
    await expect(console_.getByText('Doit encore choisir son mot de passe')).toBeVisible();
    await expect(console_.locator('[data-sonner-toast]')).toHaveCount(0, {timeout: 30_000});     // the short messages are gone
    await shot(console_, '02-fiche'); await phoneQuality(console_, 'Fiche de l’organisation');
  });

  const boss = await fresh(browser, use);
  await test.step('la personne nouvelle choisit son mot de passe et voit ses écoles, sans argent', async () => {
    await login(boss, {email: 'robot-coordination@exemple.test', password: temporary});
    const mine = `Robot-${Date.now()}#7a`;
    await boss.locator('#pw-new').fill(mine); await boss.locator('#pw-confirm').fill(mine);
    await boss.getByRole('button', {name: 'Enregistrer et continuer'}).click();
    await expect(boss.getByRole('heading', {name: 'Filles et garçons'})).toBeVisible({timeout: 60_000});
    await expect(boss.locator('.of-tile').filter({hasText: 'Écoles'})).toContainText('3');
    await expect(boss.locator('.of-watch')).toContainText(GROUP); await expect(boss.locator('.of-watch')).toContainText('10 abandons (12,2 %)');
    await shot(boss, '07-accueil'); await phoneQuality(boss, 'Accueil de l’organisation');
    await boss.locator('.of-tile').filter({hasText: 'Classes'}).click();
    await expect(boss.getByRole('button', {name: 'Par niveau', exact: true})).toHaveAttribute('aria-pressed', 'true');
    const first = boss.locator('.of-lines > .of-line > button').first(); await first.click(); await expect(first).toHaveAttribute('aria-expanded', 'true');
    await shot(boss, '08-par-niveau'); await phoneQuality(boss, 'Synthèses par niveau');
    await boss.locator('.of-inner button').filter({hasText: GROUP}).click();
    await expect(boss.getByRole('heading', {name: /^Classes :/}).first()).toBeVisible();
    await shot(boss, '09-ecole'); await phoneQuality(boss, 'Une école de l’organisation');
    await boss.getByRole('button', {name: 'Imprimer'}).click();
    await expect(boss.getByText(/^Effectifs — /).first()).toBeVisible({timeout: 30_000}); await boss.waitForTimeout(1500); await shot(boss, '10-impression');
    await boss.keyboard.press('Escape'); await boss.reload();
    await open(boss, 'Mes écoles');
    await expect(boss.getByText(FAMILIES)).toBeVisible({timeout: 60_000}); await expect(boss.getByText(PARENTS)).toBeVisible();
    await phoneQuality(boss, 'Mes écoles'); await shot(boss, '03-mes-ecoles');
    await open(boss, 'Mon accès');
    await expect(boss.getByRole('listitem').filter({hasText: 'Argent'})).toContainText('Jamais visible');
    await shot(boss, '04-ce-que-je-vois');
    await boss.reload(); await open(boss, 'Mes écoles'); await expect(boss.getByText(FAMILIES)).toBeVisible({timeout: 60_000});     // the same space after a reload
  });

  const both = await fresh(browser, use);
  await test.step('la personne qui a une école et l’organisation passe de l’une à l’autre', async () => {
    await login(both, school.accounts.ag_promoteur);
    await expect(both.getByRole('heading', {name: 'Choisissez votre espace de travail'})).toBeVisible();
    await shot(both, '05-choix');
    await both.getByRole('button', {name: new RegExp(FAMILIES)}).click();
    await expect(bar(both)).toBeVisible({timeout: 60_000}); await both.waitForTimeout(3000);
    await bar(both).getByRole('button', {name: 'Moi'}).click();
    await both.getByText('Changer d’espace').locator('visible=true').first().click();
    await both.getByRole('button', {name: new RegExp(NAME)}).click();
    await expect(both.getByText('Espace ouvert : ' + NAME)).toBeVisible(); await open(both, 'Mes écoles'); await expect(both.getByText(PARENTS)).toBeVisible();
  });

  const admin = await phone('pa_admin', 'organisations-ecole');
  await test.step('l’école lit ce que son organisation voit', async () => {
    await open(admin, 'Paramètres');
    await admin.getByText('École & identité').locator('visible=true').first().click();
    await expect(admin.getByText(`Votre organisation : ${NAME}`)).toBeVisible();
    await admin.getByText(`Votre organisation : ${NAME}`).scrollIntoViewIfNeeded(); await admin.screenshot({path: `${OUT}/06-ecole.png`});
  });
  await test.step('détachée, l’école n’est plus vue par l’organisation', async () => {
    await console_.locator('.or-item').filter({hasText: PARENTS}).getByRole('button', {name: 'Détacher'}).click();
    const box = console_.getByRole('dialog', {name: 'Détacher l’école'});
    await box.getByLabel('Motif *').fill('Essai du robot : fin du rattachement');
    await platform.confirmed(() => box.getByRole('button', {name: 'Détacher'}).click(), console_.getByText('C’est fait'));
    await expect(console_.locator('.or-item').filter({hasText: PARENTS})).toHaveCount(0);
    await boss.reload(); await open(boss, 'Mes écoles'); await expect(boss.getByText(FAMILIES)).toBeVisible({timeout: 60_000}); await expect(boss.getByText(PARENTS)).toHaveCount(0);
    await admin.reload(); await expect(bar(admin)).toBeVisible({timeout: 60_000}); await open(admin, 'Paramètres');
    await admin.getByText('École & identité').locator('visible=true').first().click();
    await expect(admin.getByLabel(/Nom de l’école/)).toBeVisible(); await expect(admin.getByText(`Votre organisation : ${NAME}`)).toHaveCount(0);
  });
});
