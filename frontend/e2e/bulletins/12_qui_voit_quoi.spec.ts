// « Qui voit quoi dans mon école » (propriétaire, 12/12/2026) — joué en DERNIER (il change les droits du préfet).
// La personne qui gère les accès choisit « Collaboratif » ; le titulaire voit alors qui est en ordre dans ses classes,
// sans aucun montant ; le préfet ne voit plus la finance mais suit qui est en ordre dans sa section.
import {join} from 'node:path';
import {test, expect, school, phoneQuality} from './fixtures';
import {bar, expectBar} from './pages/bar';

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

  await test.step('l\'école l\'autorise : « Paiements » est dans la barre du bas ; il ouvre sa classe, les pas en ordre d\'abord', async () => {
    await titular.getByRole('dialog').getByRole('button', {name: /Fermer/}).first().click();
    await expectBar(titular, ['Accueil', 'Appel', 'Cotes', 'Paiements', 'Moi']);
    await bar(titular).getByRole('button', {name: 'Paiements'}).click();
    await titular.getByLabel('Classe', {exact: true}).selectOption({label: school.deliberation.class});
    const show = titular.getByRole('group', {name: 'Qui montrer'});
    await expect(show.getByRole('button', {name: /^Pas en ordre \(\d+\)$/})).toHaveAttribute('aria-pressed', 'true', {timeout: 30_000});
    await expect(titular.locator('.cs-pay-rows')).toContainText(school.deliberation.owes_fees);
    await expect(titular.locator('.cs-page').getByText(/FC|reste/), 'aucun montant').toHaveCount(0);
    await phoneQuality(titular, 'Suivi des paiements');
    await titular.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'barre-1-paiements.png')});
    await show.getByRole('button', {name: /^En ordre/}).click();
    await expect(titular.locator('.cs-pay-rows')).not.toContainText(school.deliberation.owes_fees);
    await titular.getByRole('button', {name: 'Tous les modules'}).click();
    const menu = titular.getByRole('dialog', {name: 'Menu EduSync'});
    for (const name of ['Appel', 'Cotes', 'Conduite', 'Bulletins', 'Suivi des paiements', 'Pédagogie']) await expect(menu.getByRole('button', {name, exact: true})).toBeVisible();
    await titular.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'barre-2-menu.png')});
    await menu.getByRole('button', {name: 'Bulletins', exact: true}).click();
    await expect(titular.getByRole('tab', {name: 'Bulletins'})).toHaveAttribute('aria-selected', 'true', {timeout: 30_000});
  });

  const discipline = await phone('discipline', 'accueil-discipline');
  await test.step('le directeur de discipline : la carte « Conduite de la semaine »', async () => {
    await expect(discipline.getByRole('region', {name: 'Conduite de la semaine'})).toBeVisible({timeout: 30_000});
    await expectBar(discipline, ['Accueil', 'Appel', 'Conduite', 'Paiements', 'Moi']);
  });

  const prefet = await phone('prefet', 'qui-voit-quoi-prefet');
  await test.step('le préfet : plus de « Finance » dans son menu, mais qui est en ordre dans sa section', async () => {
    await expect(prefet.getByRole('region', {name: 'Paiements de mes classes'})).toBeVisible({timeout: 30_000});
    await expectBar(prefet, ['Accueil', 'Paiements', 'Présences', 'Cotes', 'Moi']);
    const more = prefet.getByRole('button', {name: 'Tous les modules'});
    if (await more.isVisible().catch(() => false)) await more.click();
    await expect(prefet.getByRole('button', {name: /^Finances?$/})).toHaveCount(0);
  });
});
