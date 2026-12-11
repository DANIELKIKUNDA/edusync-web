// Un élève arrivé après la 1re période (le titulaire donne ses cotes) ; un élève qui change de classe (ses cotes le suivent).
import {test, expect, school, phoneQuality} from './fixtures';
import {BulletinsPage, giveLateMarks} from './pages/bulletins';
import {StudentsPage} from './pages/students';
import {GradeSheet} from './pages/grade_sheet';

test('élève arrivé après la 1re période — le titulaire donne ses cotes depuis « Ce qui empêche de classer »', async ({phone}) => {
  const page = await phone('titulaire', 'retard');
  const b = new BulletinsPage(page);
  await b.openClass(school.late.class);
  await giveLateMarks(page, school.late.pupil, '6');
});

test('changement de classe — le préfet change l\'élève de classe, ses cotes le suivent', async ({phone}) => {
  const m = school.move;
  const page = await phone('prefet', 'changement-de-classe');
  const s = new StudentsPage(page);
  await test.step(`Élèves › ${m.pupil} › « Changer de classe » vers ${m.to}`, async () => {
    await s.open();
    await s.openCard(m.pupil);
    await phoneQuality(page, 'Fiche élève');
    await s.changeClass(m.to, 'Changement d\'option demandé par les parents');
  });
  const teacher = await phone('titulaire', 'changement-de-classe-cotes');
  await test.step(`la fiche de cotes de ${m.to} montre ses cotes de la 1re période`, async () => {
    const sheet = await GradeSheet.open(teacher, m.to, school.classes[m.to].course_labels[1]);
    await expect(sheet.cell(m.pupil)).not.toHaveValue('');
  });
});
