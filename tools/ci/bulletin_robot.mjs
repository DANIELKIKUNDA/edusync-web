// Robot bulletins (propriétaire, 10/12/2026 : « il faut un vrai robot qui fait tout, même la délibération, le E13, la
// qualité du bulletin ; il doit jouer tous les cas prévus dans le système ») — comme une personne, dans un vrai navigateur,
// sur l'école d'essai fictive de bulletin_robot_seed.py, en quatre temps comme dans une école :
//   titulaire 1 : tape à l'écran la cote qui manque (1re A) ; imprime et proclame sa classe du primaire ;
//                 fixe les points E13 de la 4e, refait les bulletins, imprime la fiche E13 et les bulletins ;
//   prefet 1    : imprime et proclame la 1re CG A (« Proclamer quand même ») ; recopie le nouveau bulletin de l'État pour
//                 la 3e (« Le bulletin de cette année est arrivé ») et l'applique ; 1re délibération de la 2e : critères de
//                 la classe et règle financière, aperçu, un échec et un repêchage décidés par le conseil, validation ;
//   titulaire 2 : « Repêchages à encoder » : tape le % de chaque repêchage ;
//   prefet 2    : valide la 2e délibération ; imprime les bulletins de la 2e (repêchage sur la page de l'État).
// Chaque PDF reçu est gardé dans <ROBOT_OUT>/<rôle>-<temps>/ ; le journal dans <ROBOT_OUT>/<rôle>-<temps>.json.
//
//   cd frontend && ROBOT_APP=http://127.0.0.1:5380/ ROBOT_ACCOUNTS=/tmp/bulletin-accounts.json ROBOT_OUT=/tmp/robot-bulletins \
//     node ../tools/ci/bulletin_robot.mjs titulaire 1
import {createRequire} from 'node:module';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';

const {chromium} = createRequire(join(process.cwd(), 'package.json'))('playwright');   // run from frontend/
const APP = process.env.ROBOT_APP || 'http://127.0.0.1:5380/';
const OUT = process.env.ROBOT_OUT || 'robot-bulletins';
const role = process.argv[2] || 'prefet', phase = process.argv[3] || '1', tag = `${role}-${phase}`;
const data = JSON.parse(readFileSync(process.env.ROBOT_ACCOUNTS, 'utf8'));
const acc = data.accounts[role];
const steps = [], errors = [], pdfs = [], network = [];
let where = 'connexion', n = 0;
const step = (name, ok, detail = '') => { steps.push({name, ok: !!ok, detail: String(detail).slice(0, 200)}); console.log(`${ok ? 'PASS' : 'FAIL'} ${tag} · ${name}${detail ? ' — ' + detail : ''}`); };

