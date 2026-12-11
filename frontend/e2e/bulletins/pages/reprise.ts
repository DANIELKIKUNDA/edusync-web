import {expect, type Page} from '@playwright/test';

/** « Reprise en cours d'année »: the paper bulletins of a class recopied pupil by pupil, on the phone. */
export class ReprisePage {
  constructor(readonly page: Page) {}
  async start() {
    const p = this.page;
    await p.getByRole('region', {name: 'Reprise en cours d’année'}).getByRole('button', {name: 'Recopier les bulletins papier'}).click();
    await expect(p.getByRole('region', {name: 'Périodes à recopier'})).toBeVisible();
    await p.getByRole('button', {name: /^Commencer — 1er élève/}).click();
  }
  pupil() { return this.page.getByRole('banner', {name: 'Élève'}).or(this.page.locator('header.prs-pupil')).first(); }
  /** Types the first `count` empty cells of the bulletin, Enter after each (reading order). Returns the values typed. */
  async typeCells(values: string[]) {
    const p = this.page;
    const cells = p.locator('.prs-cell input');
    await expect(cells.first()).toBeVisible();
    await cells.first().focus();
    for (const v of values) {
      const focused = p.locator('.prs-cell input:focus');
      await focused.fill(v); await focused.press('Enter');
    }
    await p.locator('.prs-cell input').first().blur();
    await expect(p.locator('.prs-cell.prs-saved, .prs-cell.prs-queued').first()).toBeVisible();
  }
  async nextPupil() { await this.page.getByRole('button', {name: /^(Élève suivant|Terminer)$/}).click(); }
  async finish() {
    const p = this.page;
    while (!(await p.getByText('élèves parcourus').isVisible().catch(() => false))) await this.nextPupil();
    await p.getByRole('button', {name: 'Voir les résultats et proclamer'}).click();
  }
}
