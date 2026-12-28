// « Préparer la nouvelle année » (propriétaire, 28/12/2026) — sur un téléphone : la personne qui règle l'école prépare 2027-2028,
// voit ce qui sera repris de 2026-2027, répond aux deux questions d’argent (les prix, l’élève qui arrive en cours d’année), puis lit ce qui reste à faire.
import {join} from 'node:path';
import {test, expect, phoneQuality} from './fixtures';

test('nouvelle année — les réglages repris en un geste', async ({phone}) => {
  const page = await phone('pa_admin', 'nouvelle-annee');
  const shot = (n: string) => page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', `annee-${n}.png`), fullPage: true});
  const nav = page.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: 'Paramètres'});
  if (await nav.isVisible().catch(() => false)) await nav.click();
  else { await page.getByRole('button', {name: 'Tous les modules'}).click(); await page.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: 'Paramètres', exact: true}).click(); }
  await page.getByText('Années scolaires', {exact: true}).locator('visible=true').first().click();
  await page.getByRole('button', {name: /Préparer une nouvelle année/}).click();
  await page.getByRole('button', {name: 'Préparer l’année', exact: true}).click();
  const box = page.getByRole('dialog', {name: 'Préparer 2027-2028'});
  await expect(box).toContainText('2 classes', {timeout: 30_000}); await expect(box).toContainText('1 programme de cours');
  const go = box.getByRole('button', {name: 'Reprendre ces réglages'});
  await expect(box).toContainText('1 prix'); await expect(go, 'la question des prix d’abord').toBeDisabled();
  await box.getByText('Les mêmes prix').click(); await expect(go, 'puis la règle des arrivées').toBeDisabled(); await box.getByText('La même règle').click();
  await phoneQuality(page, 'Nouvelle année'); await shot('1-choix');
  await go.click();
  await expect(box.getByRole('status')).toContainText('2027-2028 est préparée', {timeout: 30_000});
  await expect(box.locator('.ny-left li')).toHaveCount(3);
  await shot('2-fait');
  await box.getByRole('button', {name: 'Terminer'}).click();
  await page.getByRole('button', {name: 'Reprendre les réglages de 2026-2027'}).click();   // again: nothing twice
  await box.getByText('Les mêmes prix').click(); await expect(go, 'puis la règle des arrivées').toBeDisabled(); await box.getByText('La même règle').click();
  await go.click();
  await expect(box.getByRole('status')).toContainText('rien n’a été ajouté en double', {timeout: 30_000});
});
