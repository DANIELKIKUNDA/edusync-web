// « Organisations » (propriétaire, 26/12/2026) — sur téléphone : la plateforme crée une coordination, lui rattache deux écoles et
// lui donne deux personnes ; chacune entre dans son espace ; l'école lit ce qui est vu d'elle ; détachée, elle disparaît.
import type {Browser, Page} from '@playwright/test';
import {test, expect, phoneQuality, school} from './fixtures';
import {PlatformPage} from './pages/platform';
import {mkdirSync} from 'node:fs';

const NAME = 'Coordination Robot'; const FAMILIES = 'ÉCOLE ROBOT DES FAMILLES'; const PARENTS = 'ÉCOLE ROBOT DES PARENTS'; const GROUP = 'ÉCOLE ROBOT DU GROUPE';
const GROUPE = 'Groupe Privé Robot'; const PALMARES = 'ÉCOLE ROBOT DU PALMARÈS';
test.describe.configure({mode: 'serial'});
const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/organisations`; mkdirSync(OUT, {recursive: true});
const shot = (p: Page, name: string) => p.screenshot({path: `${OUT}/${name}.png`, fullPage: true});
const bar = (p: Page) => p.getByRole('navigation', {name: 'Navigation rapide'});
const fresh = async (browser: Browser, use: any) => (await browser.newContext({...use})).newPage();
async function open(p: Page, name: string) {
  await expect(bar(p)).toBeVisible({timeout: 60_000});
  const quick = bar(p).getByRole('button', {name, exact: true});
  if (await quick.isVisible().catch(() => false)) return quick.click();
  await p.getByRole('button', {name: 'Tous les modules'}).click();
  await p.getByRole('dialog', {name: 'Menu EduSync'}).getByRole('button', {name, exact: true}).click();
}
async function login(p: Page, a: {email: string; password: string}) {
  await p.goto('/'); await p.getByPlaceholder('nom@ecole.cd').fill(a.email); await p.locator('input[type=password]').fill(a.password);
  await p.getByRole('button', {name: 'Se connecter'}).click();
}

test('organisations — création, écoles, personnes, espace, école prévenue, détachement', async ({browser, phone}, info) => {
  const use = info.project.use; const console_ = await fresh(browser, use); const platform = new PlatformPage(console_);
  await platform.signIn(school.accounts.pf_gestion);
  await test.step('créer la coordination', async () => {
    await open(console_, 'Organisations');
    await expect(console_.getByText('Aucune organisation pour le moment.')).toBeVisible();
    await phoneQuality(console_, 'Organisations');
    await console_.getByRole('button', {name: 'Nouvelle organisation'}).click();
    const box = console_.getByRole('dialog', {name: 'Nouvelle organisation'});
    await box.getByRole('button', {name: 'Créer l’organisation'}).click();
    await expect(box.getByText('Écrivez le nom de l’organisation.')).toBeVisible();
    await box.getByLabel('Nom *').fill(NAME); await box.getByRole('radio', {name: /Coordination/}).check();
    await shot(console_, '01-creation');
    await platform.confirmed(() => box.getByRole('button', {name: 'Créer l’organisation'}).click(), console_.getByRole('heading', {name: NAME}));
  });
  await test.step('l’argent ne peut pas être ouvert', async () => {
    await expect(console_.getByRole('checkbox', {name: /Argent/})).toBeDisabled();
    await expect(console_.getByText('Jamais visible pour ce type d’organisation')).toBeVisible();
  });
  for (const name of [FAMILIES, PARENTS, GROUP]) await test.step(`rattacher ${name}`, async () => {
    await console_.getByRole('button', {name: 'Rattacher une école'}).click();
    await console_.getByRole('searchbox', {name: 'Chercher une école'}).fill(name);
    await console_.getByRole('dialog').getByRole('button', {name: new RegExp(name)}).click();
    await platform.confirmed(() => console_.getByRole('dialog').getByRole('button', {name: 'Rattacher', exact: true}).click(), console_.locator('.or-item').filter({hasText: name}));
  });
  let temporary = '';
  await test.step('ajouter une personne nouvelle, puis une personne qui a déjà un compte', async () => {
    const add = async (full: string, email: string) => {
      await console_.getByRole('button', {name: 'Ajouter une personne'}).click();
      const box = console_.getByRole('dialog', {name: 'Ajouter une personne'});
      await box.getByLabel('Nom complet *').fill(full); await box.getByLabel('Adresse e-mail *').fill(email);
      await platform.confirmed(() => box.getByRole('button', {name: 'Ajouter', exact: true}).click(), console_.getByRole('dialog', {name: 'Personne ajoutée'}));
    };
    await add('Robot Coordination', 'robot-coordination@exemple.test');
    temporary = await console_.locator('.sc-secret-box code').innerText();
    await console_.getByRole('button', {name: 'Terminé'}).click();
    await add('Robot Promoteur', school.accounts.ag_promoteur.email);
    await expect(console_.getByText(/a déjà un compte EduSync/)).toBeVisible();
    await console_.getByRole('button', {name: 'Terminé'}).click();
    await expect(console_.getByText('Doit encore choisir son mot de passe')).toBeVisible();
    await expect(console_.locator('[data-sonner-toast]')).toHaveCount(0, {timeout: 30_000});     // the short messages are gone
    await shot(console_, '02-fiche'); await phoneQuality(console_, 'Fiche de l’organisation');
  });

  const boss = await fresh(browser, use);
  await test.step('la personne nouvelle choisit son mot de passe et voit ses écoles, sans argent', async () => {
    await login(boss, {email: 'robot-coordination@exemple.test', password: temporary});
    const mine = `Robot-${Date.now()}#7a`;
    await boss.locator('#pw-new').fill(mine); await boss.locator('#pw-confirm').fill(mine);
    await boss.getByRole('button', {name: 'Enregistrer et continuer'}).click();
    await expect(boss.getByRole('heading', {name: 'Filles et garçons'})).toBeVisible({timeout: 60_000});
    await expect(boss.locator('.of-tile').filter({hasText: 'Écoles'})).toContainText('3');
    await expect(boss.locator('.of-watch')).toContainText(GROUP); await expect(boss.locator('.of-watch')).toContainText('10 abandons (12,2 %)');
    await shot(boss, '07-accueil'); await phoneQuality(boss, 'Accueil de l’organisation');
    await boss.locator('.of-tile').filter({hasText: 'Classes'}).click();
    await expect(boss.getByRole('button', {name: 'Par niveau', exact: true})).toHaveAttribute('aria-pressed', 'true');
    const first = boss.locator('.of-lines > .of-line > button').first(); await first.click(); await expect(first).toHaveAttribute('aria-expanded', 'true');
    await shot(boss, '08-par-niveau'); await phoneQuality(boss, 'Synthèses par niveau');
    await boss.locator('.of-inner button').filter({hasText: GROUP}).click();
    await expect(boss.getByRole('heading', {name: /^Classes :/}).first()).toBeVisible();
    await shot(boss, '09-ecole'); await phoneQuality(boss, 'Une école de l’organisation');
    await boss.getByRole('button', {name: 'Imprimer'}).click();
    await expect(boss.getByText(/^Effectifs — /).first()).toBeVisible({timeout: 30_000}); await boss.waitForTimeout(1500); await shot(boss, '10-impression');
    await boss.keyboard.press('Escape'); await boss.reload();
    await open(boss, 'Mes écoles');
    await expect(boss.getByText(FAMILIES)).toBeVisible({timeout: 60_000}); await expect(boss.getByText(PARENTS)).toBeVisible();
    await phoneQuality(boss, 'Mes écoles'); await shot(boss, '03-mes-ecoles');
    await open(boss, 'Mon accès');
    await expect(boss.getByRole('listitem').filter({hasText: 'Argent'})).toContainText('Jamais visible');
    await shot(boss, '04-ce-que-je-vois');
    await boss.reload(); await open(boss, 'Mes écoles'); await expect(boss.getByText(FAMILIES)).toBeVisible({timeout: 60_000});     // the same space after a reload
  });

  const both = await fresh(browser, use);
  await test.step('la personne qui a une école et l’organisation passe de l’une à l’autre', async () => {
    await login(both, school.accounts.ag_promoteur);
    await expect(both.getByRole('heading', {name: 'Choisissez votre espace de travail'})).toBeVisible();
    await shot(both, '05-choix');
    await both.getByRole('button', {name: new RegExp(FAMILIES)}).click();
    await expect(bar(both)).toBeVisible({timeout: 60_000}); await both.waitForTimeout(3000);
    await bar(both).getByRole('button', {name: 'Moi'}).click();
    await both.getByText('Changer d’espace').locator('visible=true').first().click();
    await both.getByRole('button', {name: new RegExp(NAME)}).click();
    await expect(both.getByText('Espace ouvert : ' + NAME)).toBeVisible(); await open(both, 'Mes écoles'); await expect(both.getByText(PARENTS)).toBeVisible();
  });

  const admin = await phone('pa_admin', 'organisations-ecole');
  await test.step('l’école lit ce que son organisation voit', async () => {
    await open(admin, 'Paramètres');
    await admin.getByText('École & identité').locator('visible=true').first().click();
    await expect(admin.getByText(`Votre organisation : ${NAME}`)).toBeVisible();
    await admin.getByText(`Votre organisation : ${NAME}`).scrollIntoViewIfNeeded(); await admin.screenshot({path: `${OUT}/06-ecole.png`});
  });
  await test.step('détachée, l’école n’est plus vue par l’organisation', async () => {
    await console_.locator('.or-item').filter({hasText: PARENTS}).getByRole('button', {name: 'Détacher'}).click();
    const box = console_.getByRole('dialog', {name: 'Détacher l’école'});
    await box.getByLabel('Motif *').fill('Essai du robot : fin du rattachement');
    await platform.confirmed(() => box.getByRole('button', {name: 'Détacher'}).click(), console_.getByText('C’est fait'));
    await expect(console_.locator('.or-item').filter({hasText: PARENTS})).toHaveCount(0);
    await boss.reload(); await open(boss, 'Mes écoles'); await expect(boss.getByText(FAMILIES)).toBeVisible({timeout: 60_000}); await expect(boss.getByText(PARENTS)).toHaveCount(0);
    await admin.reload(); await expect(bar(admin)).toBeVisible({timeout: 60_000}); await open(admin, 'Paramètres');
    await admin.getByText('École & identité').locator('visible=true').first().click();
    await expect(admin.getByLabel(/Nom de l’école/)).toBeVisible(); await expect(admin.getByText(`Votre organisation : ${NAME}`)).toHaveCount(0);
  });
  await test.step('créer le groupe, lui rattacher une école et son promoteur', async () => {
    await console_.reload(); await open(console_, 'Organisations');
    await console_.getByRole('button', {name: 'Nouvelle organisation'}).click();
    const box = console_.getByRole('dialog', {name: 'Nouvelle organisation'});
    await box.getByLabel('Nom *').fill(GROUPE); await box.getByRole('radio', {name: /Promoteur privé/}).check();
    await platform.confirmed(() => box.getByRole('button', {name: 'Créer l’organisation'}).click(), console_.getByRole('heading', {name: GROUPE}));
    for (const name of [PARENTS, PALMARES]) {
      await console_.getByRole('button', {name: 'Rattacher une école'}).click();
      await console_.getByRole('searchbox', {name: 'Chercher une école'}).fill(name);
      await console_.getByRole('dialog').getByRole('button', {name: new RegExp(name)}).click();
      await platform.confirmed(() => console_.getByRole('dialog').getByRole('button', {name: 'Rattacher', exact: true}).click(), console_.locator('.or-item').filter({hasText: name}));
    }
    await console_.getByRole('button', {name: 'Ajouter une personne'}).click();
    const add = console_.getByRole('dialog', {name: 'Ajouter une personne'});
    await add.getByLabel('Nom complet *').fill('Robot Promoteur'); await add.getByLabel('Adresse e-mail *').fill(school.accounts.ag_promoteur.email);
    await platform.confirmed(() => add.getByRole('button', {name: 'Ajouter', exact: true}).click(), console_.getByRole('dialog', {name: 'Personne ajoutée'}));
  });
});