const browser = await chromium.launch(process.env.ROBOT_CHROME ? {executablePath: process.env.ROBOT_CHROME} : {});
const ctx = await browser.newContext({viewport: {width: 1366, height: 900}, locale: 'fr-FR', timezoneId: 'Africa/Lubumbashi', acceptDownloads: true});
const page = await ctx.newPage();
// React tracer (10/12/2026): at every commit, the « data » of the class page (component with `item` + `canChangeModel`) —
// does the answer ever reach the screen, and does it disappear afterwards?
await ctx.addInitScript(() => {
  let last = '';
  const summary = root => {
    const stack = [root.current]; let n = 0;
    while (stack.length && n++ < 20000) { const f = stack.pop(); if (!f) continue;
      if (f.memoizedProps && typeof f.memoizedProps === 'object' && 'item' in f.memoizedProps && 'canChangeModel' in f.memoizedProps) {
        let h = f.memoizedState; const v = [];
        for (let i = 0; h && i < 10; i++, h = h.next) v.push(h.memoizedState);
        const t = x => x === null ? 'null' : x === undefined ? 'undefined' : typeof x === 'object' ? (Array.isArray(x) ? 'tableau' : Object.keys(x).slice(0, 3).join('/')) : JSON.stringify(x);
        let id = f._robotId; if (!id) { id = f._robotId = Math.random().toString(36).slice(2, 6); if (f.alternate) f.alternate._robotId = id; }
        return `instance ${id} · classe ${f.memoizedProps.item?.label} · colonne ${v[1]} · résultats ${t(v[2])} · dispo ${t(v[3])} · erreur ${JSON.stringify(v[4])} · manquantes ${t(v[6])} · donner ${t(v[7])} · proclamation ${t(v[8])} · délib ${v[9]}`;
      }
      if (f.sibling) stack.push(f.sibling); if (f.child) stack.push(f.child); }
    return 'pas de page de classe';
  };
  const hook = window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {renderers: new Map(), supportsFiber: true, isDisabled: false, checkDCE() {},
    inject(r) { const id = this.renderers.size + 1; this.renderers.set(id, r); return id; },
    onScheduleFiberRoot() {}, onCommitFiberUnmount() {}, onPostCommitFiberRoot() {},
    onCommitFiberRoot(_id, root) { try { const s = summary(root); if (s !== last) { last = s; console.debug('REACT ' + s); } } catch (e) { console.debug('REACT erreur ' + e); } }};
  void hook;
});
// Tracer: when does the page READ each API answer (json / text)? A page « loading » with its answer received says where.
await ctx.addInitScript(() => {
  for (const k of ['json', 'text']) {
    const orig = Response.prototype[k];
    Response.prototype[k] = function () {
      const u = (this.url || '').replace(location.origin, ''); const t0 = performance.now(); const p = orig.call(this);
      if (u.includes('/api/') && !u.includes('/live/') && !u.includes('/stream')) {
        console.debug(`LECTURE ${k} début ${u}`);
        p.then(() => console.debug(`LECTURE ${k} fin ${Math.round(performance.now() - t0)}ms ${u}`), e => console.debug(`LECTURE ${k} erreur ${u} ${e}`));
      }
      return p;
    };
  }
});
page.on('pageerror', e => errors.push(`${where} : ${String(e).slice(0, 200)}`));
const consoleErrors = [];
const reads = [];
page.on('console', m => { const t = m.text();
  if (t.startsWith('LECTURE')) { reads.push(`${where} · ${t.slice(0, 160)}`); return; }
  if (t.startsWith('REACT')) { reads.push(`${where} · ${t.slice(0, 200)}`); console.log(`${tag} · ${t.slice(0, 200)}`); return; }
  if (['error', 'warning'].includes(m.type())) consoleErrors.push(`${where} · ${m.type()} : ${t.slice(0, 200)}`); });
// Does the device storage (IndexedDB, used for offline copies) answer? A blocked storage held every page back (10/12/2026).
const storageProbe = () => page.evaluate(() => new Promise(res => {
  const t0 = Date.now(); const timer = setTimeout(() => res('IndexedDB : pas de réponse en 5 s'), 5000);
  try { const r = indexedDB.open('robot-probe', 1); r.onsuccess = () => { clearTimeout(timer); r.result.close(); res(`IndexedDB : répond en ${Date.now() - t0} ms`); };
    r.onerror = () => { clearTimeout(timer); res('IndexedDB : erreur ' + r.error); }; r.onblocked = () => res('IndexedDB : bloqué'); } catch (e) { res('IndexedDB : ' + e); }
})).catch(e => 'IndexedDB : ' + e);
const DIR = join(OUT, tag); mkdirSync(DIR, {recursive: true});
const save = (buf, how) => {
  if (!buf?.length) return;
  const name = `${String(++n).padStart(2, '0')}-${where.replace(/[^\p{L}\p{N}]+/gu, '_').slice(0, 70)}.pdf`;
  writeFileSync(join(DIR, name), buf); pdfs.push({where, name, how});
};
ctx.on('response', async r => { try { if ((r.headers()['content-type'] || '').includes('application/pdf')) save(await r.body(), new URL(r.url()).pathname); } catch {} });
page.on('download', async d => { try { const p = await d.path(); if (p) save(readFileSync(p), 'téléchargement'); } catch {} });
// Every API request is noted (path, status, duration): a screen that stays « loading » says which request never came back.
const pending = new Map(), done = [];
const short = u => { try { const x = new URL(u); return x.pathname.replace(/[0-9a-f]{8}-[0-9a-f-]{27}/g, ':id') + (x.search ? '?…' : ''); } catch { return u; } };
let live = 0;
page.on('request', r => { if (r.url().includes('/api/')) pending.set(r, Date.now()); if (r.url().includes('/live/stream')) live++; });
page.on('requestfinished', async r => { if (!pending.has(r)) return; const t = Date.now() - pending.get(r); pending.delete(r);
  const st = (await r.response().catch(() => null))?.status(); done.push(`${st} ${t}ms ${r.method()} ${short(r.url())}`); });
