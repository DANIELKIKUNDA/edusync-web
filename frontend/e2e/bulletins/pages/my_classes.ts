import {expect, type Page} from '@playwright/test';
import {PedagogyPage} from './pedagogy';

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** « Mes classes » of a teacher: the grade sheet of a course, and « Repêchages à encoder ». */
export class MyClassesPage {
  constructor(readonly page: Page) {}
  async open() { await new PedagogyPage(this.page).tab('Mes classes'); }

  /** One class of « Mes classes », opened (each class is folded and says what is left — 13/12/2026). */
  static async card(page: Page, cls: string) {
    const card = page.locator('.pt-mine-list > li').filter({has: page.locator('.pt-open b', {hasText: new RegExp(`^${esc(cls)}$`)})});
    await expect(card).toBeVisible({timeout: 30_000});
    const head = card.locator('button.pt-open');
    if (await head.getAttribute('aria-expanded') === 'false') await head.click();
    return card;
  }

  /** Types one mark on the sheet then Enter — exactly the gesture of a teacher on the phone. */
  async typeMark(cls: string, course: string, period: string, pupil: string, value: number) {
    const p = this.page;
    await this.open();
    const card = await MyClassesPage.card(p, cls);
    await card.getByRole('button', {name: course}).first().click();
    const {GradeSheet} = await import('./grade_sheet');
    await GradeSheet.toList(p);
    await p.getByRole('tablist', {name: 'Période'}).getByRole('tab').filter({hasText: period}).click();
    const tip = p.getByRole('button', {name: 'Compris'}); if (await tip.isVisible().catch(() => false)) await tip.click();
    const cell = p.getByRole('textbox', {name: new RegExp(`^Cote de ${esc(pupil)}`)});
    await cell.fill(String(value)); await cell.press('Enter');
    await expect(p.locator('.pgr-row').filter({has: cell})).toHaveClass(/pgr-saved/);
    return cell;
  }
  async backToClasses() { await this.page.locator('button.pgr-back').click(); }

  /** « Repêchages à encoder »: every course, every pupil; percent(pupil, n) gives the % of the n-th course typed for that
   *  pupil (owner 2026-12-14: varied %, one under 50, so the column of the bulletin is seen filled). Returns how many % were typed. */
  async giveRepechages(percent: (pupil: string, n: number) => number) {
    const p = this.page;
    await this.open();
    const box = p.getByRole('region', {name: 'Repêchages à encoder'});
    await expect(box).toBeVisible();
    const courses = await box.getByRole('button').count();
    let typed = 0; const seen: Record<string, number> = {};
    for (let i = 0; i < courses; i++) {
      await box.getByRole('button').nth(i).click();
      const inputs = p.locator('input[aria-label^="Repêchage en"]:enabled');
      await expect(inputs.first()).toBeVisible();
      for (let j = 0; j < await inputs.count(); j++) {
        const x = inputs.nth(j);
        const pupil = (await x.locator('xpath=ancestor::li[contains(@class,"prp-pupil")][1]').locator('.prp-head b').innerText()).trim();
        const value = percent(pupil, seen[pupil] = (seen[pupil] ?? -1) + 1);
        await x.fill(String(value)); await x.press('Enter');
        await expect(x.locator('xpath=ancestor::label[1]')).toContainText(value >= 50 ? 'Réussi' : 'Échec');
        typed++;
      }
      await p.locator('.pgb-head button.pgr-back').first().click();
      await expect(box).toBeVisible();
    }
    return {courses, typed};
  }
}