// Partie 3 (27/12/2026) : le promoteur privé suit l'argent et entre dans son école, en lecture seule.
// Son groupe a été créé à la fin du parcours précédent : la plateforme ne se connecte qu'une fois (son code de sécurité est à elle).
test('promoteur privé — argent, classe, élève', async ({browser}, info) => {
  const use = info.project.use;
  const boss = await fresh(browser, use);
  await login(boss, school.accounts.ag_promoteur);
  await boss.getByRole('button', {name: new RegExp(GROUPE)}).click();
  await test.step('l’argent dès l’accueil, puis en entier', async () => {
    await expect(boss.getByText('Reçu aujourd’hui').first()).toBeVisible({timeout: 60_000});
    await shot(boss, '11-accueil-promoteur'); await phoneQuality(boss, 'Accueil du promoteur');
    await open(boss, 'Argent');
    await expect(boss.getByText('À payer jusqu’à aujourd’hui').first()).toBeVisible();
    await shot(boss, '12-argent'); await phoneQuality(boss, 'Argent de l’organisation');
    await boss.locator('.of-line button').filter({hasText: PARENTS}).click();
    await expect(boss.getByRole('button', {name: 'Argent', exact: true}).first()).toBeVisible(); await expect(boss.getByRole('heading', {name: 'Par classe'})).toBeVisible();
    await shot(boss, '13-argent-ecole'); await phoneQuality(boss, 'Argent d’une école');
    await boss.getByRole('button', {name: 'Imprimer'}).click();
    await expect(boss.getByText(/^Argent — /).first()).toBeVisible({timeout: 30_000}); await boss.waitForTimeout(1500); await shot(boss, '14-argent-imprime');
    await boss.keyboard.press('Escape');
  });
  await test.step('les résultats, une section à la fois, puis une école', async () => {
    await open(boss, 'Résultats');
    await expect(boss.getByRole('heading', {name: 'Les meilleurs élèves'})).toBeVisible();
    await boss.getByRole('button', {name: 'Secondaire', exact: true}).click();
    await expect(boss.getByRole('button', {name: 'Secondaire', exact: true})).toHaveAttribute('aria-pressed', 'true');
    await boss.getByLabel(/Résultats de/).selectOption('TG');
    await expect(boss.locator('.of-best').first()).toContainText('88,0 %');
    await shot(boss, '18-resultats'); await phoneQuality(boss, 'Résultats de l’organisation');
    await boss.getByRole('button', {name: 'Imprimer'}).click();
    await expect(boss.getByText(/^Résultats des écoles/).first()).toBeVisible({timeout: 30_000}); await boss.waitForTimeout(1500); await shot(boss, '19-resultats-imprimes');
    await boss.keyboard.press('Escape');
    await boss.locator('.of-line button').filter({hasText: PALMARES}).first().click();
    await expect(boss.getByRole('button', {name: 'Résultats', exact: true}).locator('visible=true').first()).toHaveAttribute('aria-pressed', 'true');
    await expect(boss.getByRole('heading', {name: 'Par classe'})).toBeVisible();
    await shot(boss, '20-resultats-ecole'); await phoneQuality(boss, 'Résultats d’une école');
  });
  await test.step('d’une année à l’autre : le groupe, le papier, puis une école', async () => {
    await boss.reload(); await expect(boss.getByRole('heading', {name: 'D’une année à l’autre'})).toBeVisible({timeout: 60_000});
    await open(boss, 'D’une année à l’autre');
    await expect(boss.getByText('2025-2026 et 2026-2027')).toBeVisible();
    await expect(boss.locator('.of-watch').filter({hasText: PARENTS})).toContainText('Pas d’année précédente dans EduSync');
    await expect(boss.getByRole('heading', {name: 'Réussite'})).toBeVisible(); await expect(boss.getByText(/l’an passé : /).first()).toBeVisible();
    await shot(boss, '23-evolution'); await phoneQuality(boss, 'D’une année à l’autre');
    await boss.getByRole('button', {name: 'Imprimer'}).click();
    await expect(boss.getByText(/^D’une année à l’autre/).last()).toBeVisible({timeout: 30_000}); await boss.waitForTimeout(1500); await shot(boss, '24-evolution-imprimee');
    await boss.keyboard.press('Escape');
    await boss.locator('.of-line button').filter({hasText: PALMARES}).first().click();
    await expect(boss.getByRole('button', {name: 'D’une année à l’autre', exact: true}).locator('visible=true').first()).toHaveAttribute('aria-pressed', 'true');
    await expect(boss.getByRole('heading', {name: 'Par niveau'})).toBeVisible();
    await shot(boss, '25-evolution-ecole'); await phoneQuality(boss, 'Une école, d’une année à l’autre');
  });
  await test.step('le suivi des écoles, une école dépliée, le rapport du mois', async () => {
    await boss.reload(); await expect(boss.getByRole('heading', {name: 'Suivi des écoles'})).toBeVisible({timeout: 60_000});
    await open(boss, 'Suivi des écoles');
    await expect(boss.getByRole('heading', {name: 'Travail des écoles'})).toBeVisible();
    await boss.locator('.of-line button').filter({hasText: PALMARES}).first().click();
    await expect(boss.getByText('Élèves avec un numéro de la famille').locator('visible=true').first()).toBeVisible();
    await shot(boss, '26-suivi'); await phoneQuality(boss, 'Suivi des écoles');
    await boss.getByRole('button', {name: 'Imprimer'}).click();
    await expect(boss.getByText(/^Suivi des écoles/).last()).toBeVisible({timeout: 30_000}); await boss.waitForTimeout(1500); await shot(boss, '27-suivi-imprime');
    await boss.keyboard.press('Escape');
    await boss.getByRole('button', {name: 'Préparer le rapport'}).click();
    await expect(boss.getByText(/^Rapport du mois/).last()).toBeVisible({timeout: 60_000}); await boss.waitForTimeout(1500); await shot(boss, '28-rapport-du-mois');
    await boss.keyboard.press('Escape');
  });
  await test.step('les présences, du groupe puis d’une école', async () => {
    await boss.reload(); await open(boss, 'Présences');
    await expect(boss.getByText(/^Mois de/)).toBeVisible({timeout: 60_000});
    await shot(boss, '21-presences'); await phoneQuality(boss, 'Présences de l’organisation');
    await open(boss, 'Mes écoles'); await boss.locator('.or-open-row').filter({hasText: PARENTS}).click();
    await boss.getByRole('button', {name: 'Présences', exact: true}).locator('visible=true').first().click();
    await expect(boss.getByText(/^Mois de/)).toBeVisible();
    await shot(boss, '22-presences-ecole'); await phoneQuality(boss, 'Présences d’une école');
  });
  await test.step('la cloche ouvre les alertes ; une alerte ouvre son école', async () => {
    await boss.getByRole('button', {name: /^Alertes/}).first().click();
    await expect(boss.getByText(/EduSync compare vos écoles chaque matin/)).toBeVisible();
    await shot(boss, '17-alertes'); await phoneQuality(boss, 'Alertes de l’organisation');
    const first = boss.locator('.of-watch button').first();
    if (await first.isVisible().catch(() => false)) { await first.click(); await expect(boss.getByRole('button', {name: 'Effectifs', exact: true})).toBeVisible(); }
  });
  await test.step('une classe, puis un élève', async () => {
    await boss.reload(); await open(boss, 'Mes écoles');
    await boss.locator('.or-open-row').filter({hasText: PARENTS}).click();
    await boss.locator('.of-line button').first().click();
    const pupils = boss.locator('.of-lines .of-line button'); await expect(pupils.first()).toBeVisible();
    await shot(boss, '15-classe'); await phoneQuality(boss, 'Élèves d’une classe');
    const name = (await pupils.first().locator('b').innerText()).trim();
    await pupils.first().click();
    for (const title of ['Paiements', 'Résultats', 'Présences', 'Famille']) await expect(boss.getByRole('heading', {name: title, exact: true})).toBeVisible();
    await shot(boss, '16-eleve'); await phoneQuality(boss, 'Fiche de l’élève');
    await boss.getByRole('button', {name: 'Retour'}).first().click();
    await boss.getByRole('searchbox', {name: 'Chercher un élève'}).fill(name.split(' ')[0]);
    await expect(boss.getByRole('heading', {name: /élèves? trouvés?/})).toBeVisible();
  });
});

