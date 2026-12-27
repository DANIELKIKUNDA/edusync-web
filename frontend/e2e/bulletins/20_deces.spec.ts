// Un décès est noté à part des abandons (27/12/2026) : seulement la date, le mot juste partout, et une erreur se corrige.
import {join} from 'node:path';
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality, school} from './fixtures';
import {StudentsPage} from './pages/students';

const shot = (page: Page, name: string) => page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', `deces-${name}.png`)});
const record = (page: Page) => page.getByRole('dialog', {name: /^Fiche de /});

test('décès — noté avec sa date, jamais appelé « abandon », corrigé si c’est une erreur', async ({phone}) => {
  const pupil = school.classes[school.move.to].pupils.at(-1)!;
  const page = await phone('prefet', 'deces'); const s = new StudentsPage(page);
  await test.step('noter le décès : la date seulement', async () => {
    await s.open(); await s.openCard(pupil);
    await record(page).getByRole('button', {name: 'Noter un décès', exact: true}).click();
    const box = page.getByRole('dialog', {name: 'Noter le décès'});
    await expect(box.getByLabel('Date du décès')).toBeVisible(); await expect(box.locator('input, textarea')).toHaveCount(1);
    await phoneQuality(page, 'Noter le décès'); await shot(page, '1-date');
    await box.getByRole('button', {name: 'Enregistrer'}).click();
    await expect(record(page).locator('.studentStatus')).toHaveText('Décès', {timeout: 30_000});
    await expect(record(page).getByText(/Abandon/)).toHaveCount(0);
    await phoneQuality(page, 'Fiche — décès'); await shot(page, '2-fiche');
  });
  await test.step('l’historique dit « Décès »', async () => {
    await record(page).getByRole('tab', {name: 'Historique'}).click();
    await expect(record(page).getByText('Décès').first()).toBeVisible(); await shot(page, '3-historique');
    await record(page).getByRole('tab', {name: 'Profil'}).click();
  });
  await test.step('une erreur se corrige', async () => {
    await record(page).getByRole('button', {name: 'Réintégrer', exact: true}).click();
    const why = page.getByRole('dialog', {name: 'Réintégrer l’élève'});
    await expect(why.getByText(/noté par erreur/)).toBeVisible();
    await why.getByLabel('Motif').fill('Erreur de saisie'); await why.getByRole('button', {name: 'Continuer'}).click();
    await page.getByRole('dialog').last().getByRole('button', {name: /Enregistrer|Confirmer|Réintégrer/}).click();
    await expect(record(page).locator('.studentStatus')).toHaveText('Actif', {timeout: 30_000});
  });
});
