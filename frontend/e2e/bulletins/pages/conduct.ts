import {expect, type Page} from '@playwright/test';
import {PedagogyPage} from './pedagogy';

/** Conduct as a points licence: report a fact, report for several pupils, cancel a fact, adjust (discipline director). */
export class ConductPage {
  constructor(readonly page: Page) {}
  async open(cls: string) {
    await new PedagogyPage(this.page).tab('Conduite');
    const facts = this.page.getByRole('group', {name: 'Conduite'}).getByRole('button', {name: 'Signaler et suivre'});
    if (await facts.isVisible().catch(() => false)) await facts.click();
    const select = this.page.locator('.pcd-class select');
    await expect.poll(async () => (await select.locator('option').allInnerTexts()).some(o => o.trim() === cls || o.trim().startsWith(`${cls} ·`)),
      {timeout: 30_000}).toBe(true);                    // the list of classes arrives from the server
    const opts = (await select.locator('option').allInnerTexts()).map(o => o.trim());
    const i = opts.findIndex(o => o === cls || o.startsWith(`${cls} ·`));
    expect(i, `la classe ${cls} est dans la liste`).toBeGreaterThanOrEqual(0);
    await select.selectOption({index: i});
    await expect(this.page.locator('.pcd-list > li').first()).toBeVisible();
  }
  row(pupil: string) { return this.page.locator('.pcd-list > li').filter({hasText: pupil}); }
  async points(pupil: string) { return Number((await this.row(pupil).locator('.pcd-score b').innerText()).trim()); }
  async report(pupil: string, rule: number) {
    const row = this.row(pupil);
    if ((await row.locator('.pcd-row').getAttribute('aria-expanded')) !== 'true') await row.locator('.pcd-row').click();
    const btn = row.locator('.pcd-rules button').nth(rule); const label = (await btn.locator('span').innerText()).trim();
    await btn.click();
    // after a report the pupil's card closes (one gesture per pupil): open it again to see the fact
    await expect(row.locator('.pcd-row')).toHaveAttribute('aria-expanded', 'false');
    await row.locator('.pcd-row').click();
    await expect(row.locator('.pcd-recent')).toContainText(label);
    return label;
  }
  async cancelLast(pupil: string, reason: string) {
    const row = this.row(pupil);
    if ((await row.locator('.pcd-row').getAttribute('aria-expanded')) !== 'true') await row.locator('.pcd-row').click();
    await row.locator('.pcd-recent li').first().getByRole('button', {name: 'Annuler'}).click();
    await this.page.getByLabel('Motif *').fill(reason);
    await this.page.getByRole('button', {name: 'Confirmer'}).click();
  }
  async reportMany(pupils: string[], rule: number) {
    await this.page.getByRole('button', {name: 'Plusieurs élèves'}).click();
    for (const p of pupils) await this.row(p).locator('.pcd-row').click();
    const bar = this.page.getByRole('region', {name: 'Signaler pour les élèves choisis'});
    await bar.locator('.pcd-rules button').nth(rule).click();
    await expect(bar).toBeHidden();
  }
  async adjust(pupil: string, steps: number, reason: string) {
    const row = this.row(pupil);
    if ((await row.locator('.pcd-row').getAttribute('aria-expanded')) !== 'true') await row.locator('.pcd-row').click();
    await row.getByRole('button', {name: /^Ajuster les points/}).click();
    for (let i = 0; i < Math.abs(steps); i++) await this.page.getByRole('button', {name: steps > 0 ? 'Ajouter 5 points' : 'Retirer 5 points'}).click();
    await this.page.locator('#pcd-reason').fill(reason);
    await this.page.getByRole('button', {name: 'Ajuster', exact: true}).click();
    await expect(row.getByRole('button', {name: /^Ajuster les points \(/})).toBeVisible();
  }
}