// 28/12/2026 (« est-ce que le niveau organisation fonctionne aussi à 100 % offline first ? ») : seul l'accueil a été ouvert. Réseau
// coupé, application fermée puis rouverte : tous les onglets s'ouvrent quand même.
test('organisation — sans internet, chaque onglet jamais ouvert s’ouvre', async ({browser}, info) => {
  const context = await browser.newContext({...info.project.use}); const first = await context.newPage();
  await login(first, school.accounts.ag_promoteur);
  await first.getByRole('button', {name: new RegExp(GROUPE)}).click();
  await expect(first.getByText('Reçu aujourd’hui').first()).toBeVisible({timeout: 60_000});
  await test.step('le téléphone prépare l’espace tout seul', async () => {
    await expect.poll(() => first.evaluate(async () => {
      const db = await new Promise<IDBDatabase>((ok, no) => { const o = indexedDB.open('edusync-local-web0c'); o.onsuccess = () => ok(o.result); o.onerror = () => no(o.error); });
      const keys = await new Promise<string[]>(ok => { const k = db.transaction('platform_reads').objectStore('platform_reads').getAllKeys(); k.onsuccess = () => ok(k.result.map(String)); }); db.close();
      const shell = (await caches.keys()).some(c => c.startsWith('edusync-shell')) && !!navigator.serviceWorker.controller;
      return shell && keys.some(k => /\/classes\/.*\/pupils$/.test(k)) && keys.some(k => k.endsWith('/organisation/evolution')) ? 'prêt' : keys.length;
    }), {timeout: 120_000, intervals: [2000]}).toBe('prêt');
    await first.waitForTimeout(8000); await first.close();
  });
  await context.setOffline(true); const boss = await context.newPage(); await boss.goto('/');
  await expect(boss.getByText('Reçu aujourd’hui').first()).toBeVisible();
  await expect(boss.getByText('Vos tableaux restent ouverts.')).toBeVisible({timeout: 60_000});
  await shot(boss, '29-hors-ligne-accueil'); await phoneQuality(boss, 'Accueil de l’organisation, hors connexion');
  const failed = boss.locator('.es-alert-bad, .screenError');
  for (const [tab, seen] of [['Argent', /À payer jusqu’à aujourd’hui/], ['Résultats', /Les meilleurs élèves/], ['Présences', /^Mois de/], ['D’une année à l’autre', /2025-2026 et 2026-2027/], ['Suivi des écoles', /Travail des écoles/], ['Synthèses', /primaire/i]] as const)
    await test.step(`hors connexion : ${tab}`, async () => { await open(boss, tab); await expect(boss.getByText(seen).locator('visible=true').first()).toBeVisible(); await expect(failed).toHaveCount(0); });
  await test.step('hors connexion : une école, une classe, un élève cherché', async () => {
    await open(boss, 'Mes écoles'); await boss.locator('.or-open-row').filter({hasText: PARENTS}).click();
    const parts = boss.getByRole('group', {name: 'Choisir ce que je regarde'});                    // never the « Argent » of the bar below, there before the school is
    for (const part of ['Argent', 'Présences']) { await parts.getByRole('button', {name: part, exact: true}).click(); await boss.waitForTimeout(600); await expect(failed).toHaveCount(0); }
    await parts.getByRole('button', {name: 'Effectifs', exact: true}).click();
    await boss.locator('.of-line button').first().click();
    const pupils = boss.locator('.of-lines .of-line button'); await expect(pupils.first()).toBeVisible();
    await shot(boss, '30-hors-ligne-classe');
    await boss.getByRole('searchbox', {name: 'Chercher un élève'}).fill((await pupils.first().locator('b').innerText()).trim().split(' ')[0]);
    await expect(boss.getByRole('heading', {name: /élèves? trouvés?/})).toBeVisible();
  });
  await context.setOffline(false);
  await expect(boss.getByText('Vos tableaux restent ouverts.')).toHaveCount(0, {timeout: 60_000});
});
