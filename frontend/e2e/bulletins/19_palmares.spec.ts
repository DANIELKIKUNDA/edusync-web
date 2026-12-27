// « Palmarès » (propriétaire, 27/12/2026) : une section à la fois, les meilleurs élèves, les deux documents imprimés.
import {join} from 'node:path';
import type {Page} from '@playwright/test';
import {test, expect, expectPdf, phoneQuality} from './fixtures';
import {PedagogyPage} from './pages/pedagogy';

const shot = (page: Page, name: string) => page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', `palmares-${name}.png`), fullPage: true});

test('palmarès — chaque section à part, meilleurs élèves, option, maternelle, impression', async ({phone}) => {
  const page = await phone('pl_admin', 'palmares-direction');
  await new PedagogyPage(page).tab('Palmarès');
  const best = page.getByRole('region', {name: 'Les meilleurs élèves'});
  await test.step('le primaire : les deux classes ensemble', async () => {
    await expect(best.getByRole('listitem').first()).toContainText('91,0 %', {timeout: 60_000});
    await phoneQuality(page, 'Palmarès du primaire'); await shot(page, '1-primaire');
    await expectPdf(page, 'palmarès du primaire', () => page.getByRole('button', {name: 'Imprimer le palmarès'}).click());
    await page.keyboard.press('Escape');
  });
  await test.step('le secondaire : la classe qui manque est dite, une option s’ouvre', async () => {
    await page.getByRole('button', {name: 'Secondaire', exact: true}).click();
    await expect(page.getByText('Une classe n’est pas encore dans le palmarès')).toBeVisible({timeout: 30_000});
    await page.getByRole('region', {name: 'Les meilleurs par option'}).getByRole('button', {name: /Option B/}).click();
    await phoneQuality(page, 'Palmarès du secondaire'); await shot(page, '2-secondaire');
    await page.getByLabel('Résultats de').selectOption('P1');
    await expectPdf(page, 'tableau d’honneur de la 1re période', () => page.getByRole('button', {name: 'Imprimer le tableau d’honneur'}).click());
    await page.keyboard.press('Escape');
  });
  await test.step('la maternelle : ceux qui ont terminé, sans place', async () => {
    await page.getByRole('button', {name: 'Maternelle', exact: true}).click();
    await expect(page.getByLabel('Synthèse de la section')).toContainText('ont terminé l’année', {timeout: 30_000});
    await expect(best).toHaveCount(0);
    await phoneQuality(page, 'Palmarès de la maternelle'); await shot(page, '3-maternelle');
  });
});

test('palmarès — le préfet n’a que sa section', async ({phone}) => {
  const page = await phone('pl_prefet', 'palmares-prefet');
  await new PedagogyPage(page).tab('Palmarès');
  await expect(page.getByRole('region', {name: 'Les meilleurs élèves'})).toBeVisible({timeout: 60_000});
  await expect(page.getByRole('group', {name: 'Section'})).toHaveCount(0);
});
