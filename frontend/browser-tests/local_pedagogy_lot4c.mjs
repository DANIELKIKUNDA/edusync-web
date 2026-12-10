// V2 lot 4c — « Le bulletin de cette année est arrivé », as the direction, local stack + local test accounts only.
// Bulletins › a class › the button › the dialog (lines of the bulletin) › change one course › « Ce qui change » shows it
// with the marks to convert › cancel (the local test data stay as they are). Measures at 390 and 1280.
//     cd frontend && node browser-tests/local_pedagogy_lot4c.mjs
import {chromium} from '@playwright/test';
import fs from 'node:fs';

const OUT = '../.local/pedagogy_lot4'; fs.mkdirSync(OUT, {recursive: true});
const FX = JSON.parse(fs.readFileSync('../.local/claude-fixtures-edusync_claude_fresh.json', 'utf8'));
const ADMIN = {email: FX.C.users.ADMIN.email, password: FX.C.users.ADMIN.password};
const R = {flow: []}; const step = (n, ok, d = '') => R.flow.push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' — ' + String(d).replace(/\s+/g, ' ').slice(0, 180) : ''}`);
const b = await chromium.launch({channel: 'msedge'});
try {
  for (const [W, H] of [[390, 844], [1280, 800]]) {
    const phone = W < 600;
    const ctx = await b.newContext({viewport: {width: W, height: H}, isMobile: phone, hasTouch: phone});
    const p = await ctx.newPage();
    await p.goto('http://localhost:5180/'); await p.getByLabel('Adresse e-mail').fill(ADMIN.email); await p.getByLabel('Mot de passe', {exact: true}).fill(ADMIN.password);
    await p.getByRole('button', {name: 'Se connecter'}).click(); await p.locator('.es-shell').waitFor({timeout: 40000}); await p.waitForTimeout(2000);
    const nav = p.locator('.es-nav button, .es-bottom button, nav button').filter({hasText: 'Pédagogie'}).locator('visible=true').first();
    if (await nav.isVisible().catch(() => false)) await nav.click();
    else { await p.getByRole('button', {name: 'Tous les modules'}).locator('visible=true').first().click(); await p.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: 'Pédagogie', exact: true}).click(); }
    await p.locator('.pg').waitFor({timeout: 20000});
    await p.getByRole('tab', {name: 'Bulletins', exact: true}).click(); await p.waitForTimeout(1500);
    await p.locator('.pgb-classes button').filter({hasText: 'Commerciale'}).first().click(); await p.locator('.pgb').waitFor({timeout: 20000}); await p.waitForTimeout(2000);
    const arrived = p.getByRole('button', {name: 'Le bulletin de cette année est arrivé'});
    step(`${W} : la direction voit « Le bulletin de cette année est arrivé »`, await arrived.count() === 1);
    await arrived.click(); await p.locator('.pmc').waitFor({timeout: 20000}); await p.waitForTimeout(1200);
    const rows = await p.locator('.pmc .pp-lines > li').count();
    step(`${W} : les cours du bulletin en service sont recopiés (${rows})`, rows >= 18, rows);
    const droit = p.locator('.pmc .pp-lines > li').filter({hasText: 'Droit'}).first();
    await droit.locator('input[type=number]').first().fill('30'); await droit.getByRole('button', {name: 'Enregistrer'}).click(); await p.waitForTimeout(2000);
    const diffs = await p.locator('.pmc-diffs').innerText().catch(() => '');
    step(`${W} : « Ce qui change » : Droit, pondération changée`, /Pondération changée/.test(diffs) && /Droit/.test(diffs), diffs);
    await p.screenshot({path: `${OUT}/model_change_${W}.png`, fullPage: true});
    const wide = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    step(`${W} : pas de débordement horizontal`, wide <= 1, wide);
    await p.getByRole('button', {name: 'Annuler ce changement'}).click(); await p.waitForTimeout(500);
    await p.getByRole('button', {name: 'Annuler le changement'}).click(); await p.waitForTimeout(1500);
    step(`${W} : annuler (rien n'est modifié)`, await p.locator('.pmc').count() === 0);
    await ctx.close();
  }
} finally { await b.close(); }
console.log(JSON.stringify(R, null, 1));
