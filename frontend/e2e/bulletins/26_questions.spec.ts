// Moteur de questions (propriétaire, 30/12/2026) — sur téléphone : la question écrite avec des fautes reçoit le chiffre de l'écran,
// le bouton ouvre la même liste ; ce qui n'est pas compris ou pas permis ne reçoit aucun chiffre ; sans internet, c'est dit.
import {mkdirSync} from 'node:fs';
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality, school as robot} from './fixtures';
import {PlatformPage} from './pages/platform';

const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/questions`; mkdirSync(OUT, {recursive: true});
const box = (page: Page) => page.getByRole('region', {name: 'Posez votre question'});
const floating = (page: Page) => page.getByRole('button', {name: 'Poser une question'});
async function openBox(page: Page) { if (!await box(page).isVisible()) await floating(page).click({timeout: 60_000}); await expect(box(page)).toBeVisible(); }
async function ask(page: Page, text: string) {
  await openBox(page);
  await box(page).getByRole('textbox').fill(text);
  await box(page).getByRole('button', {name: 'Demander'}).click();
  const answer = box(page).getByRole('article'); await expect(answer).toBeVisible({timeout: 30_000});
  return answer;
}

test('moteur de questions — le chiffre de l’écran, jamais un chiffre deviné', async ({phone}) => {
  const desk = await phone('ag_caissier', 'questions-caissier');
  await test.step('l’accueil n’a que le bouton flottant ; un appui propose des questions', async () => {
    await expect(floating(desk)).toBeVisible({timeout: 60_000}); await expect(box(desk)).toHaveCount(0); await expect(floating(desk)).toHaveCount(1);
    await desk.waitForTimeout(1500); await desk.screenshot({path: `${OUT}/00-bouton.png`});
    const mark = (await floating(desk).boundingBox())!, menu = (await desk.locator('.es-bottom').boundingBox())!; expect(mark.y + mark.height).toBeLessThanOrEqual(menu.y); await openBox(desk);
    await expect(box(desk).getByRole('button', {name: /n’ont pas payé/})).toBeVisible({timeout: 60_000});
    await phoneQuality(desk, 'Accueil avec la question'); await desk.screenshot({path: `${OUT}/01-accueil.png`});
  });
  await test.step('mal écrite : elle est comprise, la correction est montrée, et l’écran donne le même nombre', async () => {
    const a = await ask(desk, 'konbien delev non pas payé septanbre');
    await expect(a).toContainText('J’ai lu'); await expect(a).toContainText('pour septembre');
    const said = Number((await a.locator('.qa-figures dd').first().innerText()).replace(/\D/g, ''));
    expect(said).toBeGreaterThan(0);
    await phoneQuality(desk, 'Réponse'); await box(desk).screenshot({path: `${OUT}/02-reponse.png`});
    await a.getByRole('button', {name: /Qui n’a pas payé/}).click();
    await expect(desk.getByText(new RegExp(`\\b${said}\\b[^\\d]{0,40}(élève|non en ordre|pas en ordre)`)).first()).toBeVisible({timeout: 30_000});
    await desk.screenshot({path: `${OUT}/03-ecran.png`});
  });
  await test.step('un mot inconnu : aucun chiffre', async () => {
    await desk.goto('/'); const a = await ask(desk, 'combien d’élèves n’ont pas payé le transport ?');
    await expect(a).toContainText('« transport »'); await expect(a.locator('dd, li')).toHaveCount(0); await expect(a).toContainText('Vouliez-vous demander'); await box(desk).screenshot({path: `${OUT}/04-inconnu.png`});
  });
  await test.step('« Comment… ? » : les étapes', async () => {
    const a = await ask(desk, 'Comment ouvrir la caisse ?');
    await expect(a.getByRole('listitem')).toHaveCount(3); await expect(a).toContainText('Ouvrir ma caisse'); await box(desk).screenshot({path: `${OUT}/05-comment.png`});
  });
  await test.step('l’analyste : la classe qui doit le plus, puis « et… ? », puis la liste à garder', async () => {
    await desk.goto('/'); let a = await ask(desk, 'Quelle classe doit le plus ?'); await expect(a.locator('.qa-share').first()).toBeVisible();
    await phoneQuality(desk, 'Classe qui doit le plus'); await box(desk).screenshot({path: `${OUT}/10-classe.png`});
    a = await ask(desk, 'qui n’a pas payé ?'); await expect(a).not.toContainText('suite de votre question');
    await box(desk).getByRole('textbox').fill('et en septembre ?'); await box(desk).getByRole('button', {name: 'Demander'}).click();
    a = box(desk).getByRole('article'); await expect(a).toContainText('suite de votre question', {timeout: 30_000}); await expect(a).toContainText('pour septembre');
    await box(desk).screenshot({path: `${OUT}/11-suite.png`});
  });
  await test.step('« Fais le point »', async () => {
    const a = await ask(desk, 'Fais le point'); await expect(a).toContainText('Reste à recouvrer'); await phoneQuality(desk, 'Le point'); await box(desk).screenshot({path: `${OUT}/12-point.png`});
  });
  await test.step('l’enseignant : la leçon montre le vrai bouton, la personne le touche, l’étape suivante arrive', async () => {
    let a = await ask(desk, 'Apprends-moi à utiliser EduSync'); await expect(a.getByRole('button', {name: /Commencer/}).first()).toBeVisible(); await phoneQuality(desk, 'Mes leçons');
    await box(desk).screenshot({path: `${OUT}/13-lecons.png`}); await a.getByRole('button', {name: /Voir qui n’a pas payé/}).click();
    const teacher = desk.getByRole('region', {name: /^Leçon/}), light = desk.locator('.qa-light');
    await expect(teacher).toContainText('Étape 1 sur 3'); await expect(light).toBeVisible(); await desk.screenshot({path: `${OUT}/14-lecon.png`});
    // the person only follows the light, whatever it shows (the menu, a module, a tab)
    for (let i = 0; i < 6 && !(await teacher.innerText()).includes('Étape 3 sur 3'); i++) {
      await desk.waitForTimeout(900); const b = (await light.boundingBox())!; await desk.mouse.click(b.x + b.width / 2, b.y + b.height / 2); await desk.waitForTimeout(900);
      await desk.screenshot({path: `${OUT}/15-lecon-${i}.png`});
    }
    await expect(teacher).toContainText('Étape 3 sur 3'); await teacher.getByRole('button', {name: 'J’ai compris'}).click(); await expect(teacher).toContainText('Bravo');
    await teacher.getByRole('button', {name: 'Terminer'}).click(); await desk.goto('/');
    a = await ask(desk, 'Mes leçons'); await expect(a).toContainText('1 sur'); await expect(a.getByRole('button', {name: /Refaire/})).toHaveCount(1);
  });
  await test.step('l’étoile du haut, sur tout écran : les mois d’un élève, puis sa fiche', async () => {
    await desk.goto('/'); await desk.getByRole('button', {name: 'Élèves', exact: true}).last().click();
    const a = await ask(desk, 'combien de mois Alice Kitenge a déjà payé ?');
    await expect(a).toContainText('KITENGE'); await expect(a).toContainText('Septembre'); await phoneQuality(desk, 'Mois d’un élève');
    await desk.screenshot({path: `${OUT}/08-mois.png`}); await a.getByRole('button', {name: 'Ouvrir sa fiche'}).click();
    await expect(desk.getByRole('dialog')).toContainText(/KITENGE/, {timeout: 30_000}); await desk.screenshot({path: `${OUT}/09-fiche.png`});
    await desk.goto('/');
  });
  await test.step('sans internet : dit clairement', async () => {
    await desk.context().setOffline(true); await openBox(desk); await box(desk).getByRole('textbox').fill('qui n’a pas payé ?'); await box(desk).getByRole('button', {name: 'Demander'}).click();
    await expect(box(desk)).toContainText(/Internet|connexion/i, {timeout: 60_000}); await expect(box(desk).getByRole('article')).toHaveCount(0);
    await box(desk).screenshot({path: `${OUT}/06-sans-internet.png`}); await desk.context().setOffline(false);
  });
  await test.step('le préfet, sans l’argent : la question d’argent est refusée sans chiffre', async () => {
    const prefet = await phone('prefet', 'questions-prefet'); await expect(floating(prefet)).toBeVisible({timeout: 60_000});
    const a = await ask(prefet, 'combien est entré aujourd’hui ?'); await expect(a).toContainText('pas accès'); await expect(a).not.toContainText('FC');
    await box(prefet).screenshot({path: `${OUT}/07-prefet.png`});
  });
});

test('à la caisse, le bouton ne cache ni la barre ni les montants', async ({phone}) => {
  const desk = await phone('ag_caissier', 'questions-barre'); await expect(floating(desk)).toBeVisible({timeout: 60_000});
  await desk.getByRole('button', {name: 'Encaisser', exact: true}).last().click(); await desk.getByPlaceholder(/^Nom, matricule/).fill('Kitenge'); await desk.getByRole('button', {name: /KITENGE/i}).first().click({timeout: 30_000}); await expect(desk.locator('.posDock')).toBeVisible({timeout: 30_000}); await expect(floating(desk)).toBeVisible(); await desk.waitForTimeout(1800);
  await desk.screenshot({path: `${OUT}/40-barre.png`});
  const bar = (await desk.locator('.posDock').boundingBox())!, mark = (await floating(desk).boundingBox())!, head = (await desk.locator('.es-top').boundingBox())!;
  expect(bar.y).toBeGreaterThan(mark.y + mark.height); expect(mark.y + mark.height).toBeLessThanOrEqual(head.y + head.height); await expect(floating(desk)).toHaveCount(1);
});

test('mise en service — l’école se règle en posant des questions', async ({phone}) => {
  const admin = await phone('admin', 'questions-admin'); await expect(floating(admin)).toBeVisible({timeout: 60_000});
  await test.step('ce qui reste à faire, puis la leçon proposée', async () => {
    const a = await ask(admin, 'Qu’est-ce qui reste à faire pour mon école ?'); await expect(a).toContainText(/étape|prêt/); await phoneQuality(admin, 'Ce qui reste à faire');
    expect(await a.locator('.qa-rows li').evaluateAll(l => l.filter(e => e.scrollHeight > e.clientHeight + 1).length), 'aucune ligne ne déborde sur la suivante').toBe(0);
    await box(admin).screenshot({path: `${OUT}/20-reste.png`});
  });
  await test.step('la leçon dit pourquoi, puis conduit jusqu’au bouton', async () => {
    const a = await ask(admin, 'Comment préparer l’année scolaire ?'); await expect(a).toContainText('Pourquoi'); await expect(box(admin).getByRole('button', {name: /activer l’année scolaire/})).toBeVisible();
    await box(admin).screenshot({path: `${OUT}/21-annee.png`}); await a.getByRole('button', {name: 'Montrez-moi sur l’écran'}).click();
    const teacher = admin.getByRole('region', {name: /^Leçon/}), light = admin.locator('.qa-light');
    for (let i = 0; i < 7 && !(await teacher.innerText()).includes('Étape 4 sur 4'); i++) {
      await expect(light).toBeVisible(); await admin.waitForTimeout(900); const b = (await light.boundingBox())!; await admin.screenshot({path: `${OUT}/22-regler-${i}.png`});
      await admin.mouse.click(b.x + b.width / 2, b.y + b.height / 2); await admin.waitForTimeout(900);
    }
    await expect(teacher).toContainText('Étape 4 sur 4'); await expect(teacher).toContainText('Préparer l’année'); await expect(teacher).toContainText('C’est votre vrai écran'); await admin.screenshot({path: `${OUT}/23-formulaire.png`});
    await teacher.getByRole('button', {name: 'Arrêter la leçon'}).click();       // nothing is saved
  });
  await test.step('les vraies questions du propriétaire (01/01/2027)', async () => {
    const prefet = await phone('prefet', 'questions-comptes'); await expect(floating(prefet)).toBeVisible({timeout: 60_000});
    for (const [i, q] of ['Combien d’élèves sont comptés pour les mois de septembre ?', 'Combien d’élèves ont été inscrits en septembre ?'].entries()) {
      const a = await ask(prefet, q); await expect(a).not.toHaveClass(/qa-unsure/); await expect(a).toContainText(/élève/); await box(prefet).screenshot({path: `${OUT}/3${i}-proprietaire.png`});
    }
    await ask(prefet, 'Combien d’élèves zigzaguent en septembre ?'); await box(prefet).getByRole('button', {name: 'Combien d’élèves en septembre ?'}).click();
    await expect(box(prefet).getByRole('article')).not.toHaveClass(/qa-unsure/); await prefet.screenshot({path: `${OUT}/32-propose.png`});
  });
  await test.step('« M’y emmener » ouvre la bonne partie des paramètres', async () => {
    await admin.goto('/'); const a = await ask(admin, 'Comment fixer les tarifs ?'); await a.getByRole('button', {name: 'M’y emmener'}).click();
    await expect(admin.getByRole('heading', {name: /Tarifs & barèmes/}).first()).toBeVisible({timeout: 30_000}); await admin.screenshot({path: `${OUT}/24-tarifs.png`});
  });
});

test('l’équipe entraîne le moteur : le mot appris sert à l’école tout de suite', async ({browser, phone}, info) => {
  const school = await phone('prefet', 'questions-eleve'), team = await (await browser.newContext({...info.project.use})).newPage(), platform = new PlatformPage(team);
  await platform.signIn(robot.accounts.pf_moteur);
  await test.step('l’école pose une question avec un mot inconnu', async () => {
    const a = await ask(school, 'combien de bambins en septembre ?'); await expect(a).toContainText('« bambins »'); await expect(a.locator('dd')).toHaveCount(0);
  });
  await test.step('l’équipe la reçoit, sans nom, et lui apprend le mot', async () => {
    await team.getByRole('button', {name: 'Tous les modules'}).click();
    await team.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: 'Moteur de questions', exact: true}).click();
    const card = team.getByRole('listitem').filter({hasText: 'bambins'}); await expect(card).toBeVisible({timeout: 30_000}); await phoneQuality(team, 'Questions à apprendre'); await team.screenshot({path: `${OUT}/50-a-apprendre.png`});
    await card.getByRole('button', {name: 'Lui apprendre'}).click();
    const box = team.getByRole('dialog'); await box.getByRole('button', {name: 'élèves', exact: true}).click(); await box.getByRole('button', {name: 'Essayer'}).click();
    await expect(box).toContainText('Combien d’élèves en septembre ?', {timeout: 30_000}); await expect(box.getByRole('button', {name: /garder pour toutes les écoles/})).toBeInViewport({ratio: 1});
    await phoneQuality(team, 'Lui apprendre'); await team.screenshot({path: `${OUT}/51-verifier.png`});
    await platform.confirmed(() => box.getByRole('button', {name: /garder pour toutes les écoles/}).click(), team.getByRole('button', {name: 'Déjà appris (1)'})); await expect(card).toHaveCount(0);
  });
  await test.step('l’école repose la même question : elle a son chiffre, et peut dire s’il est juste', async () => {
    const a = await ask(school, 'combien de bambins en septembre ?'); await expect(a).not.toHaveClass(/qa-unsure/); await expect(a).toContainText(/élève/);
    await a.getByRole('button', {name: 'Non', exact: true}).click(); await expect(a).toContainText('Merci', {timeout: 30_000}); await box(school).screenshot({path: `${OUT}/52-ecole.png`});
  });
  await test.step('l’équipe retire la leçon', async () => {
    await team.getByRole('button', {name: /Déjà appris/}).click(); await team.getByRole('listitem').filter({hasText: 'bambins'}).getByRole('button', {name: 'Retirer'}).click();
    await expect(team.getByRole('listitem').filter({hasText: 'bambins'})).toHaveCount(0, {timeout: 30_000});
  });
});

test('sans internet, coupé aussitôt : il explique comment faire, et dit ce qui demande internet', async ({phone}) => {
  const cashier = await phone('ag_caissier', 'questions-hors-ligne'); await expect(floating(cashier)).toBeVisible({timeout: 60_000});
  // « Opened once with Internet »: the lessons arrive with the button, then the network is cut at once.
  const kept = cashier.waitForResponse(r => r.url().includes('/questions/lessons') && r.ok(), {timeout: 60_000}); await cashier.reload(); await (await kept).finished();
  await expect(floating(cashier)).toBeVisible({timeout: 60_000}); await cashier.waitForTimeout(500);
  await cashier.context().setOffline(true);
  const a = await ask(cashier, 'coment ouvrir la caise'); await expect(a).toContainText('Ouvrir la caisse'); await expect(a.getByRole('button', {name: 'Montrez-moi sur l’écran'})).toBeVisible();
  await phoneQuality(cashier, 'Un guide sans internet'); await box(cashier).screenshot({path: `${OUT}/60-guide-hors-ligne.png`});
  await cashier.context().setOffline(false);
});

test('sans internet : les mêmes chiffres qu’avec internet, avec leur heure', async ({phone}) => {
  // Its own account: the organisations give a second space to ag_promoteur, who then chooses one after signing in.
  const boss = await phone('ag_questions', 'questions-chiffres-hors-ligne');
  const copied: string[] = []; boss.on('response', r => { if (r.ok()) copied.push(r.url()); });
  await expect(floating(boss)).toBeVisible({timeout: 60_000});
  const QUESTIONS = ['combien d’élèves n’ont pas payé', 'konbien delev non pas payé septanbre', 'Quelle classe doit le plus ?', 'combien d’élèves sont en ordre', 'combien est entré ce mois', 'combien d’élèves avons-nous', 'combien de classes',
    'Combien d’agents avons-nous ?', 'combien doit Kitenge'];
  const online: Record<string, string[]> = {};
  const read = async (q: string) => { const a = await ask(boss, q); await expect(a.locator('.qa-asked')).toContainText(q); return {a, said: [await a.locator('.qa-sentence').innerText(), ...await a.locator('.qa-figures dd').allInnerTexts(), ...await a.locator('.qa-rows li').allInnerTexts()]}; };
  await test.step('avec internet', async () => {
    for (const q of QUESTIONS) online[q] = (await read(q)).said;
    await expect.poll(() => ['currency=USD&period_order=1&', 'students/accounts', 'cash-days', 'effectifs/counts?group_by=class', 'personnel?status=ACTIVE&category=OUVRIER'].filter(x => !copied.some(u => u.includes(x))), {timeout: 120_000}).toEqual([]);
    await boss.waitForTimeout(3000);
  });
  await boss.context().setOffline(true);
  await test.step('le réseau coupé : les mêmes réponses, mot pour mot', async () => {
    const different: unknown[] = [];
    for (const q of QUESTIONS) {
      const {a, said} = await read(q); await expect(a).toContainText(/Sans Internet\s?: chiffres de \d+ h \d\d/);
      if (JSON.stringify(said) !== JSON.stringify(online[q])) different.push({q, online: online[q], offline: said});
    }
    expect(different).toEqual([]);
    await phoneQuality(boss, 'Un chiffre sans internet'); await box(boss).screenshot({path: `${OUT}/61-chiffre-hors-ligne.png`});
  });
  await test.step('« et… ? » continue, le point du jour répond, et ce qui n’est pas gardé demande internet', async () => {
    await ask(boss, 'combien d’élèves avons-nous'); await expect(await ask(boss, 'et les filles ?')).toContainText(/fille/);
    await expect(await ask(boss, 'Fais le point')).toContainText('Argent encaissé'); await box(boss).screenshot({path: `${OUT}/62-point-hors-ligne.png`});
    await box(boss).getByRole('textbox').fill('combien d’élèves inscrits en septembre'); await box(boss).getByRole('button', {name: 'Demander'}).click();
    await expect(box(boss).getByText(/Il faut Internet pour cette question/)).toBeVisible({timeout: 30_000}); await box(boss).screenshot({path: `${OUT}/63-il-faut-internet.png`});
  });
  await boss.context().setOffline(false);
});
