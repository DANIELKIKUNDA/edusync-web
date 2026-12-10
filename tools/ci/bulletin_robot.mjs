// Robot bulletins (propriétaire, 10/12/2026 : « il faut des vrais tests réels ») — comme une personne, dans un vrai
// navigateur, sur l'école d'essai fictive de bulletin_robot_seed.py :
//   titulaire : Pédagogie › Mes classes › le cours › 1re période › tape la cote qui manque + Entrée ;
//               puis Bulletins › sa classe du primaire › bulletins officiels, liste de proclamation, « Proclamer » ;
//   prefet    : Pédagogie › Bulletins › chaque classe du secondaire › 1re période › bulletins officiels, liste de proclamation,
//               « Proclamer » (et « Proclamer quand même » s'il reste des non classés).
// Chaque PDF reçu est gardé dans <ROBOT_OUT>/<rôle>/ ; le journal dans <ROBOT_OUT>/<rôle>.json pour bulletin_verify.py.
//
//   cd frontend && ROBOT_APP=http://127.0.0.1:5380/ ROBOT_ACCOUNTS=/tmp/bulletin-accounts.json ROBOT_OUT=/tmp/robot-bulletins \
//     node ../tools/ci/bulletin_robot.mjs titulaire
import {createRequire} from 'node:module';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';

const {chromium} = createRequire(join(process.cwd(), 'package.json'))('playwright');   // run from frontend/
const APP = process.env.ROBOT_APP || 'http://127.0.0.1:5380/';
const OUT = process.env.ROBOT_OUT || 'robot-bulletins';
const role = process.argv[2] || 'prefet';
const data = JSON.parse(readFileSync(process.env.ROBOT_ACCOUNTS, 'utf8'));
const acc = data.accounts[role];
const steps = [], errors = [], pdfs = [];
let where = 'connexion', n = 0;
const step = (name, ok, detail = '') => { steps.push({name, ok, detail: String(detail).slice(0, 200)}); console.log(`${ok ? 'PASS' : 'FAIL'} ${role} · ${name}${detail ? ' — ' + detail : ''}`); };

const browser = await chromium.launch(process.env.ROBOT_CHROME ? {executablePath: process.env.ROBOT_CHROME} : {});
const ctx = await browser.newContext({viewport: {width: 1366, height: 900}, locale: 'fr-FR', timezoneId: 'Africa/Lubumbashi', acceptDownloads: true});
const page = await ctx.newPage();
page.on('pageerror', e => errors.push(`${where} : ${String(e).slice(0, 200)}`));
mkdirSync(join(OUT, role), {recursive: true});
const save = (buf, how) => {
  if (!buf?.length) return;
  const name = `${String(++n).padStart(2, '0')}-${where.replace(/[^\p{L}\p{N}]+/gu, '_').slice(0, 60)}.pdf`;
  writeFileSync(join(OUT, role, name), buf); pdfs.push({where, name, how});
};
ctx.on('response', async r => { try { if ((r.headers()['content-type'] || '').includes('application/pdf')) save(await r.body(), new URL(r.url()).pathname); } catch {} });
page.on('download', async d => { try { const p = await d.path(); if (p) save(readFileSync(p), 'téléchargement'); } catch {} });
const shot = async name => page.screenshot({path: join(OUT, role, `${name}.png`), fullPage: false}).catch(() => {});
const wait = ms => page.waitForTimeout(ms);
const count = () => pdfs.length;

async function pedagogy(tab) {
  const nav = page.getByRole('complementary', {name: 'Navigation principale'});
  await nav.getByRole('button', {name: 'Pédagogie', exact: true}).first().click();
  const t = page.getByRole('tablist', {name: 'Pédagogie'}).getByRole('tab', {name: tab, exact: true});
  await t.waitFor({timeout: 30000}); await t.click(); await wait(2500);
}

