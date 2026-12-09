// Robot PDF (propriétaire, 09/12/2026 : « le robot est comme une personne ») — pour un rôle de l'école d'essai fictive,
// se connecte comme une personne, ouvre chaque écran et chaque onglet du menu, clique chaque bouton « PDF », avec réseau
// puis SANS réseau, et garde chaque PDF reçu dans <ROBOT_OUT>/<rôle>-<en|hors>/ pour pdf_verify.py.
//
//   cd frontend && ROBOT_APP=http://127.0.0.1:5380/ ROBOT_ACCOUNTS=/tmp/robot-accounts.json ROBOT_OUT=/tmp/robot \
//     node ../tools/ci/pdf_robot.mjs gest 90
import {createRequire} from 'node:module';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';

const {chromium} = createRequire(join(process.cwd(), 'package.json'))('playwright');   // run from frontend/
const APP = process.env.ROBOT_APP || 'http://127.0.0.1:5380/';
const OUT = process.env.ROBOT_OUT || 'robot-pdf';
const role = process.argv[2] || 'gest', prep = Number(process.argv[3] || 90);
const acc = JSON.parse(readFileSync(process.env.ROBOT_ACCOUNTS, 'utf8')).accounts[role];
const clean = s => s.replace(/\s+/g, ' ').trim();
let mode = 'en', where = 'Accueil', n = 0;
const seen = new Set(), log = [], errors = [];

const browser = await chromium.launch(process.env.ROBOT_CHROME ? {executablePath: process.env.ROBOT_CHROME} : {});   // local PC: the installed Chrome
const ctx = await browser.newContext({viewport: {width: 1440, height: 900}, locale: 'fr-FR', timezoneId: 'Africa/Lubumbashi',
  acceptDownloads: true, serviceWorkers: 'allow'});
const page = await ctx.newPage();
page.on('pageerror', e => errors.push(`${mode} · ${where} : ${String(e).slice(0, 200)}`));

const save = (buf, how) => {
  if (!buf?.length) return;   // the response of a downloaded file has no body here: the download itself is kept
  const dir = join(OUT, `${role}-${mode}`); mkdirSync(dir, {recursive: true});
  const name = `${String(++n).padStart(3, '0')}-${where.replace(/[^\p{L}\p{N}]+/gu, '_').slice(0, 60)}.pdf`;
  writeFileSync(join(dir, name), buf); log.push({mode, where, name, how});
};
ctx.on('response', async r => {   // PDF served by the API (online)
  try { if ((r.headers()['content-type'] || '').includes('application/pdf')) save(await r.body(), new URL(r.url()).pathname); } catch {}
});
page.on('download', async d => {  // PDF downloaded (offline copies made on the device)
  try { const p = await d.path(); if (p) save(readFileSync(p), 'téléchargement ' + d.suggestedFilename()); } catch {}
});
ctx.on('page', async p => {       // PDF opened in a new tab as a blob (made on the device)
  try {
    await p.waitForLoadState().catch(() => {});
    if (p.url().startsWith('blob:')) {
      const b64 = await p.evaluate(async u => { const a = new Uint8Array(await (await fetch(u)).arrayBuffer()); let s = ''; for (const x of a) s += String.fromCharCode(x); return btoa(s); }, p.url());
      save(Buffer.from(b64, 'base64'), 'onglet');
    }
    await p.close();
  } catch {}
});

// The PDF shown in EduSync's own viewer (an iframe on a blob: address, as a person sees it): read its bytes.
async function viewed() {
  const docs = await page.evaluate(async () => {
    const out = [];
    for (const f of document.querySelectorAll('iframe[src^="blob:"]')) {
      try { const a = new Uint8Array(await (await fetch(f.src.split('#')[0])).arrayBuffer()); let s = ''; for (const x of a) s += String.fromCharCode(x); out.push(btoa(s)); } catch {}
    }
    return out;
  }).catch(() => []);
  for (const b64 of docs) save(Buffer.from(b64, 'base64'), 'visionneuse');
}

async function crawl() {
  const nav = page.getByRole('complementary', {name: 'Navigation principale'});
  const screens = (await nav.getByRole('button').allInnerTexts()).map(clean).filter(t => t && !/déconnex|réduire|menu|accès/i.test(t));
  const tabSel = '[role=tab], [role=tablist] button, .checkoutSubtabs button, .tabs button, .subTabs button, .segmented button';
  const pdfs = async () => {
    const bs = page.locator('button:visible, a:visible').filter({hasText: /PDF/}); const k = await bs.count();
    for (let i = 0; i < k; i++) {
      const b = bs.nth(i), t = clean(await b.innerText().catch(() => ''));
      const id = mode + where + t + i; if (!t || t.length > 40 || seen.has(id)) continue; seen.add(id);
      await b.click({timeout: 3000}).catch(() => {}); await page.waitForTimeout(3500); await viewed();
      await page.keyboard.press('Escape').catch(() => {});
    }
  };
  for (const s of screens) {
    where = s; await nav.getByRole('button', {name: s, exact: true}).first().click().catch(() => {}); await page.waitForTimeout(2500); await pdfs();
    const tabs = [...new Set((await page.locator(tabSel).allInnerTexts()).map(clean).filter(t => t && t.length < 50))];
    for (const t of tabs) {
      where = `${s} › ${t}`; await page.locator(tabSel).filter({hasText: t}).first().click({timeout: 3000}).catch(() => {});
      await page.waitForTimeout(2500); await pdfs();
    }
  }
  return screens.length;
}

let screens = {en: 0, hors: 0};
try {
  // The app may reload itself once on its first start (new version installed): open again instead of stopping.
  for (let i = 0; ; i++) { try { await page.goto(APP); break; } catch (e) { if (i >= 2) throw e; await page.waitForTimeout(3000); } }
  await page.getByPlaceholder('nom@ecole.cd').fill(acc.email);
  await page.locator('input[type=password]').fill(acc.password);
  await page.getByRole('button', {name: 'Se connecter'}).click();
  await page.getByRole('complementary', {name: 'Navigation principale'}).waitFor({timeout: 60000});
  await page.waitForTimeout(prep * 1000);              // the device keeps its pages for offline use
  screens.en = await crawl();
  mode = 'hors'; where = 'Accueil'; await ctx.setOffline(true); await page.waitForTimeout(1500); seen.clear();
  screens.hors = await crawl();
} catch (e) {
  errors.push(`robot arrêté (${mode} · ${where}) : ${String(e).slice(0, 300)}`);
  mkdirSync(OUT, {recursive: true}); await page.screenshot({path: join(OUT, `${role}-erreur.png`)}).catch(() => {});
} finally {
  const count = m => log.filter(x => x.mode === m).length;
  writeFileSync(join(OUT, `${role}.json`), JSON.stringify({role, screens, pdf: {en: count('en'), hors: count('hors')}, log, errors}, null, 1));
  await browser.close();
  console.log(`${role} : ${screens.en} écrans · PDF avec réseau ${count('en')} · sans réseau ${count('hors')} · erreurs ${errors.length}`);
}
