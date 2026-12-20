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
  /** « Changements de bulletin » (13/12/2026): the class appears as applied; one tap shows what changed. */
  async expectInHistory(label: string, status: 'Appliqué' | 'Annulé') {
    const p = this.page;
    for (let i = 0; i < 3; i++) {
      const back = p.locator('.pgb-head button.pgr-back');
      if (!(await back.first().isVisible().catch(() => false))) break;
      await back.first().click();
    }
    await new PedagogyPage(p).tab('Bulletins');
    const row = p.getByRole('region', {name: 'Changements de bulletin'}).locator('li').filter({hasText: status}).first();          // listed under its official class
    await expect(row, `${label} : « ${status} » dans l'historique`).toBeVisible({timeout: 30_000});
    await row.getByRole('button').first().click();
    if (status === 'Appliqué') await expect(row.locator('.pmc-diffs li').first()).toBeVisible({timeout: 30_000});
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

  /** E13: the titular types the code of the centre once (owner 2026-12-14), the % of each pupil, the bulletins are redone,
   *  the fiche E13 is printed. */
  async applyE13(percents: Record<string, number>, centre?: string) {
    const p = this.page;
    const panel = p.getByRole('region', {name: 'Points E13'});
    if (centre) {
      await panel.getByLabel('Code du centre de l’Examen d’État').fill(centre);
      await panel.getByRole('button', {name: 'Enregistrer'}).click();
      await expect(panel.getByRole('button', {name: 'Changer'})).toBeVisible();
    }
    for (const [pupil, pc] of Object.entries(percents)) await panel.getByLabel(new RegExp(`^Pourcentage E13 de ${pupil}`)).fill(String(pc));
    await panel.getByRole('button', {name: 'Refaire les bulletins avec ces pourcentages'}).click();
    await p.getByRole('alertdialog', {name: 'Refaire les bulletins'}).getByRole('button', {name: /Oui, refaire les bulletins/}).click();
    await expect(panel.getByRole('button', {name: 'Fiche E13'})).toBeVisible({timeout: 60_000});
    await expectPdf(p, 'fiche E13', () => panel.getByRole('button', {name: 'Fiche E13'}).click());
  }

  /** The list as it was read (archive) — then the direction's exceptional cancellation, with a reason. */
  async reprintProclamation() {
    await expectPdf(this.page, 'liste proclamée réimprimée', () => this.page.getByRole('button', {name: 'Réimprimer la liste lue'}).click());
  }
  async cancelProclamation(reason: string) {
    await this.page.getByRole('button', {name: 'Annuler la proclamation'}).click();
    await this.page.getByLabel('Motif *').fill(reason);
    await this.page.getByRole('button', {name: 'Confirmer'}).click();
    await expect(this.page.getByRole('button', {name: /^Proclamer — /})).toBeVisible();
  }
  async cancelE13() {
    const panel = this.page.getByRole('region', {name: 'Points E13'});
    await panel.getByRole('button', {name: 'Annuler les points E13'}).click();
    await this.page.getByRole('alertdialog', {name: 'Annuler les points E13'}).getByRole('button', {name: /Oui, annuler/}).click();
    await expect(panel.getByRole('button', {name: 'Refaire les bulletins avec ces pourcentages'}).or(panel.getByRole('button', {name: /pourcentage.* à taper/}))).toBeVisible({timeout: 60_000});
  }

  async openDeliberation() { await this.page.getByRole('button', {name: 'Ouvrir la délibération'}).click(); }
  async openModelChange() { await this.page.getByRole('button', {name: 'Le bulletin de cette année est arrivé'}).click(); }
}

/** « Ce qui empêche de classer »: the titular gives the marks of a pupil who arrived after the period. */
export async function giveLateMarks(page: Page, pupil: string, value: string) {
  const panel = page.getByRole('region', {name: 'Ce qui empêche de classer'});
  const row = panel.locator('li').filter({hasText: pupil});
  await expect(row, `${pupil} : signalé « arrivé après la période »`).toContainText(/arriv/i);
  await row.getByRole('button', {name: /^Donner : /}).first().click();
  const {GradeSheet} = await import('./grade_sheet');
  await GradeSheet.toList(page);                          // on a phone « Donner » opens « une cote à la fois »
  const cell = page.getByRole('textbox', {name: new RegExp(`^Cote de ${pupil}`)});
  await expect(cell).toBeVisible();
  await expect.soft(page.locator('.pgr-row').filter({has: cell}), 'la ligne dit « Arrivé après la période »').toContainText('Arrivé après la période', {timeout: 5000});
  await cell.fill(value); await cell.press('Enter');
  await expect(page.locator('.pgr-row').filter({has: cell})).toHaveClass(/pgr-saved/);
  await page.locator('button.pgr-back').click();
}
