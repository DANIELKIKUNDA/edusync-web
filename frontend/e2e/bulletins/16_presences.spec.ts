// « Présences », étape 1 — l'appel (propriétaire, 24/12/2026), sur téléphone : l'école choisit ses jours ; le titulaire touche
// seulement les absents et les retards, aussi sans internet ; la direction lit les noms, les taux et le registre du mois.
import {join} from 'node:path';
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality} from './fixtures';
import {bar, expectBar} from './pages/bar';
import {ConductPage} from './pages/conduct';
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
  await test.step('le titulaire voit ses deux classes ; 50 élèves en 4e : il cherche les absents, par nom puis par numéros', async () => {
    await new PedagogyPage(page).tab('Présences');
    await dayOfClass(page);
    await expect(page.locator('.at-classes > li')).toHaveCount(2);                    // not the class of somebody else
    await phoneQuality(page, 'Appels du jour'); await shot(page, '3-classes');
    await line(page, '4e CG').getByRole('button', {name: /Faire l’appel/}).click();
    const who = page.getByLabel('Qui est absent ou en retard ?');
    await who.click(); await who.fill('kab');
    const absent = page.getByRole('group', {name: /KABAMBA/}).getByRole('button', {name: 'Absent'});
    await expect(absent).toBeInViewport(); await page.waitForTimeout(1_200);              // seen at once, above the keyboard
    expect.soft((await absent.boundingBox())!.y, 'le résultat est dans la moitié haute du téléphone').toBeLessThan(430);
    await page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'presences-4a-chercher.png')});
    await page.getByRole('group', {name: /KABAMBA/}).getByRole('button', {name: 'Absent'}).click();
    await expect(who).toHaveValue(''); await expect(who).toBeFocused();                 // ready for the next one
    await who.fill('luk'); await page.getByRole('group', {name: /LUKUSA/}).getByRole('button', {name: 'Retard'}).click();
    await who.fill('48 49 50'); await page.getByRole('button', {name: 'Noter ces 3 élèves absents'}).click();
    await expect(page.locator('.at-quick .at-pupils > li')).toHaveCount(5);
    await expect(page.locator('.at-bar')).toContainText('46 présents, dont 1 en retard · 4 absents');
    await page.getByRole('button', {name: 'Toute la liste (50)'}).click(); await expect(page.locator('.at-pupils > li')).toHaveCount(50);
    await page.getByRole('button', {name: 'Chercher les absents'}).click();
    await phoneQuality(page, 'Appel d’une classe'); await shot(page, '4-appel');
    await page.getByRole('button', {name: 'Appel terminé'}).click();
    await expect(line(page, '4e CG')).toContainText('4 absents, 1 en retard', {timeout: 30_000});
  });
  await test.step('l\'absent arrive : corrigé en deux touches', async () => {
    await line(page, '4e CG').getByRole('button', {name: /Voir l’appel/}).click();
    await page.getByRole('button', {name: 'Justifier ou corriger KABAMBA ROBOT Alice'}).click();
    await page.getByRole('dialog').getByRole('button', {name: 'Il est arrivé en retard'}).click();
    await expect(page.getByRole('button', {name: 'Corriger KABAMBA ROBOT Alice'})).toHaveText('En retard', {timeout: 30_000});
  });
  await test.step('il justifie une absence : malade', async () => {
    await page.getByRole('button', {name: /Justifier ou corriger WABTETA/}).click();
    const sheet = page.getByRole('dialog');
    await sheet.getByRole('radio', {name: 'Maladie'}).click(); await shot(page, '5-justifier');
    await sheet.getByRole('button', {name: 'Justifier l’absence'}).click();
    await expect(page.getByRole('button', {name: /WABTETA/})).toHaveText('Justifié', {timeout: 30_000});
    await phoneQuality(page, 'Appel fait'); await shot(page, '5b-fait');
    await page.getByRole('button', {name: /Toutes les classes/}).click();
  });
  await test.step('sans internet : l\'appel de la 1re A est gardé sur le téléphone, puis envoyé', async () => {
    const entry = line(page, '1re A').getByRole('button', {name: /Faire l’appel \(entrée\)/});
    await entry.click(); await expect(page.locator('.at-pupils > li')).toHaveCount(5, {timeout: 30_000});
    await page.getByRole('button', {name: /Toutes les classes/}).click();
    await expect(entry).toBeVisible({timeout: 30_000}); await page.waitForTimeout(1_500);
    await page.context().setOffline(true);
    await entry.click();
    await page.getByRole('button', {name: 'Toute la liste (5)'}).click({timeout: 30_000});
    await page.getByRole('group', {name: /MUTOMBO/}).getByRole('button', {name: 'Absent'}).click();
    await page.getByRole('button', {name: 'Appel terminé'}).click();
    await expect(line(page, '1re A')).toContainText('1 absent · gardé sur ce téléphone', {timeout: 30_000});
    await shot(page, '6-sans-internet');
    await page.context().setOffline(false);
    await expect(line(page, '1re A')).not.toContainText('gardé sur ce téléphone', {timeout: 90_000});
    await expect(line(page, '1re A')).toContainText('1 absent');
  });
  await test.step('le directeur des études suit sa section, le secondaire', async () => {
    await view(boss, 'Appel'); await dayOfClass(boss);
    await expect(boss.locator('.at-classes > li')).toHaveCount(1); await expect(line(boss, '4e CG')).toContainText('3 absents, 2 en retard', {timeout: 60_000});
  });
  const office = await phone('pr_admin', 'presences-direction');
  let covered = false;
  await test.step('personne pour la 2e B : la direction confie l\'appel, le remplaçant le fait', async () => {
    await new PedagogyPage(office).tab('Présences'); await dayOfClass(office);
    covered = (await office.locator('.at-step b').innerText()).startsWith('Aujourd');      // entrusted from today on: not on a Sunday
    if (!covered) return;
    await line(office, '2e B').getByRole('button', {name: /Titulaire absent/}).click();
    const sheet = office.getByRole('dialog');
    await sheet.getByLabel('Qui fait l’appel ?').selectOption({label: 'Robot Remplacant'}); await shot(office, '6b-confier');
    await sheet.getByRole('button', {name: 'Confier l’appel'}).click();
    await expect(line(office, '2e B')).toContainText('Remplacé par Robot Remplacant', {timeout: 30_000});
    const sub = await phone('pr_remplacant', 'presences-remplacant');
    await sub.getByRole('region', {name: 'Appel du jour'}).getByRole('button', {name: 'Faire l’appel'}).click({timeout: 60_000});     // from the home screen
    await expect(sub.locator('.at-classes > li')).toHaveCount(1); await expect(line(sub, '2e B')).toContainText('Vous remplacez le titulaire');
    await line(sub, '2e B').getByRole('button', {name: /Faire l’appel \(entrée\)/}).click();
    await sub.getByRole('button', {name: 'Tous présents, appel terminé'}).click();
    await expect(line(sub, '2e B')).toContainText('tous présents', {timeout: 30_000}); await shot(sub, '6c-remplacant');
  });
  await test.step('la direction : appels faits, absents et retards par nom, registre et moyennes', async () => {
    await view(office, 'Registre du mois'); await view(office, 'Appel'); await dayOfClass(office);        // read again: the bench has no live channel
    await expect(office.getByLabel('Résumé du jour')).toContainText(covered ? '3/5' : '2/5', {timeout: 60_000});             // the two classes of the primaire call twice
    await shot(office, '7-direction');
    await view(office, 'Absents et retards'); await office.getByRole('button', {name: 'La semaine'}).click();
    const report = office.locator('.at-report');
    const found = async () => (await report.innerText().catch(() => '')).includes('MUTOMBO');
    await expect.poll(found, {timeout: 15_000}).toBe(true).catch(() => office.getByRole('button', {name: 'Semaine précédente'}).click());   // robot on a Sunday or a holiday Monday
    await expect(report).toContainText('MUTOMBO', {timeout: 30_000}); await expect(report).toContainText(/KABAMBA[\s\S]*en retard/);
    await expect(report).toContainText(/WABTETA[\s\S]*justifié : Maladie/);
    await office.getByRole('button', {name: /Non justifiés/}).click(); await expect(report).not.toContainText('WABTETA'); await expect(report).toContainText('WABSUKA');
    await expect(office.getByTestId('at-conduct')).toBeVisible();
    await phoneQuality(office, 'Absents et retards'); await shot(office, '8-semaine');
    await view(office, 'Registre du mois');
    await office.getByLabel('Classe').selectOption({label: '4e CG'});
    // 1st January 2027: the only day of the month was a public holiday. No roll, so no average (never a zero), and the last month is read.
    const averages = office.getByLabel('Moyennes'); await expect(averages).toBeVisible({timeout: 30_000});
    const nothingYet = await office.getByText('Aucun appel ce mois').isVisible();
    if (nothingYet) { await expect(averages).toContainText(/^—élèves présents/); await office.getByRole('button', {name: 'Mois précédent'}).click(); }
    await expect(averages).toContainText(/\d+ sur 50[\s\S]*ce mois[\s\S]*depuis la rentrée/, {timeout: 30_000});
    await expect(office.locator('.at-how')).toContainText(/présences possibles − \d+ absences? = [\s\S]+ ÷ \d+ jours? = \d+/);
    await expect(office.getByRole('region', {name: 'Moyenne de chaque mois'})).toContainText('Moyenne générale', {timeout: 30_000});
    const now = new Date(), dayOfMonth = now.getDate() + (nothingYet ? new Date(now.getFullYear(), now.getMonth(), 0).getDate() : 0);
    if (dayOfMonth > 9) await expect(office.locator('.at-table')).toContainText(/AMANI[\s\S]*Abandon le/);        // left this month: his line says so
    else await expect(office.locator('.at-table')).not.toContainText('AMANI');                                    // left last month: gone from the register
    if (dayOfMonth > 14) await expect(office.locator('.at-table')).toContainText(/BANGISHA ROBOT Alice\s*arrivée :/);
    if (dayOfMonth > 14) await expect(office.locator('.at-table')).toContainText(/BANMBUYU ROBOT Alice\s*autre classe jusqu’au/);
    await phoneQuality(office, 'Registre du mois'); await shot(office, '9-registre');
  });
  await test.step('le registre du mois s\'imprime', async () => {
    await office.getByRole('button', {name: 'Imprimer le registre (PDF)'}).click();
    const paper = office.getByRole('dialog', {name: /Registre d’appel 4e CG/});
    await expect(paper.getByLabel(/^Page 1 sur/)).toBeVisible({timeout: 60_000});
    await office.waitForTimeout(800); await office.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'presences-14-registre-pdf.png')});
    await paper.getByRole('button', {name: 'Retour'}).click(); await expect(paper).toBeHidden();
  });
  await test.step('élèves à suivre : la direction lit pourquoi, relit la lettre, note la famille contactée', async () => {
    await view(office, 'Élèves à suivre');
    const pupil = office.getByRole('listitem', {name: 'NGOKOLO ROBOT Alice'});
    await expect(pupil).toContainText(/absences non justifiées depuis/, {timeout: 30_000}); await expect(pupil).toContainText('4e CG · Maman Ngokolo');
    await expect(pupil.getByRole('link', {name: 'Appeler'})).toHaveAttribute('href', 'tel:+243990000077');
    await phoneQuality(office, 'Élèves à suivre'); await shot(office, '15-a-suivre');
    await pupil.getByRole('button', {name: 'Écrire'}).click();
    const letter = office.getByRole('dialog', {name: 'Message à la famille'});
    await expect(letter.getByLabel('Relisez avant d’envoyer')).toHaveValue(/^ÉCOLE ROBOT DES PRÉSENCES[\s\S]*Absences de votre enfant[\s\S]*Maman Ngokolo[\s\S]*NGOKOLO ROBOT Alice \(4e CG\)/);
    await expect(letter.getByRole('link', {name: 'Ouvrir dans WhatsApp'})).toHaveAttribute('href', /wa\.me\/243990000077/);
    await office.waitForTimeout(400); await office.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'presences-16-lettre.png')});
    await letter.getByRole('button', {name: /Fermer/}).first().click();
    await pupil.getByRole('button', {name: 'Famille contactée'}).click();
    const sheet = office.getByRole('dialog', {name: 'Famille contactée'});
    await sheet.getByRole('radio', {name: 'Elle est venue à l’école'}).click(); await sheet.getByLabel(/Ce que la famille a dit/).fill('Elle ne savait pas');
    await office.waitForTimeout(400); await office.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'presences-17-contactee.png')});
    await sheet.getByRole('button', {name: 'Enregistrer'}).click();
    await expect(pupil).toHaveCount(0, {timeout: 30_000});
    await office.getByRole('button', {name: /Déjà contactées \(1\)/}).click();
    await expect(pupil).toContainText(/Reçue à l’école .* : Elle ne savait pas/); await shot(office, '18-deja');
    await view(page, 'Élèves à suivre');                                                         // the titular reads and justifies, without any telephone
    const his = page.getByRole('listitem', {name: 'NGOKOLO ROBOT Alice'});
    await page.getByRole('button', {name: /Déjà contactées/}).click(); await expect(his).toBeVisible({timeout: 30_000});
    await expect(his.getByRole('link', {name: 'Appeler'})).toHaveCount(0); await expect(his.getByRole('button', {name: 'Justifier'})).toBeVisible();
  });
  await test.step('la conduite suit l\'appel : le retard retire ses points tout seul, l\'écran dit d\'où il vient', async () => {
    const c = new ConductPage(page); await c.open('4e CG');
    const late = c.row('LUKUSA').first();
    await expect(late.locator('.pcd-score b')).toHaveText('98', {timeout: 30_000});
    await late.locator('.pcd-row').click(); await expect(late.locator('.pcd-recent')).toContainText('Retard (appel)');
    await expect(late.locator('.pcd-recent').getByRole('button', {name: 'Annuler'})).toHaveCount(0);       // corrected in the call, not here
    await phoneQuality(page, 'Conduite après l\'appel'); await late.scrollIntoViewIfNeeded();
    await page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'presences-12-conduite.png')});
  });
  await test.step('la barre du bas du titulaire : une touche pour l\'appel, les cotes, la conduite', async () => {
    await expectBar(page, ['Accueil', 'Appel', 'Cotes', 'Conduite', 'Moi']); await expectBar(boss, ['Accueil', 'Appel', 'Cotes', 'Conduite', 'Moi']);
    const now = bar(page).locator('[aria-current="page"]');
    await expect(now).toHaveText('Conduite');
    await bar(page).getByRole('button', {name: 'Cotes'}).click();
    await expect(page.getByRole('tab', {name: 'Mes classes'})).toHaveAttribute('aria-selected', 'true'); await expect(now).toHaveText('Cotes');
    await bar(page).getByRole('button', {name: 'Accueil'}).click(); await expect(page.getByRole('heading', {level: 2})).toBeVisible({timeout: 30_000});
    await bar(page).getByRole('button', {name: 'Appel'}).click();
    await expect(page.getByRole('group', {name: 'Présences'})).toBeVisible({timeout: 30_000}); await expect(now).toHaveText('Appel');
    await phoneQuality(page, 'Appel depuis la barre du bas'); await page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'barre-3-appel.png')});
  });
  await test.step('l\'accueil dit où en est l\'appel', async () => {
    await office.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: 'Accueil', exact: true}).click();
    await expect(office.getByRole('heading', {level: 2})).toBeVisible({timeout: 30_000}); await office.waitForTimeout(2_500);
    await phoneQuality(office, 'Accueil avec l’appel du jour'); await shot(office, '10-accueil');
  });
  await test.step('« Moi » dans la barre du bas : le compte au milieu de l\'écran ; ☰ ouvre tous les modules sur chaque page', async () => {
    const bar = office.getByRole('navigation', {name: 'Navigation rapide'}), mine = office.getByRole('dialog', {name: 'Mon compte'});
    await expect(bar.getByText('Plus', {exact: true})).toHaveCount(0);
    await bar.getByRole('button', {name: /^Moi/}).click();
    await expect(mine).toBeVisible(); await office.waitForTimeout(400);
    const box = (await mine.boundingBox())!, height = office.viewportSize()!.height;
    expect(Math.abs(box.y + box.height / 2 - height / 2), 'le compte est au milieu de l\'écran').toBeLessThan(12);
    await phoneQuality(office, 'Moi'); await office.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'presences-11-moi.png')});
    await office.goBack(); await expect(mine).toBeHidden();                                                     // the phone's back button closes it
    await bar.getByRole('button', {name: /^Moi/}).click();
    await mine.getByRole('button', {name: 'Préférences'}).click();
    await expect(mine).toBeHidden(); await office.waitForTimeout(800);
    await expect(office.getByRole('dialog').first()).toBeVisible(); await office.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'presences-12-preferences.png')});
    await office.getByRole('dialog').first().getByRole('button', {name: /Fermer/}).first().click();
    await new PedagogyPage(office).tab('Présences');                                                           // a page below the home: ☰ is still there
    await office.getByRole('button', {name: 'Tous les modules'}).click();
    await expect(office.getByRole('dialog', {name: 'Menu EduSync'})).toBeVisible(); await office.waitForTimeout(400);
    await office.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'presences-13-menu.png')});
    const cut = await office.locator('.es-bottom small, .es-drawer-nav button > span:last-child').evaluateAll(all => all.filter(x => x.scrollWidth > x.clientWidth + 1).map(x => x.textContent));
    expect(cut, 'aucun nom coupé dans la barre ni dans le menu').toEqual([]);
  });
});
