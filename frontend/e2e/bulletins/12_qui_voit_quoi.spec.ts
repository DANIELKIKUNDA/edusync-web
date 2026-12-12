// « Qui voit quoi dans mon école » (propriétaire, 12/12/2026) — joué en DERNIER (il change les droits du préfet).
// La personne qui gère les accès choisit « Collaboratif » ; le titulaire voit alors qui est en ordre dans ses classes,
// sans aucun montant ; le préfet ne voit plus la finance mais suit qui est en ordre dans sa section.
import {test, expect, school, phoneQuality} from './fixtures';

test('qui voit quoi — « Collaboratif » : le titulaire voit qui est en ordre, le préfet ne voit plus l\'argent', async ({phone}) => {
  const admin = await phone('admin', 'qui-voit-quoi-admin');
  await test.step('Paramètres › « Qui voit quoi » › modèle « Collaboratif »', async () => {
    const nav = admin.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: 'Paramètres'});
    if (await nav.isVisible().catch(() => false)) await nav.click();
    else { await admin.getByRole('button', {name: 'Tous les modules'}).click(); await admin.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: 'Paramètres', exact: true}).click(); }
    await admin.getByText('Qui voit quoi', {exact: true}).locator('visible=true').first().click();   // the phone's card, not the hidden desktop tab
    await admin.getByRole('region', {name: 'Modèles prêts'}).getByRole('button', {name: /Collaboratif/}).click();
    await expect(admin.getByRole('region', {name: 'Modèles prêts'}).getByRole('button', {name: /Collaboratif/})).toContainText('Choisi');
    await phoneQuality(admin, 'Qui voit quoi');
  });

  const titular = await phone('titulaire', 'qui-voit-quoi-titulaire');
  await test.step('l\'enseignant : la carte « Mes cours » (ce qu\'il reste à saisir)', async () => {
    await expect(titular.getByRole('region', {name: 'Mes cours'})).toBeVisible({timeout: 30_000});
  });
  await test.step('le titulaire : la carte « Ma classe » (élèves, filles, garçons, abandons)', async () => {
    const mine = titular.getByRole('region', {name: 'Ma classe'});
    await expect(mine).toBeVisible({timeout: 30_000});
    await expect(mine).toContainText('filles');
    await expect(mine).toContainText('garçons');
  });
  await test.step('le titulaire : la carte « Paiements » de ses classes, sans aucun montant', async () => {
    const card = titular.getByRole('region', {name: 'Paiements de mes classes'});
    await expect(card).toBeVisible({timeout: 30_000});
    const more = card.getByRole('button', {name: /^Voir toutes les classes/});
    if (await more.isVisible().catch(() => false)) await more.click();
    await card.getByRole('button').filter({has: titular.locator('b', {hasText: new RegExp(`^${school.deliberation.class}$`)})}).first().click();
    const sheet = titular.getByRole('dialog').filter({hasText: 'Paiements'});
    await expect(sheet.getByText(/en ordre/).first()).toBeVisible();
    await expect(sheet.getByText(/FC|reste/), 'niveau 1 : aucun montant').toHaveCount(0);
    await expect(sheet.getByText(school.deliberation.owes_fees)).toBeVisible();
  });

  const discipline = await phone('discipline', 'accueil-discipline');
  await test.step('le directeur de discipline : la carte « Conduite de la semaine »', async () => {
    await expect(discipline.getByRole('region', {name: 'Conduite de la semaine'})).toBeVisible({timeout: 30_000});
  });

  const prefet = await phone('prefet', 'qui-voit-quoi-prefet');
  await test.step('le préfet : plus de « Finance » dans son menu, mais qui est en ordre dans sa section', async () => {
    await expect(prefet.getByRole('region', {name: 'Paiements de mes classes'})).toBeVisible({timeout: 30_000});
    const more = prefet.getByRole('button', {name: 'Tous les modules'});
    if (await more.isVisible().catch(() => false)) await more.click();
    await expect(prefet.getByRole('button', {name: /^Finances?$/})).toHaveCount(0);
  });
});