page.on('requestfailed', r => { if (!pending.has(r)) return; pending.delete(r); done.push(`ÉCHEC ${r.failure()?.errorText} ${r.method()} ${short(r.url())}`); });
const netReport = () => ({pending: [...pending.entries()].map(([r, t]) => `${Math.round((Date.now() - t) / 1000)}s ${r.method()} ${short(r.url())}`),
  last: done.slice(-25)});
// The state the class page really holds (React hooks of the component that has `item` and `canChangeModel`), read at the
// moment of a blockage: says whether the answer reached the screen's state.
const reactState = () => page.evaluate(() => {
  const el = document.querySelector('.pgb-head'); if (!el) return 'pas de .pgb-head';
  const key = Object.keys(el).find(k => k.startsWith('__reactFiber')); let f = key ? el[key] : null;
  while (f && !(f.memoizedProps && 'item' in f.memoizedProps && 'canChangeModel' in f.memoizedProps)) f = f.return;
  if (!f) return 'composant introuvable';
  const out = []; let h = f.memoizedState, i = 0;
  while (h && i < 30) { const v = h.memoizedState; const q = h.queue;
    out.push(`${i}:${v === null ? 'null' : Array.isArray(v) ? 'tableau' : typeof v === 'object' ? (v && 'results' in v ? `RÉSULTATS(${v.results.length})` : Object.keys(v).slice(0, 4).join('/')) : JSON.stringify(v).slice(0, 30)}${q && q.pending ? ' (mise à jour en attente)' : ''}`);
    h = h.next; i++; }
  let mounted = true; let g = f; while (g.return) g = g.return;
  return `montage ${f.alternate ? 'double' : 'simple'} · hooks : ${out.join(' ; ')}`;
}).catch(e => 'lecture impossible : ' + e);
const shot = async name => page.screenshot({path: join(DIR, `${name.replace(/[^\p{L}\p{N}]+/gu, '_')}.png`), fullPage: true}).catch(() => {});
const wait = ms => page.waitForTimeout(ms);
const count = () => pdfs.length;
const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// One scenario never stops the others: a failure is written down (with a screenshot) and the robot goes on.
async function scenario(name, run) {
  try { await run(); } catch (e) {
    step(`${name} — arrêté`, false, String(e).split('\n')[0]); errors.push(`${name} : ${String(e).slice(0, 300)}`); await shot(`erreur-${name}`);
    const net = {...netReport(), storage: await storageProbe(), console: consoleErrors.slice(-8), reads: reads.filter(r => /pedagogy|REACT/.test(r)).slice(-30), dom: await page.evaluate(() => (document.querySelector('.pgb, .pg') || document.body).innerText.slice(0, 400)).catch(e => String(e)), state: await reactState()}; network.push({scenario: name, ...net});
    console.log(`RÉSEAU ${tag} · ${name} — en attente : ${net.pending.join(' | ') || 'aucune'} — dernières : ${net.last.slice(-12).join(' | ')} — ${net.storage} — console : ${net.console.join(' | ') || 'rien'}
  LECTURES : ${net.reads.join(' | ')}
  ÉTAT : ${net.state}
  ÉCRAN : ${String(net.dom).replace(/\s+/g, ' ')}`);
  }
}

async function pedagogy(tab) {
  const nav = page.getByRole('complementary', {name: 'Navigation principale'});
  await nav.getByRole('button', {name: 'Pédagogie', exact: true}).first().click();
  const t = page.getByRole('tablist', {name: 'Pédagogie'}).getByRole('tab', {name: tab, exact: true});
  await t.waitFor({timeout: 30000}); await t.click(); await wait(2500);
}
async function openClass(label) {
  // a class (or the deliberation) may still be open: back to the list of classes first, as a person would
  for (let i = 0; i < 3; i++) {
    const back = page.locator('.pgb-head button.pgr-back');
    if (!(await back.count())) break;
    await back.first().click().catch(() => {}); await wait(1500);
  }
  await pedagogy('Bulletins');
  where = `Bulletins › ${label}`;
  await page.locator('button').filter({hasText: 'Résultats et bulletins'}).filter({has: page.locator('b', {hasText: new RegExp(`^${esc(label)}$`)})}).first().click();
  await page.locator('label.pgb-col select').waitFor({timeout: 90000}); await wait(1500);
}
async function printClass(label, what = 'bulletins officiels') {
  const all = page.getByRole('button', {name: /^Bulletins officiels de la classe/});
  await all.waitFor({timeout: 90000});
  for (let i = 0; i < 25 && await all.isDisabled(); i++) await wait(1000);   // the official model is checked first
  const before = count(); where = `${label} › ${what}`; await all.click(); await wait(7000);
  step(`${label} : « Bulletins officiels de la classe » donne un PDF (${what})`, count() > before, await all.innerText());
  await page.keyboard.press('Escape').catch(() => {}); await wait(800);
}

