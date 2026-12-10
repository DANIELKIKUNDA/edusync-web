// V2 lot 4 — official bulletins, as a real user, local stack + local test accounts only (never staging or production).
// Direction: Pédagogie › Bulletins › a class › results (place, %, non classés) › official bulletins of the class (PDF).
//     cd frontend && node browser-tests/local_pedagogy_lot4.mjs
import {chromium} from '@playwright/test';
import fs from 'node:fs';

const OUT = '../.local/pedagogy_lot4'; fs.mkdirSync(OUT, {recursive: true});
const FX = JSON.parse(fs.readFileSync('../.local/claude-fixtures-edusync_claude_fresh.json', 'utf8'));
const ADMIN = {email: FX.C.users.ADMIN.email, password: FX.C.users.ADMIN.password};
const SIZES = (process.env.EDUSYNC_VIEWPORTS || '390x844,1280x800').split(',').map(v => v.split('x').map(Number));
const R = {flow: []}; const step = (n, ok, d = '') => R.flow.push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' — ' + String(d).replace(/\s+/g, ' ').slice(0, 180) : ''}`);
const b = await chromium.launch({channel: 'msedge'});
try {
  for (const [W, H] of SIZES) {
    const phone = W < 600;
    const ctx = await b.newContext({viewport: {width: W, height: H}, isMobile: phone, hasTouch: phone, acceptDownloads: true});
    const p = await ctx.newPage();
    await p.goto('http://localhost:5180/'); await p.getByLabel('Adresse e-mail').fill(ADMIN.email); await p.getByLabel('Mot de passe', {exact: true}).fill(ADMIN.password);
    await p.getByRole('button', {name: 'Se connecter'}).click(); await p.locator('.es-shell').waitFor({timeout: 40000}); await p.waitForTimeout(2000);
    const nav = p.locator('.es-nav button, .es-bottom button, nav button').filter({hasText: 'Pédagogie'}).locator('visible=true').first();
    if (await nav.isVisible().catch(() => false)) await nav.click();
    else { await p.getByRole('button', {name: 'Tous les modules'}).locator('visible=true').first().click(); await p.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name: 'Pédagogie', exact: true}).click(); }
    await p.locator('.pg').waitFor({timeout: 20000});
    await p.getByRole('tab', {name: 'Bulletins', exact: true}).click(); await p.waitForTimeout(2000);
    const cls = p.locator('.pgb-classes button').filter({hasText: 'Commerciale'}).first();
    step(`${W} : l'onglet Bulletins liste les classes`, await cls.count() === 1);
    await cls.click(); await p.locator('.pgb').waitFor({timeout: 20000}); await p.waitForTimeout(2500);
    const printBtn = p.getByRole('button', {name: /Bulletins officiels de la classe/});
    const note = await p.locator('.pgb-print small').first().innerText();
    step(`${W} : modèle officiel MINEDUC disponible pour la classe`, /Modèle officiel MINEDUC 2024-2025/.test(note), note);
    const stats = await p.locator('.pgb-stats').innerText();
    step(`${W} : statistiques (participants, réussites, échecs, non classés)`, /participants/.test(stats) && /non classés/.test(stats), stats);
    await p.screenshot({path: `${OUT}/bulletins_${W}.png`, fullPage: true});
    const wide = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    step(`${W} : pas de débordement horizontal`, wide <= 1, wide);
    if (W === SIZES[0][0]) {
      const [dl] = await Promise.all([p.waitForEvent('download', {timeout: 60000}), printBtn.click()]);
      const file = await dl.path(); const head = fs.readFileSync(file).subarray(0, 5).toString();
      fs.copyFileSync(file, `${OUT}/bulletins_classe.pdf`);
      step('bulletins de la classe : un vrai PDF téléchargé', head === '%PDF-' && dl.suggestedFilename().endsWith('.pdf'), dl.suggestedFilename());
    }
    await ctx.close();
  }
} finally { await b.close(); }
console.log(JSON.stringify(R, null, 1));
