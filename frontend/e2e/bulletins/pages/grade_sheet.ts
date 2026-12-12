import {expect, type Page} from '@playwright/test';
import {MyClassesPage} from './my_classes';
import {expectPdf} from '../fixtures';

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** The grade sheet of one course and period, on the phone: one row per pupil, a cell, « Abs. », paste, print. */
export class GradeSheet {
  constructor(readonly page: Page) {}
  static async open(page: Page, cls: string, course: string, period = 'P1') {
    await new MyClassesPage(page).open();
    await page.locator('.pt-mine-list > li').filter({hasText: cls}).getByRole('button', {name: course}).first().click();
    await GradeSheet.toList(page);
    await page.getByRole('tablist', {name: 'Période'}).getByRole('tab').filter({hasText: period}).click();
    const tip = page.getByRole('button', {name: 'Compris'}); if (await tip.isVisible().catch(() => false)) await tip.click();
    return new GradeSheet(page);
  }
  /** On a phone the sheet opens « une cote à la fois » (étape 4): back to the list for the scenarios that type in it. */
  static async toList(page: Page) {
    // wait until the sheet is there, in one of its two forms (isVisible() never waits)
    await expect(page.locator('.pob, .pgr').first()).toBeVisible({timeout: 30_000});
    const coach = page.getByRole('button', {name: 'J’ai compris'});
    if (await coach.isVisible()) await coach.click();
    const list = page.locator('.pob').getByRole('button', {name: 'Liste'});
    if (await list.isVisible()) await list.click();
    await expect(page.getByRole('tablist', {name: 'Période'})).toBeVisible({timeout: 30_000});
  }
  cell(pupil: string) { return this.page.getByRole('textbox', {name: new RegExp(`^Cote de ${esc(pupil)}`)}); }
  row(pupil: string) { return this.page.locator('.pgr-row').filter({has: this.cell(pupil)}); }
  async type(pupil: string, value: string) { const c = this.cell(pupil); await c.fill(value); await c.press('Enter'); }
  async absent(pupil: string) { await this.page.getByRole('button', {name: new RegExp(`^${esc(pupil)}.* absent$`)}).click(); }
  async paste(lines: string[]) {
    await this.page.getByRole('button', {name: 'Coller une liste de cotes'}).click();
    await this.page.getByLabel('Cotes à coller').fill(lines.join('\n'));
    await this.page.getByRole('button', {name: 'Remplir les cases vides'}).click();
    await expect(this.page.getByLabel('Cotes à coller')).toBeHidden();
  }
  async printFilled() { await expectPdf(this.page, 'fiche des points remplie', () => this.page.getByRole('button', {name: 'Fiche des points remplie'}).click()); }
  async back() { await this.page.locator('button.pgr-back').click(); }
}
