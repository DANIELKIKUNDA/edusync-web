// Une année scolaire, jouée sur téléphone comme dans une école (propriétaire, 10-11/12/2026) — quatre temps, dans l'ordre.
// Chaque scénario est une étape nommée (test.step) : le rapport et la trace montrent où une personne serait bloquée.
// bulletin_verify.py contrôle ensuite la base et chaque PDF reçu (A4, une page par élève, identité, rouge, N.C., repêchage).
import {test, expect, school, phoneQuality} from './fixtures';
import {MyClassesPage} from './pages/my_classes';
import {BulletinsPage} from './pages/bulletins';
import {DeliberationPage} from './pages/deliberation';
import {ModelChangeDialog} from './pages/model_change';

// One worker keeps the order of the school year; a failure in one time does not hide what the next times would show.
test.describe.configure({mode: 'default'});

test('1 — le titulaire : cote manquante, proclamation au primaire, points E13 de la 4e', async ({phone}) => {
  const page = await phone('titulaire', 'titulaire-1');
  const mine = new MyClassesPage(page), bulletins = new BulletinsPage(page);
  const t = school.typed;

  await test.step(`tape la cote qui manque (${t.pupil}, ${t.course_label} : ${t.value}/${t.max}) puis Entrée`, async () => {
    await mine.typeMark(t.class, t.course_label, 'P1', t.pupil, t.value);
    await phoneQuality(page, 'Fiche de cotes');
    await mine.backToClasses();
  });
  for (const label of school.titulaire_proclaims) {
    await test.step(`${label} : imprime les bulletins et la liste, puis proclame (au primaire, c'est le titulaire)`, async () => {
      await bulletins.openClass(label);
      await phoneQuality(page, `Bulletins › ${label}`);
      await bulletins.column('P1');                       // choosing the period already shown must not empty the page
      await expect(bulletins.printButton).toBeVisible();
      await bulletins.printBulletins(`${label} bulletins 1re période`);
      await bulletins.printProclamationList(`${label} liste de proclamation`);
      await bulletins.proclaim();
    });
  }
  await test.step(`${school.e13.class} : fixe les points E13, refait les bulletins, imprime la fiche E13`, async () => {
    await bulletins.openClass(school.e13.class);
    await bulletins.applyE13(school.e13.percents, school.e13.centre);
    await bulletins.printBulletins(`${school.e13.class} bulletins après E13`);
  });
});

test('2 — le préfet : proclamer quand même, nouveau bulletin de l\'État, 1re délibération', async ({phone}) => {
  const page = await phone('prefet', 'prefet-1');
  const bulletins = new BulletinsPage(page);

  for (const label of school.prefet_classes) {
    await test.step(`${label} : imprime, puis « Proclamer quand même » (un élève non classé)`, async () => {
      await bulletins.openClass(label);
      await bulletins.printBulletins(`${label} bulletins 1re période`);
      await bulletins.printProclamationList(`${label} liste de proclamation`);
      expect(await bulletins.proclaim(), 'le système demande d\'abord, sans bloquer').toBe(true);
    });
  }
  await test.step(`${school.model_change.class} : « Le bulletin de cette année est arrivé » — pondération changée, appliquée`, async () => {
    await bulletins.openClass(school.model_change.class);
    await bulletins.openModelChange();
    const dlg = new ModelChangeDialog(page);
    const {old, now} = await dlg.setPoints(0, x => (x >= 40 ? x / 2 : x * 2));
    expect(now).not.toBe(old);
    expect(await dlg.conversionsAnnounced(), 'les cotes à convertir sont annoncées avant d\'appliquer').toMatch(/cote/);
    await phoneQuality(page, 'Nouveau bulletin de l\'État');
    await dlg.apply();
    await dlg.close();
    await bulletins.openClass(school.model_change.class);
    await bulletins.printBulletins(`${school.model_change.class} bulletin reconstruit`);
  });
  await test.step(`${school.deliberation.class} : 1re délibération — critères, règle financière, décisions du conseil`, async () => {
    const d = school.deliberation;
    await bulletins.openClass(d.class);
    await bulletins.openDeliberation();
    const delib = new DeliberationPage(page);
    await delib.setCriteria({deliberateFrom: 45, financialCourses: 2});
    await expect(delib.summary, 'aperçu chiffré, rien n\'est encore écrit').toContainText('relevé');
    await phoneQuality(page, 'Délibération');
    await delib.decide(d.echec, 'ECHEC', 'Décision du conseil de classe');
    await delib.decide(d.repechage, 'REPECHAGE', 'Conseil de classe : trois cours', 3);
    await delib.decide(d.repechage_fail, 'REPECHAGE', 'Conseil de classe : deux cours', 2);
    await delib.validate();
  });
});

test('3 — le titulaire : les pourcentages de repêchage', async ({phone}) => {
  const page = await phone('titulaire', 'titulaire-2');
  // owner 2026-12-14: varied %, one under 50 (FARAJA doubles by law); the financial rule's pupil types too (never printed)
  const fail = school.deliberation.repechage_fail;
  await test.step('« Repêchages à encoder » : des % variés, un sous 50 %', async () => {
    const {courses, typed} = await new MyClassesPage(page).giveRepechages((pupil, n) =>
      pupil.includes(fail) ? [58, 45][n % 2] : [62, 55, 71][n % 3]);
    expect(courses, 'des cours à encoder').toBeGreaterThan(0);
    expect(typed).toBeGreaterThan(0);
    await phoneQuality(page, 'Repêchage');
  });
});

test('4 — le préfet : 2e délibération et bulletins de fin d\'année', async ({phone}) => {
  const page = await phone('prefet', 'prefet-2');
  const bulletins = new BulletinsPage(page);
  const d = school.deliberation;
  await test.step(`${d.class} : valide la 2e délibération`, async () => {
    await bulletins.openClass(d.class);
    await bulletins.openDeliberation();
    const delib = new DeliberationPage(page);
    await delib.validateSecond();
    await delib.back();
  });
  await test.step(`${d.class} : imprime les bulletins après les délibérations`, async () => {
    await bulletins.openClass(d.class);
    await bulletins.printBulletins(`${d.class} bulletins après délibérations`);
  });
});
