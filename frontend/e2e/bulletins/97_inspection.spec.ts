// The inspector (owner, 02/01/2027: « connecte-toi avec tous les comptes, regarde l'interface, surtout les enseignants ») : every module and
// every tab of every role of the teaching side, on a small phone and on a computer, after the year has been played. What a person would call
// a defect is written down with a picture: an error said, a request refused, a screen that never ends loading, a word of the machine, a
// button too small, a thing cut. Played on demand (workflow « Robot bulletins », grep « . » for the whole year then this, or « inspection »).
import {test, expect, school, type Role} from './fixtures';
import {mkdirSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import type {Browser, Page} from '@playwright/test';
import {LoginPage} from './pages/login';

const OUT = join(process.env.ROBOT_OUT || 'robot-bulletins', 'inspection');
const ROLES: Role[] = ['titulaire', 'pr_titulaire', 'pa_prof', 'pl_teacher', 'prefet', 'discipline', 'pr_etudes', 'pl_prefet', 'admin'];
const SIZES = [{name: 'telephone', width: 360, height: 740, touch: true}, {name: 'ordinateur', width: 1366, height: 800, touch: false}] as const;
type Found = {role: string; size: string; screen: string; kind: string; what: string};
const slug = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);

/** What a person sees wrong, without knowing the program. */
const look = (page: Page, touch: boolean) => page.evaluate(touch_ => {
  const W = document.documentElement.clientWidth, out: [string, string][] = [];
  const seen = (e: Element) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0; };
  const text = (e: Element) => ((e as HTMLElement).innerText || '').trim().replace(/\s+/g, ' ');
  const slides = (el: Element) => { for (let e: Element | null = el.parentElement; e && e !== document.body; e = e.parentElement) if (['auto', 'scroll', 'hidden', 'clip'].includes(getComputedStyle(e).overflowX)) return true; return false; };
  const all = [...document.body.querySelectorAll('*')].filter(seen);
  if (document.documentElement.scrollWidth > W + 1) out.push(['deborde', all.filter(e => e.getBoundingClientRect().right > W + 1 && !slides(e)).slice(-3).map(e => `${e.tagName.toLowerCase()} « ${text(e).slice(0, 40)} »`).join(' | ')]);
  const body = text(document.body);
  for (const m of body.match(/\b(undefined|NaN|null|Invalid Date|\[object Object\]|[A-Z]{3,}_[A-Z_]{3,})\b/g) ?? []) out.push(['mot-machine', m]);
  for (const m of body.match(/(Une erreur inattendue[^.]*|Référence : \w+|Internal Server Error|Impossible de charger[^.]*)/g) ?? []) out.push(['erreur-affichee', m]);
  for (const e of all.filter(x => x.matches('button, a[href], [role=button], [role=tab], select, input:not([type=hidden])'))) {
    const r = e.getBoundingClientRect(), name = (e.getAttribute('aria-label') || text(e) || e.getAttribute('title') || e.getAttribute('placeholder') || e.textContent?.trim() /* inside a closed « details », innerText is empty */ || '').slice(0, 40);
    const label = name || (e as HTMLInputElement).labels?.[0]?.innerText || e.getAttribute('aria-labelledby');
    if (!label) out.push(['sans-nom', `${e.tagName.toLowerCase()}.${String((e as HTMLElement).className).split(' ')[0]}`]);
    if (touch_ && r.height < 40 && !e.matches('input[type=checkbox], input[type=radio], p a, li a, span a')) out.push(['trop-petit', `${label || e.tagName} (${Math.round(r.height)} px)`]);
  }
  for (const e of all.filter(x => x.children.length === 0 && text(x).length > 2)) {
    const s = getComputedStyle(e), h = e as HTMLElement;
    if (parseFloat(s.fontSize) < 11) out.push(['ecriture-minuscule', `${text(e).slice(0, 40)} (${s.fontSize})`]);
    if (s.overflow === 'hidden' && s.textOverflow === 'ellipsis' && h.scrollWidth > h.clientWidth + 2) out.push(['texte-coupe', text(e).slice(0, 60)]);
  }
  if ([...document.querySelectorAll('[aria-busy=true], .es-skeleton')].some(seen)) out.push(['charge-toujours', '']);
  return out;
}, touch);