// One class in « Bulletins »: 1re période, official bulletins, proclamation list, then « Proclamer ».
async function classBulletins(label, proclaim) {
  where = `Bulletins › ${label}`;
  await page.locator('button').filter({hasText: label}).filter({hasText: 'Résultats et bulletins'}).first().click();
  const col = page.locator('label.pgb-col select');
  await col.waitFor({timeout: 30000});
  await col.selectOption('P1'); await wait(2500);
  const before = count();
  const all = page.getByRole('button', {name: /^Bulletins officiels de la classe/});
  await all.waitFor({timeout: 30000});
  for (let i = 0; i < 20 && await all.isDisabled(); i++) await wait(1000);   // the official model is checked first
  where = `${label} › bulletins officiels`; await all.click(); await wait(6000);
  step(`${label} : « Bulletins officiels de la classe » donne un PDF`, count() > before, await all.innerText());
  await page.keyboard.press('Escape').catch(() => {}); await wait(800);
  const list = page.getByRole('button', {name: /^Liste de proclamation/});
  const b2 = count(); where = `${label} › liste de proclamation`; await list.click(); await wait(5000);
  step(`${label} : « Liste de proclamation » donne un PDF`, count() > b2);
  await page.keyboard.press('Escape').catch(() => {}); await wait(800);
  if (proclaim) {
    const go = page.getByRole('button', {name: /^Proclamer — /});
    if (await go.count()) {
      where = `${label} › proclamer`; await go.first().click(); await wait(2500);
      const ask = page.getByRole('alertdialog', {name: 'Proclamer quand même ?'});
      const asked = await ask.isVisible().catch(() => false);
      if (asked) { await ask.getByRole('button', {name: 'Proclamer quand même'}).click(); await wait(3000); }
      step(`${label} : proclamée${asked ? ' (non classés : « Proclamer quand même » demandé)' : ''}`, true);
      await page.keyboard.press('Escape').catch(() => {}); await wait(800);
    } else {
      const done = await page.locator('.pgb-done').count();
      step(`${label} : bouton « Proclamer » présent (période finie)`, done > 0, done ? 'déjà proclamée' : 'introuvable');
    }
  }
  await shot(`${role}-${label.replace(/\W+/g, '_')}`);
  // back to the list of classes
  const back = page.locator('.pgb-head button.pgr-back');
  if (await back.count()) await back.first().click().catch(() => {}); else await pedagogy('Bulletins');
  await wait(1500);
}

try {
  for (let i = 0; ; i++) { try { await page.goto(APP); break; } catch (e) { if (i >= 2) throw e; await wait(3000); } }
  await page.getByPlaceholder('nom@ecole.cd').fill(acc.email);
  await page.locator('input[type=password]').fill(acc.password);
  await page.getByRole('button', {name: 'Se connecter'}).click();
  await page.getByRole('complementary', {name: 'Navigation principale'}).waitFor({timeout: 60000});
  step('connexion', true); await wait(4000);

  if (role === 'titulaire') {
    const t = data.typed;
    where = 'Mes classes'; await pedagogy('Mes classes');
    const card = page.locator('.pt-mine-list > li').filter({hasText: t.class});
    await card.waitFor({timeout: 30000});
    await card.getByRole('button', {name: t.course_label}).first().click(); await wait(2500);
    where = `${t.class} › ${t.course_label}`;
    const tabP1 = page.getByRole('tablist', {name: 'Période'}).getByRole('tab').filter({hasText: 'P1'});
    await tabP1.click(); await wait(2500);
    const tip = page.getByRole('button', {name: 'Compris'}); if (await tip.count()) await tip.click().catch(() => {});
    const cell = page.getByRole('textbox', {name: new RegExp(`^Cote de ${t.pupil}`)});
    await cell.waitFor({timeout: 30000});
    await cell.fill(String(t.value)); await cell.press('Enter'); await wait(3000);
    await shot('titulaire-cote');
    const row = page.locator('.pgr-row').filter({has: cell});
    const cls = await row.getAttribute('class').catch(() => '');
    step(`cote ${t.value}/${t.max} de ${t.pupil} en ${t.course_label} tapée puis Entrée`, !/pgr-error/.test(cls || ''), cls);
    await page.locator('button.pgr-back').click(); await wait(1500);
    where = 'Bulletins'; await pedagogy('Bulletins');
    for (const label of data.titulaire_proclaims) await classBulletins(label, true);   // in primaire the titular proclaims
  } else {
    where = 'Bulletins'; await pedagogy('Bulletins');
    for (const label of data.prefet_classes) await classBulletins(label, true);   // the préfet: secondary classes only
  }
} catch (e) {
  errors.push(`robot arrêté (${where}) : ${String(e).slice(0, 300)}`);
  await shot(`${role}-erreur`);
} finally {
  writeFileSync(join(OUT, `${role}.json`), JSON.stringify({role, steps, pdfs, errors}, null, 1));
  await browser.close();
  console.log(`${role} : ${steps.filter(s => s.ok).length}/${steps.length} étapes · ${pdfs.length} PDF · erreurs ${errors.length}`);
}
