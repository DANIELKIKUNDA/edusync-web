// Shared fixtures: the fictitious school (accounts + scenario data from the seed), one signed-in phone per role, the PDFs
// received (kept for bulletin_verify.py and attached to the report), and a guard on the live channel (no reconnect storm).
import {test as base, expect, type Page} from '@playwright/test';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {LoginPage} from './pages/login';

export type School = {
  accounts: Record<'prefet' | 'titulaire', {email: string; password: string}>;
  classes: Record<string, {id: string; ref: string; pupils: string[]; course_labels: string[]}>;
  typed: {class: string; pupil: string; course_label: string; value: number; max: number};
  left_missing: {class: string; pupil: string};
  prefet_classes: string[]; titulaire_proclaims: string[];
  deliberation: {class: string; owes_fees: string; raised: string[]; echec: string; repechage: string};
  model_change: {class: string}; e13: {class: string; percents: Record<string, number>};
};
export const school: School = JSON.parse(readFileSync(process.env.ROBOT_ACCOUNTS || 'bulletin-accounts.json', 'utf8'));
const OUT = process.env.ROBOT_OUT || 'robot-bulletins';

type Fixtures = {phone: (role: 'prefet' | 'titulaire', tag: string) => Promise<Page>};
export const test = base.extend<Fixtures>({
  phone: async ({browser, playwright}, use, testInfo) => {
    const opened: {page: Page; live: number; tag: string}[] = [];
    await use(async (role, tag) => {
      const ctx = await browser.newContext({...testInfo.project.use});
      const page = await ctx.newPage();
      const entry = {page, live: 0, tag}; opened.push(entry);
      const dir = join(OUT, tag); mkdirSync(dir, {recursive: true});
      let n = 0;
      const keep = async (buf: Buffer, what: string) => {
        if (!buf?.length || buf.subarray(0, 5).toString() !== '%PDF-') return;
        const name = `${String(++n).padStart(2, '0')}-${what.replace(/[^\p{L}\p{N}]+/gu, '_').slice(0, 70)}.pdf`;
        writeFileSync(join(dir, name), buf);
        await testInfo.attach(name, {body: buf, contentType: 'application/pdf'});
      };
      ctx.on('response', async r => { try { if ((r.headers()['content-type'] || '').includes('application/pdf')) await keep(await r.body(), (page as any).__what || 'pdf'); } catch {} });
      page.on('request', r => { if (r.url().includes('/live/stream')) entry.live++; });
      await new LoginPage(page).signIn(school.accounts[role]);
      return page;
    });
    for (const o of opened) {
      // 10/12/2026: without the real-time service the live channel once reconnected 184 000 times in a run
      expect.soft(o.live, `${o.tag} : le « direct » ne boucle pas`).toBeLessThanOrEqual(60);
      await o.page.context().close();
    }
    void playwright;
  },
});
export {expect};

/** Names the next PDF received (kept as <n>-<what>.pdf). */
export const expectPdf = async (page: Page, what: string, click: () => Promise<unknown>) => {
  (page as any).__what = what;
  const pdf = page.waitForResponse(r => (r.headers()['content-type'] || '').includes('application/pdf'), {timeout: 60_000});
  await click();
  const r = await pdf;
  expect((await r.body()).subarray(0, 5).toString(), `${what} : un vrai PDF`).toBe('%PDF-');
};

/** « Qualité téléphone » of the screen as a person sees it — soft: reported, never stops the scenario. */
export async function phoneQuality(page: Page, screen: string) {
  const m = await page.evaluate(() => {
    const W = document.documentElement.clientWidth;
    const vis = (e: Element) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
    const scope = document.querySelector('.pg') || document.body;
    const small = [...scope.querySelectorAll('button, select, input:not([type=checkbox]):not([type=radio])')].filter(vis)
      .filter(e => e.getBoundingClientRect().height < 40).map(e => (e.getAttribute('aria-label') || (e as HTMLElement).innerText || e.tagName).trim().slice(0, 30));
    return {overflow: document.documentElement.scrollWidth - W, small: [...new Set(small)].slice(0, 6)};
  });
  expect.soft(m.overflow, `${screen} : rien ne déborde sur le côté du téléphone`).toBeLessThanOrEqual(1);
  expect.soft(m.small, `${screen} : boutons et cases assez grands pour le doigt (≥ 40 px)`).toEqual([]);
}
