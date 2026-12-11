import {expect, type Locator, type Page} from '@playwright/test';
import {PedagogyPage} from './pedagogy';
import {expectPdf} from '../fixtures';

/** « Bulletins »: the list of classes, then the page of one class (results, printing, proclamation, E13, deliberation). */
export class BulletinsPage {
  constructor(readonly page: Page) {}

  async openClass(label: string) {
    const p = this.page;
    // a class (or its deliberation) may still be open: back to the list first, as a person would
    for (let i = 0; i < 3; i++) {
      const back = p.locator('.pgb-head button.pgr-back');
      if (!(await back.first().isVisible().catch(() => false))) break;
      await back.first().click();
    }
    await new PedagogyPage(p).tab('Bulletins');
    await p.locator('.pgb-classes button').filter({has: p.locator('b', {hasText: new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`)})}).click();
    await expect(this.printButton, `${label} : la page de la classe s'affiche`).toBeVisible({timeout: 60_000});
  }
  get printButton(): Locator { return this.page.getByRole('button', {name: /^Bulletins officiels de la classe/}); }

  async column(code: string) { await this.page.locator('label.pgb-col select').selectOption(code); }
  async printBulletins(what: string) {
    await expect(this.printButton).toBeEnabled({timeout: 30_000});   // the official model is checked first
    await expectPdf(this.page, what, () => this.printButton.click());
    await this.page.keyboard.press('Escape');
  }
  async printProclamationList(what: string) {
    await expectPdf(this.page, what, () => this.page.getByRole('button', {name: /^Liste de proclamation/}).click());
    await this.page.keyboard.press('Escape');
  }
  /** « Proclamer » — and « Proclamer quand même » when pupils are still non classés. Returns whether it was asked. */
  async proclaim() {
    const p = this.page;
    await p.getByRole('button', {name: /^Proclamer — /}).click();
    const ask = p.getByRole('alertdialog', {name: 'Proclamer quand même ?'});
    const asked = await ask.waitFor({timeout: 4000}).then(() => true, () => false);
    if (asked) await ask.getByRole('button', {name: 'Proclamer quand même'}).click();
    await expect(p.locator('.pgb-done')).toContainText('proclamé');
    return asked;
  }

  /** E13: the titular types the % of each pupil, the bulletins are redone, the fiche E13 is printed. */
  async applyE13(percents: Record<string, number>) {
    const p = this.page;
    const panel = p.getByRole('region', {name: 'Points E13'});
    for (const [pupil, pc] of Object.entries(percents)) await panel.getByLabel(new RegExp(`^Pourcentage E13 de ${pupil}`)).fill(String(pc));
    await panel.getByRole('button', {name: 'Refaire les bulletins avec ces pourcentages'}).click();
    await p.getByRole('alertdialog', {name: 'Refaire les bulletins'}).getByRole('button', {name: /Oui, refaire les bulletins/}).click();
    await expect(panel.getByRole('button', {name: 'Fiche E13'})).toBeVisible({timeout: 60_000});
    await expectPdf(p, 'fiche E13', () => panel.getByRole('button', {name: 'Fiche E13'}).click());
  }

  async openDeliberation() { await this.page.getByRole('button', {name: 'Ouvrir la délibération'}).click(); }
  async openModelChange() { await this.page.getByRole('button', {name: 'Le bulletin de cette année est arrivé'}).click(); }
}
