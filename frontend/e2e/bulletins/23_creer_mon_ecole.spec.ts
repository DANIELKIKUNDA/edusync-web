// « Créer mon école » (propriétaire, 28/12/2026) — sur téléphone : une personne sans compte demande son école ; la plateforme
// accepte, l'invitation part et la fiche de l'école existe. Une autre demande est refusée avec un motif.
import type {Browser, Page} from '@playwright/test';
import {mkdirSync} from 'node:fs';
import {test, expect, phoneQuality, school} from './fixtures';
import {PlatformPage} from './pages/platform';

test.describe.configure({mode: 'serial'});
const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/creer-mon-ecole`; mkdirSync(OUT, {recursive: true});
const shot = (p: Page, name: string) => p.screenshot({path: `${OUT}/${name}.png`, fullPage: true});
const fresh = async (browser: Browser, use: any) => (await browser.newContext({...use})).newPage();
const RUN = Date.now().toString(36); const GOOD = `Complexe Espoir ${RUN}`; const BAD = `École Inconnue ${RUN}`; const EMAIL = `aline-${RUN}@exemple.test`;

async function ask(p: Page, name: string, email: string, look = false) {
  await p.goto('/creer-mon-ecole');
  await expect(p.getByRole('heading', {name: 'Parlez-nous de votre école'})).toBeVisible();
  if (look) {
    await p.getByRole('button', {name: 'Continuer'}).click();
    await expect(p.getByText('Écrivez le nom de l’école.')).toBeVisible();
    await shot(p, '01-ecole'); await phoneQuality(p, 'Créer mon école, étape 1');
  }
  await p.getByLabel('Nom de l’école').fill(name); await p.getByLabel('Province').selectOption('Haut-Katanga'); await p.getByLabel('Ville').fill('Lubumbashi');
  await p.getByRole('button', {name: 'Continuer'}).click();
  await expect(p.getByRole('heading', {name: 'Qui êtes-vous ?'})).toBeVisible();
  if (look) { await shot(p, '02-vous'); await phoneQuality(p, 'Créer mon école, étape 2'); }
  await p.getByLabel('Votre nom complet').fill('Aline Mbuyi'); await p.getByLabel('Votre téléphone').fill('081 234 56 78'); await p.getByLabel('Votre e-mail').fill(email);
  await p.getByRole('button', {name: 'Continuer'}).click();
  if (look) {
    await expect(p.getByText('30 $ par mois')).toBeVisible();
    await p.getByRole('checkbox', {name: /Pédagogie/}).check(); await expect(p.getByText('50 $ par mois')).toBeVisible();
    await shot(p, '03-formule'); await phoneQuality(p, 'Créer mon école, étape 3');
  }
  await p.getByRole('button', {name: 'Envoyer', exact: true}).click();
  await expect(p.getByRole('heading', {name: 'Demande envoyée'})).toBeVisible();
  await expect(p.getByText(/^DEM-\d{6}$/)).toBeVisible();
  if (look) { await shot(p, '04-envoyee'); await phoneQuality(p, 'Demande envoyée'); }
  await expect(p.getByRole('link', {name: 'Terminer'})).toBeVisible();
  await p.getByRole('button', {name: 'Demander une autre école'}).click();
  await expect(p.getByLabel('Nom de l’école')).toHaveValue('');
}

test('créer mon école — demander, accepter, refuser', async ({browser}, info) => {
  test.setTimeout(240_000);
  const use = info.project.use; const visitor = await fresh(browser, use);
  await test.step('une personne sans compte demande son école', () => ask(visitor, GOOD, EMAIL, true));
  await test.step('la formule touchée sur le site public est déjà choisie', async () => {
    await visitor.goto('/creer-mon-ecole?formule=PR'); await visitor.getByLabel('Nom de l’école').fill('École Essai'); await visitor.getByLabel('Province').selectOption('Lualaba');
    await visitor.getByLabel('Ville').fill('Kolwezi'); await visitor.getByRole('button', {name: 'Continuer'}).click();
    await visitor.getByLabel('Votre nom complet').fill('Aline Mbuyi'); await visitor.getByLabel('Votre téléphone').fill('081 234 56 78'); await visitor.getByLabel('Votre e-mail').fill(EMAIL);
    await visitor.getByRole('button', {name: 'Continuer'}).click(); await expect(visitor.getByText('Pédagogie + Portail parents')).toBeVisible(); await expect(visitor.getByText('45 $ par mois')).toBeVisible();
  });
  await test.step('une autre demande', () => ask(visitor, BAD, `inconnu-${RUN}@exemple.test`));

  const desk = await fresh(browser, {...use, permissions: ['notifications']});
  // The person says yes to the phone's question. The windowless Chromium of the CI may answer « denied » by itself, whatever is granted: its own answer goes to the journal.
  await desk.addInitScript(() => {
    (window as any).phoneSaid = `${Notification.permission}, PushManager ${'PushManager' in window}`;
    Object.defineProperty(Notification, 'permission', {configurable: true, get: () => 'granted'});
    Notification.requestPermission = async () => 'granted';
  });
  const platform = new PlatformPage(desk);
  await platform.signIn(school.accounts.pf_ecoles);
  await desk.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: 'Écoles', exact: true}).click();
  await expect(desk.getByRole('button', {name: /écoles demandent à ouvrir/})).toBeVisible();
  await shot(desk, '05-avis'); await desk.getByRole('button', {name: /écoles demandent à ouvrir/}).click();
  const card = (name: string) => desk.getByRole('listitem', {name});
  await expect(card(GOOD).getByText('Finance + Pédagogie')).toBeVisible();
  await shot(desk, '06-demandes'); await phoneQuality(desk, 'Demandes d’écoles');
  await test.step('le manager active l’alerte sur son téléphone', async () => {
    console.log(`notifications, answer of this browser: ${await desk.evaluate(() => (window as any).phoneSaid)}`);
    await desk.getByRole('button', {name: 'Activer l’alerte'}).click();
    await expect(desk.getByText('Ce téléphone sonnera à chaque nouvelle demande.')).toBeVisible();
    await expect(desk.getByRole('button', {name: 'Activer l’alerte'})).toHaveCount(0);
  });
  await test.step('accepter', async () => {
    await card(GOOD).getByRole('button', {name: 'Accepter'}).click();
    await shot(desk, '07-accepter');
    await platform.confirmed(() => desk.getByRole('button', {name: 'Oui, ouvrir l’école'}).click(), desk.getByRole('dialog', {name: 'École ouverte'}));
    await expect(desk.getByText('Un e-mail part vers')).toContainText(EMAIL);       // the robot's e-mail is simulated: the entry itself is proven in school_openings_postgres_integration.py
    await shot(desk, '08-ouverte');
    await desk.getByRole('button', {name: 'Terminé'}).click();
    await expect(card(GOOD)).toHaveCount(0);
  });
  await test.step('l’alerte du téléphone mène aux demandes', async () => {
    await desk.goto('/?demandes=1');
    await expect(desk.getByRole('heading', {name: 'Demandes d’écoles'})).toBeVisible({timeout: 30_000});
    await expect(card(BAD)).toBeVisible();
    await shot(desk, '08b-depuis-l-alerte');
  });
  await test.step('refuser, avec un motif', async () => {
    await card(BAD).getByRole('button', {name: 'Refuser'}).click();
    const box = desk.getByRole('dialog', {name: 'Refuser cette demande'});
    await box.getByRole('button', {name: 'Refuser la demande'}).click();
    await expect(box.getByText('Écrivez le motif (5 caractères au moins).')).toBeVisible();
    await box.getByLabel('Motif *').fill('Numéro injoignable'); await shot(desk, '08c-refuser');
    await platform.confirmed(() => box.getByRole('button', {name: 'Refuser la demande'}).click(), desk.getByText('Aucune demande à traiter.'));
    await desk.getByRole('button', {name: 'Refusées'}).click();
    await expect(card(BAD).getByText(/Numéro injoignable/)).toBeVisible();
  });
  await test.step('la fiche de l’école acceptée s’ouvre', async () => {
    await desk.getByRole('button', {name: 'Acceptées'}).click();
    await card(GOOD).getByRole('button', {name: 'Ouvrir la fiche de l’école'}).click();
    await expect(desk.getByRole('heading', {name: GOOD, exact: true, level: 2})).toBeVisible();
    await expect(desk.getByText(EMAIL).first()).toBeVisible();
    await shot(desk, '09-fiche');
  });
  await test.step('ses 30 jours gratuits sont comptés', async () => {
    await desk.getByRole('button', {name: 'Tous les modules'}).click();
    await desk.getByRole('dialog', {name: /Menu/}).getByRole('button', {name: 'Abonnements', exact: true}).click();
    await desk.getByRole('tab', {name: /^Essais/}).click();
    await expect(card(GOOD).getByText('Encore 30 jours gratuits')).toBeVisible();
    await expect(card(GOOD).getByText('50 $ par mois')).toBeVisible();
    await shot(desk, '10-essais'); await phoneQuality(desk, 'Essais gratuits');
  });
});