// 1re période of one class: official bulletins, proclamation list, then « Proclamer » (and « quand même »).
async function proclaimClass(label) {
  await openClass(label);
  await page.locator('label.pgb-col select').selectOption('P1'); await wait(2500);
  await printClass(label, 'bulletins 1re période');
  const list = page.getByRole('button', {name: /^Liste de proclamation/});
  const b2 = count(); where = `${label} › liste de proclamation`; await list.click(); await wait(5000);
  step(`${label} : « Liste de proclamation » donne un PDF`, count() > b2);
  await page.keyboard.press('Escape').catch(() => {}); await wait(800);
  const go = page.getByRole('button', {name: /^Proclamer — /});
  if (await go.count()) {
    where = `${label} › proclamer`; await go.first().click(); await wait(2500);
    const ask = page.getByRole('alertdialog', {name: 'Proclamer quand même ?'});
    const asked = await ask.isVisible().catch(() => false);
    if (asked) { await ask.getByRole('button', {name: 'Proclamer quand même'}).click(); await wait(3000); }
    const done = await page.locator('.pgb-done').count();
    step(`${label} : proclamée${asked ? ' (non classés : « Proclamer quand même » demandé)' : ''}`, done > 0);
  } else step(`${label} : bouton « Proclamer » présent (période finie)`, false, 'introuvable');
  await shot(`${label}-proclamation`);
}

async function typeMissingMark() {
  const t = data.typed;
  where = 'Mes classes'; await pedagogy('Mes classes');
  const card = page.locator('.pt-mine-list > li').filter({hasText: t.class});
  await card.waitFor({timeout: 30000});
  await card.getByRole('button', {name: t.course_label}).first().click(); await wait(2500);
  where = `${t.class} › ${t.course_label}`;
  await page.getByRole('tablist', {name: 'Période'}).getByRole('tab').filter({hasText: 'P1'}).click(); await wait(2500);
  const tip = page.getByRole('button', {name: 'Compris'}); if (await tip.count()) await tip.click().catch(() => {});
  const cell = page.getByRole('textbox', {name: new RegExp(`^Cote de ${t.pupil}`)});
  await cell.waitFor({timeout: 30000});
  await cell.fill(String(t.value)); await cell.press('Enter'); await wait(3000);
  await shot('cote-tapee');
  const cls = await page.locator('.pgr-row').filter({has: cell}).getAttribute('class').catch(() => '');
  step(`cote ${t.value}/${t.max} de ${t.pupil} en ${t.course_label} tapée puis Entrée`, !/pgr-error/.test(cls || ''), cls);
  await page.locator('button.pgr-back').click(); await wait(1500);
}

async function e13() {
  const {class: label, percents} = data.e13;
  await openClass(label);
  where = `${label} › E13`;
  const panel = page.getByRole('region', {name: 'Points E13'}).or(page.locator('section.pgb-e13'));
  await panel.first().waitFor({timeout: 30000});
  for (const [pupil, pc] of Object.entries(percents)) await panel.first().getByLabel(new RegExp(`^Pourcentage E13 de ${pupil}`)).fill(String(pc));
  await page.getByRole('button', {name: 'Refaire les bulletins avec ces pourcentages'}).click(); await wait(800);
  await page.getByRole('alertdialog', {name: 'Refaire les bulletins'}).getByRole('button', {name: /Oui, refaire les bulletins/}).click();
  await page.getByRole('button', {name: 'Fiche E13'}).waitFor({timeout: 60000});
  step(`${label} : points E13 appliqués (${Object.values(percents).join(', ')} %)`, true);
  const b = count(); where = `${label} › fiche E13`; await page.getByRole('button', {name: 'Fiche E13'}).click(); await wait(5000);
  step(`${label} : « Fiche E13 » donne un PDF`, count() > b);
  await shot(`${label}-e13`);
  await printClass(label, 'bulletins après E13');
}

