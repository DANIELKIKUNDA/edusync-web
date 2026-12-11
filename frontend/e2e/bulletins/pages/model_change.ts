import {expect, type Page} from '@playwright/test';

/** « Le bulletin de cette année est arrivé »: the direction copies the State's new bulletin, then applies it. */
export class ModelChangeDialog {
  constructor(readonly page: Page) {}
  get dialog() { return this.page.getByRole('dialog').filter({hasText: 'Le bulletin de cette année est arrivé'}); }
  line(i: number) { return this.dialog.locator('ol.pp-lines > li').nth(i); }
  async courseOf(i: number) { return (await this.line(i).locator('.pp-course b').innerText()).trim(); }

  /** New points per period for one course (weights changed by the State). Returns the old and new values. */
  async setPoints(i: number, change: (old: number) => number) {
    const inputs = this.line(i).locator('input[type=number]');
    await expect(inputs.first()).toBeVisible({timeout: 30_000});
    const old = Number(await inputs.first().inputValue()); const now = change(old);
    for (let k = 0; k < await inputs.count(); k++) await inputs.nth(k).fill(String(now));
    await this.line(i).getByRole('button', {name: 'Enregistrer'}).click();
    await expect(this.line(i).getByRole('button', {name: 'Enregistrer'})).toBeHidden();
    return {old, now};
  }
  async conversionsAnnounced() { return (await this.dialog.locator('.pmc-conv b').innerText().catch(() => '')).trim(); }
  async apply() {
    await this.dialog.getByRole('button', {name: /Appliquer le nouveau bulletin/}).click();
    await this.page.getByRole('button', {name: 'Appliquer', exact: true}).last().click();
    await expect(this.dialog.getByText('Nouveau bulletin appliqué')).toBeVisible({timeout: 60_000});
  }
  async close() {
    await this.page.keyboard.press('Escape');
    if (await this.dialog.isVisible().catch(() => false)) await this.dialog.getByRole('button', {name: /Fermer/}).first().click();
  }
}
