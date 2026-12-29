// « Portail parents » (propriétaire, 25/12/2026) : l'école imprime les codes ; la mère entre avec le papier, voit ses deux
// enfants et eux seuls ; l'école retient les résultats tant qu'un mois est dû ; tout reste lisible sans internet.
import {join} from 'node:path';
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality} from './fixtures';
import {MyClassesPage} from './pages/my_classes';

const shot = (page: Page, name: string) => page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', `parents-${name}.png`), fullPage: true});
const menu = (page: Page, name: string) => page.getByRole('navigation', {name: 'Menu'}).getByRole('button', {name}).click();
const openPortal = async (page: Page) => {
  await page.getByRole('button', {name: 'Tous les modules'}).click();
  await page.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: 'Portail parents', exact: true}).click();
};
const PASSWORD = `essai-${Math.random().toString(36).slice(2, 12)}`;

test('portail parents — codes imprimés, entrée, deux enfants, paiements, résultats, présences, sans internet', async ({phone, browser}, info) => {
  const desk = await phone('pa_admin', 'parents-ecole');
  let paper: {phone: string; code: string} = {phone: '', code: ''};
  await test.step('l’école ouvre la classe : le parent sans code est déjà choisi, celui sans téléphone est signalé', async () => {
    await openPortal(desk);
    await expect(desk.getByRole('heading', {name: 'Portail parents', level: 2})).toBeVisible({timeout: 60_000});
    await phoneQuality(desk, 'Portail parents'); await shot(desk, '1-classes');
    await desk.getByRole('button', {name: /1re CG/}).click();
    await expect(desk.locator('.ps-pupils > li')).toHaveCount(3);
    await expect(desk.locator('.ps-pupils > li').filter({hasText: 'NGALULA'})).toContainText('Téléphone manquant');
    await phoneQuality(desk, 'Parents d’une classe'); await shot(desk, '2-classe');
    const answered = desk.waitForResponse(r => r.url().endsWith('/codes') && r.request().method() === 'POST');
    await desk.getByRole('button', {name: 'Imprimer les codes de 2 élèves'}).click();
    const {papers} = await (await answered).json();
    paper = papers.find((p: {guardian: string}) => p.guardian === 'Maman KALENGA');
    expect(paper.phone).toBe('+243990000201');
  });

  const ctx = await browser.newContext({...info.project.use, permissions: ['notifications']});
  await ctx.addInitScript(() => {                                                       // the parent says yes; the windowless Chromium of the CI says no by itself
    Object.defineProperty(Notification, 'permission', {configurable: true, get: () => 'granted'});
    Notification.requestPermission = async () => 'granted';
  });
  const mum = await ctx.newPage();
  const broken: string[] = []; mum.on('pageerror', e => broken.push(String(e)));
  await test.step('la mère scanne le papier : téléphone et code remplis, il reste le mot de passe', async () => {
    await mum.goto(`/parents#${paper.phone.replace('+', '')}-${paper.code.replace(/\s/g, '')}`);
    await expect(mum.getByLabel('Votre téléphone')).toHaveValue('+243990000201', {timeout: 60_000});
    expect(mum.url(), 'le code quitte l’adresse').not.toContain('#');
    await phoneQuality(mum, 'Première entrée'); await shot(mum, '3-entree');
    await mum.getByLabel('Choisissez un mot de passe').fill(PASSWORD);
    await mum.getByRole('button', {name: 'Entrer', exact: true}).click();
    await expect(mum.getByRole('heading', {name: 'Comment va Moïse ?'})).toBeVisible({timeout: 60_000});
    await expect(mum.getByRole('group', {name: 'Choisir l’enfant'}).getByRole('button')).toHaveCount(2);
    await expect(mum.locator('body')).not.toContainText('MUKENDI');
    await expect(mum.locator('.pp-news')).toContainText(/À payer : 45\s000 FC/);
    await expect(mum.locator('.pp-news')).toContainText('absent(e)');
    await expect(mum.locator('main > *').nth(1), 'l’alerte est proposée en premier').toContainText('Soyez averti tout de suite', {timeout: 30_000});
    await phoneQuality(mum, 'Accueil du parent'); await shot(mum, '4-accueil');
    await mum.getByRole('button', {name: 'Plus tard'}).click(); await expect(mum.getByText('Soyez averti tout de suite')).toHaveCount(0);
  });
  await test.step('paiements : novembre en retard, les reçus de la caisse', async () => {
    await menu(mum, 'Paiements');
    await expect(mum.locator('.pp-sum')).toContainText('En retard'); await expect(mum.locator('.pp-sum')).toContainText('Novembre');
    await expect(mum.locator('main')).toContainText('Reçu PA-');
    await phoneQuality(mum, 'Paiements du parent'); await shot(mum, '5-paiements');
  });
  await test.step('le reçu s’ouvre dans l’application ; un toucher sur la notification y mène tout droit, même sans internet', async () => {
    const asked = mum.waitForResponse(r => /\/receipts\/.+\.pdf$/.test(r.url()));
    await mum.getByRole('button', {name: 'Voir le reçu'}).first().click();
    const [, child, receipt] = /children\/([^/]+)\/receipts\/(.+)\.pdf/.exec((await asked).url())!;
    const slip = mum.locator('.pp-slip canvas');
    await expect(slip).toHaveCount(1, {timeout: 60_000});
    await phoneQuality(mum, 'Reçu du parent'); await shot(mum, '21-recu');
    await mum.goto(`/parents?enfant=${child}&voir=payments&recu=${receipt}`);
    await expect(slip).toHaveCount(1, {timeout: 60_000});
    expect(mum.url(), 'l’adresse redevient simple').not.toContain('recu');
    await mum.waitForFunction(async () => (await navigator.serviceWorker.getRegistration('/parents'))?.active?.state === 'activated');
    await ctx.setOffline(true); await mum.goto(`/parents?enfant=${child}&voir=payments&recu=${receipt}`);
    await expect(mum.getByText('voici le reçu gardé sur ce téléphone')).toBeVisible({timeout: 60_000}); await expect(slip).toHaveCount(1, {timeout: 30_000});
    await ctx.setOffline(false);
  });
  await test.step('résultats proclamés : deux échecs, lesquels, et comment aider', async () => {
    await menu(mum, 'Résultats');
    await expect(mum.getByRole('heading', {name: '2 échecs'})).toBeVisible();
    await expect(mum.locator('.pp-advice li')).toHaveCount(3);
    await phoneQuality(mum, 'Résultats du parent'); await shot(mum, '6-resultats');
  });
  await test.step('le bulletin s’ouvre dans l’application, et encore sans internet', async () => {
    const page = mum.locator('.pp-sheet canvas');
    await mum.getByRole('button', {name: 'Voir le bulletin'}).click();
    await expect(page).toHaveCount(1, {timeout: 60_000});
    expect(await mum.evaluate(() => document.documentElement.scrollWidth - innerWidth), 'le bulletin glisse dans son cadre, la page ne s’élargit pas').toBeLessThanOrEqual(0);
    await phoneQuality(mum, 'Bulletin du parent'); await shot(mum, '18-bulletin');
    await mum.getByRole('button', {name: 'Fermer le bulletin'}).click();
    await ctx.setOffline(true);
    await mum.getByRole('button', {name: 'Voir le bulletin'}).click();
    await expect(mum.getByText('voici le dernier bulletin ouvert sur ce téléphone')).toBeVisible({timeout: 30_000}); await expect(page).toHaveCount(1, {timeout: 30_000});
    await ctx.setOffline(false);
  });
  await test.step('devoirs : l’enseignant en donne un, puis un autre sans internet ; la mère les lit sur l’accueil', async () => {
    const prof = await phone('pa_prof', 'parents-enseignant');
    await new MyClassesPage(prof).open(); await MyClassesPage.card(prof, '1re CG');
    await prof.getByRole('button', {name: 'Donner un devoir'}).click({timeout: 60_000});
    const box = prof.getByRole('region', {name: 'Devoirs — 1re CG'});
    const write = async (text: string) => { await box.getByLabel('Cours').selectOption({index: 1}); await box.getByLabel('Ce qu’il faut faire').fill(text); await box.getByRole('button', {name: 'Donner ce devoir'}).click(); };
    await write('Exercices 3 et 4, page 12'); await expect(box.locator('.hw-list li')).toHaveCount(1, {timeout: 30_000});
    await phoneQuality(prof, 'Devoirs de l’enseignant'); await shot(prof, '19-devoirs-enseignant');
    await prof.context().setOffline(true);
    await write('Lire la leçon 2 à haute voix'); await expect(box.locator('.hw-list li')).toHaveCount(2, {timeout: 30_000}); await expect(box).toContainText('pas encore envoyé');
    await prof.context().setOffline(false);
    await expect(box).not.toContainText('pas encore envoyé', {timeout: 60_000});
    await mum.route('**/api/v1/parent/home', async r => { await new Promise(ok => setTimeout(ok, 3_000)); await r.continue(); });
    const answered = mum.waitForResponse('**/api/v1/parent/home', {timeout: 60_000});
    await mum.reload(); await expect(mum.getByRole('heading', {name: 'Comment va Moïse ?'})).toBeVisible({timeout: 30_000});
    await expect(mum.getByText('Pas d’Internet'), 'un réseau lent n’est pas une coupure').toHaveCount(0, {timeout: 500});
    await answered; await mum.unroute('**/api/v1/parent/home');
    const tasks = mum.locator('.pp-card').filter({hasText: 'Devoirs à la maison'});
    await expect(tasks).toContainText('page 12', {timeout: 30_000}); await expect(tasks).toContainText('leçon 2');
    await phoneQuality(mum, 'Devoirs du parent'); await shot(mum, '20-devoirs-parent');
  });
  await test.step('présences et conduite', async () => {
    await menu(mum, 'Présences');
    await expect(mum.locator('main')).toContainText('Motif inconnu'); await expect(mum.locator('main')).toContainText('sur 100');
    await phoneQuality(mum, 'Présences du parent'); await shot(mum, '7-presences');
  });
  await test.step('le directeur de discipline convoque la mère ; elle le lit sur son téléphone, il voit qu’elle l’a lu', async () => {
    const boss = await phone('pa_discipline', 'parents-discipline');
    await openPortal(boss);
    await expect(boss.getByRole('button', {name: 'Donner les codes'})).toHaveCount(0);
    await boss.getByRole('button', {name: /1re CG/}).click();
    await expect(boss.locator('.ps-pupils > li')).toHaveCount(1);
    await boss.getByRole('checkbox', {name: /KALENGA/}).check();
    await boss.getByRole('button', {name: 'Convoquer', exact: true}).click();
    await boss.getByLabel('Motif').fill('absences répétées');
    await phoneQuality(boss, 'Convoquer un parent'); await shot(boss, '12-convoquer');
    await boss.getByRole('button', {name: 'Convoquer 1 parent'}).click();
    await expect(boss.locator('.ps-done')).toContainText('Envoyé à 1 parent', {timeout: 30_000});
    await mum.reload();
    await expect(mum.getByRole('heading', {name: 'Invitation à l’école'})).toBeVisible({timeout: 30_000});
    await expect(mum.locator('.pp-letter')).toContainText('Motif : absences répétées.');
    await phoneQuality(mum, 'Convocation reçue'); await shot(mum, '13-convocation');
    await mum.getByRole('button', {name: 'J’ai lu'}).click();
    await expect(mum.getByText('Messages déjà lus (1)')).toBeVisible({timeout: 30_000});
    await boss.getByRole('button', {name: 'Terminer'}).click();
    await expect(boss.getByText('Lu', {exact: true})).toBeVisible({timeout: 30_000}); await shot(boss, '14-lu');
    await boss.getByRole('button', {name: 'Communiqué à tous les parents'}).click();                     // one text, every parent, counted before it leaves
    await boss.getByLabel('Communiqué', {exact: true}).fill('Il n’y a pas cours lundi. Les cours reprennent mardi à 7 h 30.');
    await phoneQuality(boss, 'Communiqué'); await shot(boss, '16-communique');
    await boss.getByRole('button', {name: 'Relire avant d’envoyer'}).click();
    const check = boss.getByRole('dialog', {name: 'Envoyer à 1 parent ?'});
    await expect(check).toContainText('aucun parent dans le portail', {timeout: 30_000}); await boss.waitForTimeout(400); await boss.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'parents-17-relire.png')});
    await check.getByRole('button', {name: 'Envoyer', exact: true}).click();
    await expect(boss.locator('.ps-done')).toContainText('Envoyé à 1 parent', {timeout: 30_000});
    await mum.reload(); await expect(mum.getByRole('heading', {name: 'Communiqué de l’école'})).toBeVisible({timeout: 30_000});
    await mum.getByRole('button', {name: 'J’ai lu'}).click(); await expect(mum.getByText('Messages déjà lus (2)')).toBeVisible({timeout: 30_000});
  });
  await test.step('l’école retient les résultats tant que les mois passés sont dus : la mère voit pourquoi', async () => {
    await desk.reload(); await openPortal(desk);
    await desk.getByRole('button', {name: 'Ce qu’ils voient'}).click();
    await desk.getByRole('radio', {name: /Ceux qui ont payé/}).check();
    await phoneQuality(desk, 'Ce que les parents voient'); await shot(desk, '8-choix');
    await desk.getByRole('button', {name: 'Enregistrer'}).click();
    await expect(desk.getByRole('button', {name: 'Enregistrer'})).toBeDisabled({timeout: 30_000});
    await menu(mum, 'Résultats');
    await expect(mum.getByRole('heading', {name: 'Les résultats sont prêts'})).toBeVisible({timeout: 30_000});
    await expect(mum.locator('main')).toContainText('Novembre'); await expect(mum.locator('main')).not.toContainText('échec');
    await shot(mum, '9-retenus');
  });
  await test.step('l’école allume les rappels automatiques des frais, après avoir lu les phrases', async () => {
    await desk.getByRole('button', {name: 'Rappels', exact: true}).click();
    await expect(desk.locator('.ps-opening')).toContainText('sans que personne n’écrive');
    await desk.getByRole('checkbox', {name: /Rappeler les frais non payés/}).check();
    await desk.getByLabel(/Contrôle, le mois suivant/).selectOption('8');
    await expect(desk.locator('.ps-auto ol > li').first()).toContainText('Moïse KALENGA', {timeout: 30_000});
    await expect(desk.locator('.ps-auto ol')).toContainText('garder l’enfant à la maison');
    await phoneQuality(desk, 'Rappels automatiques'); await shot(desk, '15-rappels');
    await desk.getByRole('button', {name: 'Enregistrer'}).click();
    await expect(desk.getByRole('button', {name: 'Enregistrer'})).toBeDisabled({timeout: 30_000});
    await desk.reload(); await openPortal(desk); await desk.getByRole('button', {name: 'Rappels', exact: true}).click();
    await expect(desk.getByRole('checkbox', {name: /Rappeler les frais non payés/})).toBeChecked({timeout: 30_000}); await expect(desk.getByLabel(/Contrôle, le mois suivant/)).toHaveValue('8');
  });
  await test.step('sans internet : la page se rouvre avec les dernières informations', async () => {
    await menu(mum, 'Paiements'); await expect(mum.locator('.pp-sum')).toContainText('En retard');
    await mum.waitForFunction(async () => (await navigator.serviceWorker.getRegistration('/parents'))?.active?.state === 'activated' && (await caches.keys()).some(k => k.startsWith('parents-')));
    const files = await mum.evaluate(async () => (await (await caches.open((await caches.keys()).find(k => k.startsWith('parents-'))!)).keys()).map(r => new URL(r.url).pathname));
    expect(files.some(f => /\/assets\/main-/.test(f)), 'jamais l’application du personnel sur le téléphone du parent').toBe(false);
    await ctx.setOffline(true); await mum.reload();
    await expect(mum.locator('.pp-old')).toContainText('Pas d’Internet', {timeout: 30_000});
    await menu(mum, 'Paiements'); await expect(mum.locator('.pp-sum')).toContainText('Novembre'); await shot(mum, '10-sans-internet');
    await ctx.setOffline(false);
  });
  await test.step('l’autre enfant, puis la sortie : plus rien sur le téléphone', async () => {
    await mum.getByRole('group', {name: 'Choisir l’enfant'}).getByRole('button', {name: /Naomi/}).click();
    await expect(mum.locator('.pp-sum')).toContainText('Aucun retard', {timeout: 30_000});
    await menu(mum, 'Moi'); await phoneQuality(mum, 'Moi'); await shot(mum, '11-moi');
    await mum.getByRole('button', {name: 'Se déconnecter de ce téléphone'}).click();
    await expect(mum.getByRole('heading', {name: 'Entrer'})).toBeVisible({timeout: 30_000});
    expect(await mum.evaluate(() => Object.keys(localStorage).filter(k => k.startsWith('edusync.parents./')))).toEqual([]);
    await mum.getByLabel('Votre téléphone').fill('0990000201'); await mum.getByLabel('Votre mot de passe').fill(PASSWORD);
    await mum.getByRole('button', {name: 'Entrer', exact: true}).click();
    await expect(mum.getByRole('heading', {name: /Comment va/})).toBeVisible({timeout: 30_000});
  });
  expect(broken).toEqual([]);
  await ctx.close();
});
