import {expect, type Page} from '@playwright/test';

/** The phone's bottom bar: the work of the day of this role (owner, 2026-12-25). */
export const bar = (page: Page) => page.getByRole('navigation', {name: 'Navigation rapide'});
export async function expectBar(page: Page, labels: string[]) {
  await expect(bar(page).locator('button small')).toHaveText(labels, {timeout: 60_000});
  const cut = await bar(page).locator('button small').evaluateAll(all => all.filter(x => x.scrollWidth > x.clientWidth + 1).map(x => x.textContent));
  expect(cut, 'chaque mot de la barre se lit en entier').toEqual([]);
}