async function enter(browser: Browser, role: Role, size: typeof SIZES[number]) {
  const ctx = await browser.newContext({viewport: {width: size.width, height: size.height}, hasTouch: size.touch, isMobile: size.touch, deviceScaleFactor: 1, locale: 'fr-FR', timezoneId: 'Africa/Lubumbashi', baseURL: process.env.ROBOT_APP || 'http://127.0.0.1:5380/'});
  const page = await ctx.newPage();
  await new LoginPage(page).signIn(school.accounts[role]);
  return page;
}
/** The modules of the menu, by their names. */
async function modules(page: Page, size: typeof SIZES[number]): Promise<string[]> {
  if (!size.touch) return (await page.getByRole('complementary', {name: 'Navigation principale'}).getByRole('button').allInnerTexts()).map(t => t.trim().split('\n')[0]).filter(Boolean);
  await page.getByRole('button', {name: 'Tous les modules'}).click();
  const menu = page.getByRole('dialog', {name: 'Menu EduSync'}), names = (await menu.getByRole('button').allInnerTexts()).map(t => t.trim().split('\n')[0]).filter(Boolean);
  await page.keyboard.press('Escape');
  return names;
}
async function go(page: Page, size: typeof SIZES[number], name: string) {
  if (!size.touch) return page.getByRole('complementary', {name: 'Navigation principale'}).getByRole('button', {name}).first().click();
  await page.getByRole('button', {name: 'Tous les modules'}).click();
  await page.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name}).first().click();
}
const NOT_A_SCREEN = /déconnecter|changer d|fermer|profil|préférences|sécurité|installer|réduire|agrandir|^[a-zé]{1,2}$/i;

for (const size of SIZES) for (const role of ROLES) {
  test(`inspection — ${role} sur ${size.name}`, async ({browser}) => {
    test.skip(!process.env.ROBOT_CAPTURES, 'à la demande seulement');
    test.setTimeout(12 * 60_000);
    const page = await enter(browser, role, size), found: Found[] = [], dir = join(OUT, size.name, role);
    mkdirSync(dir, {recursive: true});
    let screen = 'Accueil', n = 0;
    const deeper = new Set<string>();
    const note = (kind: string, what: string) => { if (!found.some(f => f.screen === screen && f.kind === kind && f.what === what)) found.push({role, size: size.name, screen, kind, what}); };
    page.on('pageerror', e => note('programme', String(e).slice(0, 200)));
    page.on('response', r => { const at = new URL(r.url()); if (r.status() >= 400 && at.pathname.startsWith('/api/')) note(r.status() >= 500 ? 'serveur' : 'refus', `${r.status()} ${r.request().method()} ${at.pathname.replace(/[0-9a-f]{8}-[0-9a-f-]{27}/g, '…')}`); });
    const snap = async () => {
      await page.waitForLoadState('networkidle', {timeout: 8000}).catch(() => undefined); await page.waitForTimeout(700);
      for (const [kind, what] of await look(page, size.touch)) note(kind, what);
      await page.screenshot({path: join(dir, `${String(++n).padStart(2, '0')}-${slug(screen)}.jpg`), type: 'jpeg', quality: 60, fullPage: true}).catch(() => undefined);
    };
    await snap();
    for (const module of [...new Set(await modules(page, size))].filter(m => !NOT_A_SCREEN.test(m))) {
      screen = module;
      try { await go(page, size, module); } catch { note('inaccessible', 'le menu ne l’ouvre pas'); await page.keyboard.press('Escape'); continue; }
      await snap();
      const tabs = page.locator('main').getByRole('tab'), names = (await tabs.allInnerTexts()).map(t => t.trim()).filter(Boolean).slice(0, 16);
      for (const name of names) {
        screen = `${module} › ${name}`;
        const tab = page.locator('main').getByRole('tab', {name, exact: true}).first();
        if (!await tab.isVisible().catch(() => false)) continue;
        try { await tab.click({timeout: 6000}); } catch { note('inaccessible', 'l’onglet ne s’ouvre pas'); continue; }
        await snap();
        // one class further, as a person would touch it: reading screens only
        if (!['Mes classes', 'Bulletins', 'Suivi des cotes'].includes(name) || deeper.has(name)) continue;
        deeper.add(name);
        for (const step of ['une classe', 'un cours']) {
          const next = page.locator('main').getByRole('button').filter({hasText: step === 'une classe' ? /^\s*\d+(re|e|ère|ème) / : /(Religion|Français|Anglais|Math|Expression|Droit)/i}).first();
          if (!await next.isVisible().catch(() => false)) break;
          screen = `${module} › ${name} › ${step}`;
          if (await next.isDisabled()) continue; // a teacher's only class is already open
          try { await next.click({timeout: 6000}); } catch { note('inaccessible', 'ne s’ouvre pas'); break; }
          await snap();
          if (name !== 'Mes classes') break;
        }
        await go(page, size, module).catch(() => undefined);
      }
    }
    writeFileSync(join(dir, 'constats.json'), JSON.stringify(found, null, 1));
    await page.context().close();
    expect.soft(found.filter(f => ['programme', 'serveur', 'erreur-affichee', 'mot-machine', 'inaccessible', 'charge-toujours'].includes(f.kind)), `${role} sur ${size.name}`).toEqual([]);
    expect(n).toBeGreaterThan(1);
  });
}
