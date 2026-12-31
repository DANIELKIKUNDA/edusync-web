// Moteur de questions (propriétaire, 30/12/2026) — sur téléphone : la question écrite avec des fautes reçoit le chiffre de l'écran,
// le bouton ouvre la même liste ; ce qui n'est pas compris ou pas permis ne reçoit aucun chiffre ; sans internet, c'est dit.
import {mkdirSync} from 'node:fs';
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality} from './fixtures';

const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/questions`; mkdirSync(OUT, {recursive: true});
const box = (page: Page) => page.getByRole('region', {name: 'Posez votre question'});
async function ask(page: Page, text: string) {
  await box(page).getByRole('textbox').fill(text);
  await box(page).getByRole('button', {name: 'Demander'}).click();
  const answer = box(page).getByRole('article'); await expect(answer).toBeVisible({timeout: 30_000});
  return answer;
}

test('moteur de questions — le chiffre de l’écran, jamais un chiffre deviné', async ({phone}) => {
  const desk = await phone('ag_caissier', 'questions-caissier');
  await test.step('l’accueil propose des questions', async () => {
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
    await expect(a).toContainText('« transport »'); await expect(a.locator('dd, li')).toHaveCount(0); await box(desk).screenshot({path: `${OUT}/04-inconnu.png`});
  });
  await test.step('« Comment… ? » : les étapes', async () => {
    const a = await ask(desk, 'Comment ouvrir la caisse ?');
    await expect(a.getByRole('listitem')).toHaveCount(3); await expect(a).toContainText('Ouvrir ma caisse'); await box(desk).screenshot({path: `${OUT}/05-comment.png`});
  });
  await test.step('l’étoile du haut, sur tout écran : les mois d’un élève, puis sa fiche', async () => {
    await desk.goto('/'); await desk.getByRole('button', {name: 'Élèves', exact: true}).last().click();
    await desk.getByRole('button', {name: 'Poser une question'}).click(); const a = await ask(desk, 'combien de mois Alice Kitenge a déjà payé ?');
    await expect(a).toContainText('KITENGE'); await expect(a).toContainText('Septembre'); await phoneQuality(desk, 'Mois d’un élève');
    await desk.screenshot({path: `${OUT}/08-mois.png`}); await a.getByRole('button', {name: 'Ouvrir sa fiche'}).click();
    await expect(desk.getByRole('dialog')).toContainText(/KITENGE/, {timeout: 30_000}); await desk.screenshot({path: `${OUT}/09-fiche.png`});
    await desk.goto('/');
  });
  await test.step('sans internet : dit clairement', async () => {
    await desk.context().setOffline(true); await box(desk).getByRole('textbox').fill('qui n’a pas payé ?'); await box(desk).getByRole('button', {name: 'Demander'}).click();
    await expect(box(desk)).toContainText(/Internet|connexion/i, {timeout: 60_000}); await expect(box(desk).getByRole('article')).toHaveCount(0);
    await box(desk).screenshot({path: `${OUT}/06-sans-internet.png`}); await desk.context().setOffline(false);
  });
  await test.step('le préfet, sans l’argent : la question d’argent est refusée sans chiffre', async () => {
    const prefet = await phone('prefet', 'questions-prefet'); await expect(box(prefet)).toBeVisible({timeout: 60_000});
    const a = await ask(prefet, 'combien est entré aujourd’hui ?'); await expect(a).toContainText('pas accès'); await expect(a).not.toContainText('FC');
    await box(prefet).screenshot({path: `${OUT}/07-prefet.png`});
  });
});
