// Shared fixtures: the fictitious school (accounts + scenario data from the seed), one signed-in phone per role, the PDFs
// received (kept for bulletin_verify.py and attached to the report), and a guard on the live channel (no reconnect storm).
import {test as base, expect, type Page} from '@playwright/test';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {LoginPage} from './pages/login';

export type Role = 'prefet' | 'titulaire' | 'discipline' | 'admin' | 'sf_promoteur' | 'sf_inscrit' | 'sf_admin'   // sf_: the school without the finance
  | 'pr_titulaire' | 'pr_etudes' | 'pr_admin' | 'pr_remplacant'                                       // pr_: the school that calls the roll
  | 'pf_gestion' | 'pf_secours' | 'pf_ecoles' | 'pf_moteur'                                                                        // pf_: the platform, which creates the organisations
  | 'pa_admin' | 'pa_discipline' | 'pa_prof'                                                        // pa_: the school whose parents have the portal
  | 'pl_admin' | 'pl_prefet' | 'pl_teacher'                                                             // pl_: the school at the end of its year, for the palmarès
  | 'ag_caissier' | 'ag_promoteur' | 'ag_questions';                                    // ag_: the school whose families are late
export type School = {
  accounts: Record<Role, {email: string; password: string}>;
  classes: Record<string, {id: string; ref: string; pupils: string[]; course_labels: string[]}>;
  typed: {class: string; pupil: string; course_label: string; value: number; max: number};
  left_missing: {class: string; pupil: string};
  prefet_classes: string[]; titulaire_proclaims: string[];
  deliberation: {class: string; owes_fees: string; raised: string[]; echec: string; repechage: string; repechage_fail: string};
  model_change: {class: string}; e13: {class: string; percents: Record<string, number>; centre?: string};
  marks: {class: string; pupils: string[]; absent_course: string; paste_course: string; catch_up_course: string; catch_up_pupil: string; conflict_course: string};
  cancel: {proclaim: string; deliberation: string; e13: string; e13_percents: Record<string, number>};
  reprise: {class: string};
  late: {class: string; pupil: string}; move: {from: string; to: string; pupil: string}; primary: {class: string; exam_missed: string};
};
export const school: School = JSON.parse(readFileSync(process.env.ROBOT_ACCOUNTS || 'bulletin-accounts.json', 'utf8'));
const OUT = process.env.ROBOT_OUT || 'robot-bulletins';

type Fixtures = {phone: (role: Role, tag: string) => Promise<Page>};
export const test = base.extend<Fixtures>({
  phone: async ({browser, playwright}, use, testInfo) => {
    const opened: {page: Page; live: number; tag: string}[] = [];
    await use(async (role, tag) => {
      const ctx = await browser.newContext({...testInfo.project.use});
      const page = await ctx.newPage();
      const entry = {page, live: 0, tag}; opened.push(entry); (page as any).__tag = tag;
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

/** The next PDF the click gives — shown in the page, or downloaded as a file (what a phone does): a real PDF, kept. */
export const expectPdf = async (page: Page, what: string, click: () => Promise<unknown>) => {
  (page as any).__what = what;
  const viaFile = page.waitForEvent('download', {timeout: 60_000}).then(async d => {
    const path = await d.path(); const buf = path ? readFileSync(path) : Buffer.alloc(0);
    const dir = join(OUT, (page as any).__tag || 'pdf'); mkdirSync(dir, {recursive: true});
    writeFileSync(join(dir, `dl-${what.replace(/[^\p{L}\p{N}]+/gu, '_').slice(0, 70)}.pdf`), buf);
    return buf;
  });
  const viaPage = page.waitForResponse(r => (r.headers()['content-type'] || '').includes('application/pdf'), {timeout: 60_000})
    .then(r => r.body().catch(() => Buffer.alloc(0)));
  await click();
  // a downloaded file's response has no readable body here: the download itself is the document
  const first = await Promise.any([viaFile, viaPage.then(b => (b.length ? b : viaFile))]);
  expect(first.subarray(0, 5).toString(), `${what} : un vrai PDF`).toBe('%PDF-');
  viaFile.catch(() => undefined); viaPage.catch(() => undefined);
};

/** « Qualité téléphone » of the screen as a person sees it — soft: reported, never stops the scenario. */
export async function phoneQuality(page: Page, screen: string) {
  const m = await page.evaluate(() => {
    const W = document.documentElement.clientWidth;
    const vis = (e: Element) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
    const scope = document.querySelector('.pg') || document.body;
    const small = [...scope.querySelectorAll('button, select, input:not([type=checkbox]):not([type=radio]):not([aria-hidden=true])')].filter(vis)
      .filter(e => e.getBoundingClientRect().height < 40).map(e => (e.getAttribute('aria-label') || (e as HTMLElement).innerText || e.tagName).trim().slice(0, 30));
    const scroller = (el: Element) => { for (let e = el.parentElement; e && e !== document.body; e = e.parentElement) { const ox = getComputedStyle(e).overflowX; if (ox === 'auto' || ox === 'scroll') return true; } return false; };
    const wide = [...scope.querySelectorAll('*')].filter(e => vis(e) && e.getBoundingClientRect().right > W + 1 && !scroller(e))
      .map(e => `${e.tagName.toLowerCase()}.${String((e as HTMLElement).className || '').split(' ')[0]} « ${((e as HTMLElement).innerText || '').trim().slice(0, 30)} »`);
    const piled = [...document.querySelectorAll('[class*="kpis" i]')].filter(vis).filter(g => {        // figure cards: blocks of 2 × 2, never one under the other
      // offsetTop = the place given by the layout. getBoundingClientRect() would add the entry animation (kpiRise,
      // translateY, one delay per card): measured during it, two cards of the same row never have the same top.
      const tops = [...g.children].filter(vis).map(c => (c as HTMLElement).offsetTop);
      return tops.length >= 4 && new Set(tops).size === tops.length;
    }).map(g => String((g as HTMLElement).className));
    return {piled, overflow: document.documentElement.scrollWidth - W, small: [...new Set(small)].slice(0, 6), wide: [...new Set(wide)].slice(-4)};
  });
  expect.soft(m.overflow, `${screen} : rien ne déborde sur le côté du téléphone — dépasse : ${m.wide.join(' | ')}`).toBeLessThanOrEqual(1);
  expect.soft(m.piled, `${screen} : les petites cartes de chiffres vont deux par deux`).toEqual([]);
  expect.soft(m.small, `${screen} : boutons et cases assez grands pour le doigt (≥ 40 px)`).toEqual([]);
}
