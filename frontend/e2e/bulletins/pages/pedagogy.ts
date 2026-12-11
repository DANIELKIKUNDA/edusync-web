import {expect, type Page} from '@playwright/test';

/** Pédagogie and its tabs, reached the way a phone user does (bottom bar, or « Tous les modules »). */
export class PedagogyPage {
  constructor(readonly page: Page) {}
  async open() {
    const p = this.page;
    const direct = p.getByRole('navigation', {name: 'Navigation rapide'}).getByRole('button', {name: 'Pédagogie'});
    if (await direct.isVisible().catch(() => false)) await direct.click();
    else {
      const side = p.getByRole('complementary', {name: 'Navigation principale'}).getByRole('button', {name: 'Pédagogie', exact: true});
      if (await side.isVisible().catch(() => false)) await side.click();
      else {
        await p.getByRole('button', {name: 'Tous les modules'}).click();
        await p.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: 'Pédagogie', exact: true}).click();
      }
    }
    await expect(p.getByRole('tablist', {name: 'Pédagogie'})).toBeVisible({timeout: 30_000});
  }
  async tab(name: string) {
    await this.open();
    await this.page.getByRole('tablist', {name: 'Pédagogie'}).getByRole('tab', {name, exact: true}).click();
  }
}
