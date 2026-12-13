// Photos pour le propriétaire (13/12/2026 : relecture « niveau zéro » de tous les écrans de Pédagogie) — joué seul, à la
// demande (workflow « Robot bulletins », grep « captures pédagogie »). Chaque onglet, sur téléphone, pour chaque rôle.
import {test, expect} from './fixtures';
import {mkdirSync} from 'node:fs';
import {join} from 'node:path';
import type {Page} from '@playwright/test';
import {PedagogyPage} from './pages/pedagogy';

const DIR = join(process.env.ROBOT_OUT || 'robot-bulletins', 'captures-pedagogie');
mkdirSync(DIR, {recursive: true});
const slug = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
const snap = async (page: Page, name: string) => {
  await page.waitForLoadState('networkidle').catch(() => undefined);
  await page.waitForTimeout(2000);
  await page.screenshot({path: join(DIR, `${name}.png`), fullPage: true});
};

for (const role of ['titulaire', 'prefet', 'discipline', 'admin'] as const) {
  test(`captures pédagogie — chaque onglet (${role})`, async ({phone}) => {
    test.skip(!process.env.ROBOT_CAPTURES, 'à la demande seulement (grep « captures pédagogie »)');
    test.setTimeout(8 * 60_000);
    const page = await phone(role, `photos-${role}`);
    const ped = new PedagogyPage(page);
    try { await ped.open(); } catch { await snap(page, `${role}-00-pas-de-pedagogie`); return; }
    const names = (await page.getByRole('tablist', {name: 'Pédagogie'}).getByRole('tab').allInnerTexts()).map(t => t.trim());
    let i = 0;
    for (const name of names) {
      i += 1;
      await test.step(name, async () => {
        await ped.tab(name);
        await snap(page, `${role}-${String(i).padStart(2, '0')}-${slug(name)}`);
        // one level further where a screen lists classes: the first class, as a person would tap it
        if (name === 'Conduite') {
          const first = page.locator('main').getByRole('button').filter({hasText: /\d/}).first();
          if (await first.isVisible().catch(() => false)) { await first.click(); await snap(page, `${role}-${String(i).padStart(2, '0')}b-${slug(name)}-une-classe`); }
        }
        if (name === 'Bulletins') {
          const cls = page.getByRole('combobox').first();
          if (await cls.isVisible().catch(() => false)) {
            const opts = await cls.locator('option').count();
            if (opts > 1) { await cls.selectOption({index: 1}); await snap(page, `${role}-${String(i).padStart(2, '0')}b-${slug(name)}-une-classe`); }
          }
        }
      });
    }
    expect(names.length).toBeGreaterThan(0);
  });
}
