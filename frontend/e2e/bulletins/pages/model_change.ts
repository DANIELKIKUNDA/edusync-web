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
  /** The State moved a course up in its bulletin. Returns the course moved. */
  async moveUp(i: number) {
    const course = await this.courseOf(i);
    await this.dialog.getByRole('button', {name: `Monter ${course}`}).click();
    await expect(this.line(i - 1).locator('.pp-course b')).toHaveText(course);
    return course;
  }
  async notTaughtHere(i: number) {
    const course = await this.courseOf(i);
    await this.line(i).getByLabel('Enseigné ici').uncheck();
    await this.line(i).getByRole('button', {name: 'Enregistrer'}).click();
    await expect(this.line(i)).toContainText('Pas enseigné ici');
    return course;
  }
  async removeLine(i: number) {
    const course = await this.courseOf(i);
    await this.dialog.getByRole('button', {name: `${course} : retiré par l’État`}).click();
    await expect.poll(async () => (await this.dialog.locator('ol.pp-lines .pp-course b').allInnerTexts()).map(t => t.trim()).includes(course)).toBe(false);
    return course;
  }
  async addStateCourse(query: string) {
    await this.dialog.getByPlaceholder('Un cours ajouté par l’État : tapez son nom').fill(query);
    const pick = this.dialog.locator('.pp-results button').first();
    await expect(pick).toBeVisible();
    const course = (await pick.innerText()).trim();
    await pick.click();
    await this.dialog.getByRole('button', {name: 'Ajouter ce cours'}).click();
    await expect(this.dialog.locator('ol.pp-lines')).toContainText(course);
    return course;
  }
  async differences() { return (await this.dialog.locator('.pmc-diffs').innerText().catch(() => '')).replace(/\s+/g, ' '); }
  async cancelChange() {
    await this.dialog.getByRole('button', {name: 'Annuler ce changement'}).click();
    await this.page.getByRole('button', {name: 'Annuler le changement', exact: true}).last().click();
    await expect(this.dialog).toBeHidden();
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