async function modelChange() {
  const label = data.model_change.class;
  await openClass(label);
  where = `${label} › nouveau bulletin de l'État`;
  await page.getByRole('button', {name: 'Le bulletin de cette année est arrivé'}).click();
  const dlg = page.getByRole('dialog').filter({hasText: 'Le bulletin de cette année est arrivé'});
  await dlg.locator('ol.pp-lines > li').first().waitFor({timeout: 30000});
  const first = dlg.locator('ol.pp-lines > li').first();
  const course = (await first.locator('.pp-course b').innerText()).trim();
  const inputs = first.locator('input[type=number]');
  const old = Number(await inputs.first().inputValue());
  const now = old >= 40 ? old / 2 : old * 2;                      // the State changed the points of the first course
  for (let i = 0; i < await inputs.count(); i++) await inputs.nth(i).fill(String(now));
  await first.getByRole('button', {name: 'Enregistrer'}).click(); await wait(2500);
  const conv = await dlg.locator('.pmc-conv b').innerText().catch(() => '');
  step(`${label} : « ${course} » passe de ${old} à ${now} points par période ; cotes à convertir annoncées`, /cote/.test(conv), conv);
  await shot(`${label}-nouveau-modele`);
  await dlg.getByRole('button', {name: /Appliquer le nouveau bulletin/}).click(); await wait(1000);
  await page.getByRole('button', {name: 'Appliquer', exact: true}).last().click();
  await dlg.getByText('Nouveau bulletin appliqué').first().waitFor({timeout: 30000});
  step(`${label} : nouveau bulletin de l'État appliqué`, true, course);
  data.model_change.course = course; data.model_change.old = old; data.model_change.now = now;
  await page.keyboard.press('Escape').catch(() => {}); await wait(1500);
  const close = dlg.getByRole('button', {name: /Fermer/}); if (await close.count()) await close.first().click().catch(() => {});
  await openClass(label);
  await printClass(label, 'bulletin reconstruit');
}

async function pupilRow(name) { return page.locator('li.pdl-pupil').filter({has: page.locator('.pdl-name', {hasText: name})}).first(); }
async function decide(name, decision, motive, firstCourse = false) {
  const row = await pupilRow(name);
  await row.locator('button.pdl-head').click(); await wait(500);
  await row.getByLabel('Décision du conseil').selectOption(decision);
  await row.getByLabel('Motif (obligatoire)').fill(motive);
  if (firstCourse) await row.locator('fieldset.pdl-pick input[type=checkbox]').first().check();
}

async function firstDeliberation() {
  const {class: label, echec, repechage} = data.deliberation;
  await openClass(label);
  where = `${label} › 1re délibération`;
  await page.getByRole('button', {name: 'Ouvrir la délibération'}).click();
  const crit = page.getByRole('region', {name: 'Critères de délibération'}).or(page.locator('section.pdl-card'));
  await crit.first().getByRole('button', {name: 'Changer'}).click();
  await crit.first().getByLabel('Délibéré à partir de (%)').fill('45');
  await crit.first().getByLabel('Règle financière').selectOption('2');
  await crit.first().getByRole('button', {name: 'Enregistrer'}).click(); await wait(3000);
  const summary = await page.getByRole('group', {name: 'Résumé'}).innerText();
  step(`${label} : critères de la classe (45 %, règle financière 2 cours), aperçu chiffré`, /relevé/.test(summary), summary.replace(/\s+/g, ' '));
  await shot(`${label}-apercu`);
  await decide(echec, 'ECHEC', 'Décision du conseil de classe');
  await decide(repechage, 'REPECHAGE', 'Conseil de classe : un cours', true);
  const valid = page.getByRole('button', {name: 'Valider la délibération'});
  step(`${label} : décisions du conseil écrites avec motif (${echec} échec, ${repechage} repêchage)`, await valid.isEnabled());
  await valid.click(); await wait(800);
  await page.getByRole('alertdialog', {name: 'Valider la délibération'}).getByRole('button', {name: /Oui, valider/}).click();
  await page.locator('.pdl-done').first().waitFor({timeout: 60000});
  step(`${label} : 1re délibération validée`, true);
  await shot(`${label}-deliberation-validee`);
}

