import {expect, type Page} from '@playwright/test';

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
    // 2026-12-19: the pupil's record is a centred window; what changes his situation is in one menu, each action explained
    const record = p.getByRole('dialog', {name: /^Fiche de /});
    await record.locator('summary', {hasText: 'Changer la situation'}).click();
    await record.getByRole('button', {name: /^Changer de classe/}).click();
    const dlg = p.getByRole('dialog').filter({has: p.locator('#cc-reason')});
    await dlg.locator('.cs-trigger, button[aria-haspopup]').first().click();
    await p.getByLabel('Rechercher une classe').fill(to);
    await p.getByRole('listbox', {name: 'Classes'}).getByRole('option').filter({has: p.locator('.cs-optLabel', {hasText: new RegExp(`^${to}$`)})}).first().click();
    await dlg.locator('#cc-reason').fill(reason);
    await dlg.getByRole('button', {name: 'Changer de classe', exact: true}).click();
    await expect(dlg).toBeHidden({timeout: 30_000});
  }
}
