import {expect, type Page} from '@playwright/test';

/** The login screen, then the wait for the device to prepare its offline copies (as a person waits for the app). */
export class LoginPage {
  constructor(private page: Page) {}
  async signIn(account: {email: string; password: string}) {
    const p = this.page;
    for (let i = 0; ; i++) { try { await p.goto('/'); break; } catch (e) { if (i >= 2) throw e; await p.waitForTimeout(3000); } }
    await p.getByPlaceholder('nom@ecole.cd').fill(account.email);
    await p.locator('input[type=password]').fill(account.password);
    await p.getByRole('button', {name: 'Se connecter'}).click();
    await expect(p.getByRole('navigation', {name: 'Navigation rapide'}).or(p.getByRole('complementary', {name: 'Navigation principale'})).first()).toBeVisible({timeout: 60_000});
    // the bar starts with « Accueil » and « Moi »; the work of this person comes with the rights. A person waits for it too.
    const bar = p.getByRole('navigation', {name: 'Navigation rapide'}), side = p.getByRole('complementary', {name: 'Navigation principale'});      // a phone, a computer
    await expect.poll(async () => Math.max(await bar.getByRole('button').count(), await side.getByRole('button').count()), {timeout: 30_000}).toBeGreaterThan(2);
    // the app prepares its offline copies right after login; the live channel stays open, so « quiet » is bounded
    await p.waitForLoadState('networkidle', {timeout: Number(process.env.ROBOT_PREP_MS || 20_000)}).catch(() => {});
  }
}