async function giveRepechages() {
  where = 'Mes classes › repêchages'; await pedagogy('Mes classes');
  const box = page.getByRole('region', {name: 'Repêchages à encoder'}).or(page.locator('section.prp-mine'));
  await box.first().waitFor({timeout: 30000});
  const items = box.first().locator('li button'); const k = await items.count();
  step(`« Repêchages à encoder » : ${k} cours à encoder`, k > 0);
  for (let i = 0; i < k; i++) {
    await box.first().locator('li button').nth(i).click(); await wait(2500);
    const inputs = page.locator('input[aria-label^="Repêchage en"]:enabled');
    const m = await inputs.count();
    for (let j = 0; j < m; j++) { const x = inputs.nth(j); await x.fill('60'); await x.press('Enter'); await wait(1200); }
    step(`repêchage : ${m} pourcentage(s) tapé(s) (60 %)`, m > 0);
    await shot(`repechage-${i}`);
    await page.locator('.pgb-head button.pgr-back').first().click(); await wait(2000);
  }
}

async function secondDeliberation() {
  const {class: label} = data.deliberation;
  await openClass(label);
  where = `${label} › 2e délibération`;
  await page.getByRole('button', {name: 'Ouvrir la délibération'}).click(); await wait(2500);
  const valid = page.getByRole('button', {name: 'Valider la 2e délibération'});
  await valid.waitFor({timeout: 30000});
  step(`${label} : 2e délibération prête (tous les % encodés)`, await valid.isEnabled(), await valid.innerText());
  await valid.click(); await wait(800);
  await page.getByRole('alertdialog', {name: 'Valider la deuxième délibération'}).getByRole('button', {name: /Oui, valider/}).click(); await wait(4000);
  step(`${label} : 2e délibération validée`, await page.getByText('2e délibération validée').count() > 0);
  await shot(`${label}-2e-deliberation`);
  await page.locator('.pgb-head button.pgr-back').first().click(); await wait(2000);
  await printClass(label, 'bulletins après délibérations');
}

try {
  for (let i = 0; ; i++) { try { await page.goto(APP); break; } catch (e) { if (i >= 2) throw e; await wait(3000); } }
  await page.getByPlaceholder('nom@ecole.cd').fill(acc.email);
  await page.locator('input[type=password]').fill(acc.password);
  await page.getByRole('button', {name: 'Se connecter'}).click();
  await page.getByRole('complementary', {name: 'Navigation principale'}).waitFor({timeout: 60000});
  step('connexion', true);
  // Right after login the app prepares every page for offline work (many requests): wait until the network is quiet, as the
  // PDF robot does — otherwise the first screens queue behind it on the single test server.
  const t0 = Date.now(); await page.waitForLoadState('networkidle', {timeout: Number(process.env.ROBOT_PREP_MS || 150000)}).catch(() => {}); await wait(5000);
  console.log(`${tag} : préparation hors ligne terminée en ${Math.round((Date.now() - t0) / 1000)} s · en attente : ${netReport().pending.join(' | ') || 'aucune'}`);
  if (tag === 'titulaire-1') {
    await scenario('cote tapée', typeMissingMark);
    for (const label of data.titulaire_proclaims) await scenario(`proclamation ${label}`, () => proclaimClass(label));   // in primaire the titular proclaims
    await scenario('E13', e13);
  } else if (tag === 'prefet-1') {
    for (const label of data.prefet_classes) await scenario(`proclamation ${label}`, () => proclaimClass(label));     // the préfet: secondary only
    await scenario('nouveau bulletin de l’État', modelChange);
    await scenario('1re délibération', firstDeliberation);
  } else if (tag === 'titulaire-2') {
    await scenario('repêchages', giveRepechages);
  } else if (tag === 'prefet-2') {
    await scenario('2e délibération', secondDeliberation);
  }
} catch (e) {
  errors.push(`robot arrêté (${where}) : ${String(e).slice(0, 300)}`);
  await shot('erreur');
} finally {
  writeFileSync(join(OUT, `${tag}.json`), JSON.stringify({role, phase, steps, pdfs, errors, network, live, model_change: data.model_change}, null, 1));
  await browser.close();
  console.log(`${tag} : ${steps.filter(s => s.ok).length}/${steps.length} étapes · ${pdfs.length} PDF · erreurs ${errors.length}`);
}
