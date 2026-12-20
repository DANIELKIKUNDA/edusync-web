import {expect, type Page} from '@playwright/test';

/** The deliberation of a class: criteria, preview, decisions of the conseil, validation; then the 2nd deliberation. */
export class DeliberationPage {
  constructor(readonly page: Page) {}
  get summary() { return this.page.getByRole('group', {name: 'Résumé'}); }

  async setCriteria(c: {deliberateFrom: number; financialCourses: number}) {
    const card = this.page.getByRole('region', {name: 'Critères de délibération'});
    await card.getByRole('button', {name: 'Changer'}).click();
    await card.getByLabel('Délibéré à partir de (%)').fill(String(c.deliberateFrom));
    await card.getByLabel('Règle financière').selectOption(String(c.financialCourses));
    await card.getByRole('button', {name: 'Enregistrer'}).click();
    await expect(card.getByRole('button', {name: 'Changer'})).toBeVisible();
  }
  private row(pupil: string) { return this.page.locator('li.pdl-pupil').filter({has: this.page.locator('.pdl-name', {hasText: pupil})}); }
  /** courses: how many courses of the repêchage the conseil ticks (the first ones of the list). */
  async decide(pupil: string, decision: 'REUSSITE' | 'REPECHAGE' | 'RATTRAPAGE' | 'ECHEC', motive: string, courses = 1) {
    const row = this.row(pupil);
    await row.locator('button.pdl-head').click();
    await row.getByLabel('Décision du conseil').selectOption(decision);
    await row.getByLabel('Motif (obligatoire)').fill(motive);
    if (decision === 'REPECHAGE') {
      const boxes = row.locator('fieldset.pdl-pick input[type=checkbox]');
      for (let i = 0; i < courses; i++) await boxes.nth(i).check();
    }
  }
  async validate() {
    const p = this.page;
    await expect(p.getByRole('button', {name: 'Valider la délibération'})).toBeEnabled();
    await p.getByRole('button', {name: 'Valider la délibération'}).click();
    await p.getByRole('alertdialog', {name: 'Valider la délibération'}).getByRole('button', {name: /Oui, valider/}).click();
    await expect(p.getByRole('status').filter({hasText: 'Validée le'})).toBeVisible({timeout: 60_000});
  }
  async validateSecond() {
    const p = this.page;
    const go = p.getByRole('button', {name: 'Valider la 2e délibération'});
    await expect(go, '2e délibération prête : tous les % encodés').toBeEnabled({timeout: 30_000});
    await go.click();
    await p.getByRole('alertdialog', {name: 'Valider la deuxième délibération'}).getByRole('button', {name: /Oui, valider/}).click();
    await expect(p.getByText('2e délibération validée')).toBeVisible({timeout: 60_000});
  }
  async cancel() {
    const p = this.page;
    await p.getByRole('button', {name: 'Annuler la délibération'}).click();
    await p.getByRole('alertdialog', {name: 'Annuler la délibération'}).getByRole('button', {name: /Oui, annuler/}).click();
    await expect(p.getByRole('region', {name: 'Critères de délibération'}), "annulée : on revient aux critères, rien n'est validé").toBeVisible({timeout: 60_000});
  }
  async back() { await this.page.locator('.pgb-head button.pgr-back').first().click(); }
}
