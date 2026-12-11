import {expect, type Page} from '@playwright/test';
import {PedagogyPage} from './pedagogy';

/** The direction's tools: the calendar (close / reopen the entry of a period) and « Suivi des cotes » (remind teachers). */
export class CalendarPage {
  constructor(readonly page: Page) {}
  private period(structure: RegExp, label: string) {
    return this.page.getByRole('region', {name: structure}).locator('li').filter({has: this.page.locator('.pc-name b', {hasText: new RegExp(`^${label}$`)})});
  }
  async close(structure: RegExp, label: string) {
    await new PedagogyPage(this.page).tab('Calendrier');
    await this.period(structure, label).getByRole('button', {name: 'Clôturer la saisie'}).click();
    await expect(this.period(structure, label).getByRole('button', {name: 'Rouvrir'})).toBeVisible();
  }
  async reopen(structure: RegExp, label: string, reason: string) {
    await new PedagogyPage(this.page).tab('Calendrier');
    await this.period(structure, label).getByRole('button', {name: 'Rouvrir'}).click();
    await this.page.getByLabel('Motif *').fill(reason);
    await this.page.getByRole('button', {name: 'Confirmer'}).click();
    await expect(this.period(structure, label).getByRole('button', {name: 'Clôturer la saisie'})).toBeVisible();
  }
}

export class FollowPage {
  constructor(readonly page: Page) {}
  async remind(teacher: string) {
    await new PedagogyPage(this.page).tab('Suivi des cotes');
    const row = this.page.locator('.pgl-list > li').filter({hasText: teacher});
    await row.getByRole('button', {name: 'Relancer'}).click();
    await expect(row.getByRole('button', {name: 'Relancer'})).toBeEnabled();
  }
}
