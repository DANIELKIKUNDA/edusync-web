// « Agent finance » (propriétaire, 23/12/2026) — sur téléphone : l'accueil dit quoi faire, la liste dit qui appeler en premier,
// la réponse de la famille se note en deux touches, aussi sans internet ; le promoteur lit sans noter.
import {join} from 'node:path';
import type {Page} from '@playwright/test';
import {test, expect, phoneQuality} from './fixtures';

const shot = (page: Page, name: string) => page.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', `agent-${name}.png`), fullPage: true});
const list = (page: Page) => page.getByRole('region', {name: 'Familles à contacter'});
const row = (page: Page, family: RegExp) => list(page).getByRole('listitem').filter({hasText: family});

test('agent finance — à faire aujourd\'hui, familles à contacter, réponse notée avec et sans internet', async ({phone}) => {
  const desk = await phone('ag_caissier', 'agent-caissier');
  const today = desk.getByRole('region', {name: 'À faire aujourd’hui'});
  await test.step('l\'accueil du caissier : sa caisse d\'hier d\'abord, puis les familles et le reçu', async () => {
    await expect(today.getByRole('listitem').first()).toContainText('Clôturez votre caisse', {timeout: 60_000});
    await expect(today).toContainText('3 familles à contacter');
    await expect(today).toContainText('1 reçu à imprimer');
    await phoneQuality(desk, 'Accueil avec « À faire aujourd’hui »');
    await shot(desk, '1-accueil-caissier');
  });
  await test.step('« Voir les familles » ouvre la liste : la promesse non tenue en premier, deux enfants sur une ligne', async () => {
    await today.getByRole('button', {name: 'Voir les familles'}).click();
    await expect(list(desk).getByRole('listitem')).toHaveCount(3, {timeout: 60_000});
    await expect(list(desk).getByRole('listitem').first()).toContainText('Promesse non tenue');
    await expect(row(desk, /KITENGE/)).toContainText('2 mois en retard : Septembre, Octobre');
    await expect(row(desk, /KITENGE/)).toContainText(/180\s?000 FC/);
    await expect(row(desk, /KITENGE/).getByRole('link', {name: 'Appeler'})).toHaveAttribute('href', 'tel:+243990000101');
    await expect(row(desk, /MBUYI/)).toContainText('Aucun numéro enregistré');
    await phoneQuality(desk, 'Familles à contacter');
    await shot(desk, '2-familles');
  });
  await test.step('le message de l\'école est déjà écrit : la personne le relit, le change, l\'ouvre dans WhatsApp ou en SMS', async () => {
    await row(desk, /KITENGE/).getByRole('button', {name: 'Écrire'}).click();
    const sheet = desk.getByRole('dialog', {name: 'Message à la famille'});
    const text = sheet.getByLabel('Relisez avant d’envoyer');
    await expect(text).toHaveValue(/^ÉCOLE ROBOT DES FAMILLES\n\nLubumbashi, le [\s\S]*Madame, Monsieur,[\s\S]*Total : 180 000 FC[\s\S]*La Direction\nÉCOLE ROBOT DES FAMILLES/);
    await desk.waitForTimeout(600); await shot(desk, '6-message');
    await text.fill(`${await text.inputValue()} — relu`);
    await expect(sheet.getByRole('link', {name: 'Ouvrir dans WhatsApp'})).toHaveAttribute('href', /^https:\/\/wa\.me\/243990000101\?text=.*relu$/);
    await sheet.getByRole('radio', {name: 'SMS court'}).click();
    await expect(sheet.getByRole('link', {name: 'Ouvrir dans les SMS'})).toHaveAttribute('href', /^sms:\+243990000101\?body=%C3%89COLE%20ROBOT/);
    await shot(desk, '7-sms');
    await desk.keyboard.press('Escape'); await expect(sheet).toBeHidden();
  });
  await test.step('la famille promet : deux touches', async () => {
    await row(desk, /KITENGE/).getByRole('button', {name: 'Noter la réponse'}).click();
    const sheet = desk.getByRole('dialog', {name: 'Réponse de la famille'});
    await expect(sheet.getByRole('button', {name: /Demain/})).toBeVisible();
    await shot(desk, '3-reponse');
    await sheet.getByRole('button', {name: 'Enregistrer'}).click();
    await expect(sheet).toBeHidden({timeout: 30_000});
    await expect(row(desk, /KITENGE/)).toHaveCount(0);
    await list(desk).getByRole('tab', {name: /Ont promis/}).click();
    await expect(row(desk, /KITENGE/)).toContainText('A promis de payer le');
  });
  await test.step('sans internet : la liste reste lisible et la réponse est gardée', async () => {
    await desk.waitForTimeout(8_000);                              // the device prepares its copies
    await desk.context().setOffline(true);
    await list(desk).getByRole('tab', {name: /À contacter/}).click();
    await row(desk, /MBUYI/).getByRole('button', {name: 'Noter la réponse'}).click();
    const sheet = desk.getByRole('dialog', {name: 'Réponse de la famille'});
    await sheet.getByRole('radio', {name: 'Conteste'}).click();
    await expect(sheet.getByRole('button', {name: 'Enregistrer'})).toBeDisabled();
    await sheet.getByLabel('Que conteste la famille ?').fill('Dit avoir payé septembre');
    await sheet.getByRole('button', {name: 'Enregistrer'}).click();
    await expect(sheet).toBeHidden({timeout: 30_000});
    await list(desk).getByRole('tab', {name: /Contestent/}).click();
    await expect(row(desk, /MBUYI/)).toContainText('envoyé au retour du réseau');
    await shot(desk, '4-sans-internet');
    await desk.context().setOffline(false);
    await expect(row(desk, /MBUYI/)).not.toContainText('envoyé au retour du réseau', {timeout: 90_000});
    await expect(row(desk, /MBUYI/)).toContainText('Dit avoir payé septembre');
  });
  await test.step('« Imprimer les reçus » ouvre la file des reçus', async () => {
    await desk.reload();
    await desk.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: 'Accueil', exact: true}).click();
    await today.getByRole('button', {name: 'Imprimer les reçus'}).click({timeout: 60_000});
    await expect(desk.getByRole('dialog', {name: 'File des reçus'})).toBeVisible({timeout: 30_000});
  });

  const owner = await phone('ag_promoteur', 'agent-promoteur');
  await test.step('le promoteur : la caisse restée ouverte et la contestation ; il lit, il ne note pas', async () => {
    const his = owner.getByRole('region', {name: 'À faire aujourd’hui'});
    await expect(his).toContainText('1 caisse non clôturée', {timeout: 60_000});
    await expect(his).not.toContainText('à contacter');
    await shot(owner, '5-accueil-promoteur');
    await his.getByRole('button', {name: 'Voir les contestations'}).click();
    await expect(row(owner, /MBUYI/)).toContainText('Dit avoir payé septembre', {timeout: 60_000});
    await expect(list(owner).getByRole('button', {name: /Noter la réponse|Écrire/})).toHaveCount(0);
    await phoneQuality(owner, 'Contestations vues par le promoteur');
  });
});
