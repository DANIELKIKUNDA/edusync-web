import {expect, type Page} from '@playwright/test';
import {join} from 'node:path';
import {phoneQuality} from '../fixtures';

/** « Élèves »: find a pupil, open the card, change his class (new class, date, reason). */
export class StudentsPage {
  constructor(readonly page: Page) {}
  async open() {
    const p = this.page;
    const bottom = p.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: 'Élèves'});
    if (await bottom.isVisible().catch(() => false)) await bottom.click();
    else {
      const side = p.getByRole('complementary', {name: 'Navigation principale'}).getByRole('button', {name: 'Élèves', exact: true});
      if (await side.isVisible().catch(() => false)) await side.click();
      else { await p.getByRole('button', {name: 'Tous les modules'}).click(); await p.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: 'Élèves', exact: true}).click(); }
    }
    // on a phone « Élèves » opens on its overview: the list with the search is the « Annuaire élèves » tab
    const directory = p.getByRole('button', {name: /Annuaire élèves/}).or(p.getByRole('tab', {name: /Annuaire élèves/})).first();
    await expect(directory.or(p.getByLabel('Rechercher un élève')).first()).toBeVisible({timeout: 30_000});
    if (!(await p.getByLabel('Rechercher un élève').isVisible().catch(() => false))) await directory.click();
    await expect(p.getByLabel('Rechercher un élève')).toBeVisible({timeout: 30_000});
  }
  async openCard(name: string) {
    await this.page.getByLabel('Rechercher un élève').fill(name);
    await this.page.locator('button.kp-row').filter({hasText: name}).first().click();
    await expect(this.page.getByRole('dialog', {name: /^Fiche de /})).toBeVisible();
  }
  async changeClass(to: string, reason: string) {
    const p = this.page;
    // 2026-12-20: every action of the pupil's record is a visible button (owner)
    const record = p.getByRole('dialog', {name: /^Fiche de /});
    await record.getByRole('button', {name: 'Changer de classe', exact: true}).click();
    const dlg = p.getByRole('dialog').filter({has: p.locator('#cc-reason')});
    await dlg.locator('.cs-trigger, button[aria-haspopup]').first().click();
    await p.getByLabel('Rechercher une classe').fill(to);
    await p.getByRole('listbox', {name: 'Classes'}).getByRole('option').filter({has: p.locator('.cs-optLabel', {hasText: new RegExp(`^${to}$`)})}).first().click();
    await dlg.locator('#cc-reason').fill(reason);
    // 2026-12-25: the fees, said before he confirms
    await expect(dlg.getByTestId('cc-fees')).toContainText('l’élève paie le prix de la nouvelle classe');
    await phoneQuality(p, 'Changer de classe');
    await dlg.getByTestId('cc-fees').scrollIntoViewIfNeeded();
    await p.screenshot({path: join(process.env.ROBOT_OUT || 'robot-bulletins', 'changer-de-classe-frais.png')});
    await dlg.getByRole('button', {name: 'Changer de classe', exact: true}).click();
    await expect(dlg).toBeHidden({timeout: 30_000});
  }
}
