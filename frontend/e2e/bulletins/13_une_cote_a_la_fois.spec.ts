// Étape 4 (propriétaire, 11/12/2026, maquette validée) — sur téléphone, la fiche s'ouvre « une cote à la fois » : le guide
// de la première fois, le grand pavé, « Suivant », « Absent », « Annuler », puis le bilan.
import {test, expect, school} from './fixtures';
import {MyClassesPage} from './pages/my_classes';

test('une cote à la fois — le grand pavé, Suivant, Absent, puis le bilan', async ({phone}) => {
  const page = await phone('titulaire', 'une-cote-a-la-fois');
  const cls = school.reprise.class, course = school.classes[cls].course_labels[0];
  await new MyClassesPage(page).open();
  await page.locator('.pt-mine-list > li').filter({hasText: cls}).getByRole('button', {name: course}).first().click();
  await test.step('le guide de la première fois, une seule fois', async () => {
    await expect(page.getByText('Première fois ici ? 3 conseils')).toBeVisible({timeout: 20_000});
    await page.getByRole('button', {name: 'J’ai compris'}).click();
  });
  const keys = page.getByRole('group', {name: 'Clavier des cotes'});
  await test.step('1er élève : 7 puis « Suivant » ; 2e élève : « Absent » puis « Suivant »', async () => {
    await expect(page.getByText(/^Élève 1 sur/)).toBeVisible();
    await keys.getByRole('button', {name: '7', exact: true}).click();
    await keys.getByRole('button', {name: /^Suivant/}).click();
    await expect(page.getByText(/« 7 » enregistré pour/)).toBeVisible();
    await expect(page.getByText(/^Élève 2 sur/)).toBeVisible();
    await keys.getByRole('button', {name: 'Absent'}).click();
    await keys.getByRole('button', {name: /^Suivant/}).click();
    await expect(page.getByText(/^Élève 3 sur/)).toBeVisible();
  });
  await test.step('« Annuler » remet la cote comme avant', async () => {
    await keys.getByRole('button', {name: '5', exact: true}).click();
    await keys.getByRole('button', {name: /^Suivant/}).click();
    // several « enregistré » messages stack up: the one of this mark is in front
    await page.locator('[data-sonner-toast]').filter({hasText: '« 5 » enregistré'}).getByRole('button', {name: 'Annuler'}).click();
    await expect(page.getByText('Cote remise comme avant')).toBeVisible();
  });
  await test.step('jusqu\'au bout : le bilan', async () => {
    while (await keys.isVisible().catch(() => false)) await keys.getByRole('button', {name: /^Suivant/}).click();
    await expect(page.getByLabel('Bilan de la saisie')).toBeVisible();
    await expect(page.getByLabel('Bilan de la saisie')).toContainText('Absents');
  });
});
