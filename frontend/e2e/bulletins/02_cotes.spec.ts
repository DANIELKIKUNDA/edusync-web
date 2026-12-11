// Les cotes, tous les cas d'un enseignant sur téléphone (propriétaire, 11/12/2026 : « jouer tous les cas possibles »).
import {test, expect, school, phoneQuality} from './fixtures';
import {GradeSheet} from './pages/grade_sheet';
import {CalendarPage, FollowPage} from './pages/direction';

const m = school.marks;
const SEMESTERS = /Éducation de base et humanités/;

test('cotes — absent, colonne collée, fiche imprimée, deux téléphones sur la même case', async ({phone}) => {
  const page = await phone('titulaire', 'cotes');
  await test.step(`« Abs. » pour ${m.pupils[1]} en ${m.absent_course} (absent à l'évaluation)`, async () => {
    const sheet = await GradeSheet.open(page, m.class, m.absent_course);
    await sheet.absent(m.pupils[1]);
    await expect(sheet.row(m.pupils[1])).toHaveClass(/pgr-saved/);
    await phoneQuality(page, 'Fiche de cotes (absent)');
    await sheet.back();
  });
  await test.step(`${m.paste_course} : colle une colonne de cotes copiée de WhatsApp (${m.pupils.length} lignes)`, async () => {
    const sheet = await GradeSheet.open(page, m.class, m.paste_course);
    await sheet.paste(['7', '6', '5', '8'].slice(0, m.pupils.length));
    for (const p of m.pupils) await expect(sheet.cell(p)).not.toHaveValue('');
    await sheet.printFilled();
    await sheet.back();
  });
  await test.step(`${m.conflict_course} : deux téléphones changent la même cote — le second voit le conflit et choisit`, async () => {
    const other = await phone('titulaire', 'cotes-2e-telephone');
    const a = await GradeSheet.open(page, m.class, m.conflict_course);
    const b = await GradeSheet.open(other, m.class, m.conflict_course);
    await a.type(m.pupils[2], '9');
    await expect(a.row(m.pupils[2])).toHaveClass(/pgr-saved/);
    await b.type(m.pupils[2], '3');
    await expect(b.row(m.pupils[2]), 'jamais écrasée en silence').toHaveClass(/pgr-conflict/);
    await other.getByRole('button', {name: /^Garder la mienne/}).click();
    await expect(b.row(m.pupils[2])).toHaveClass(/pgr-saved/);
  });
});

test('période clôturée — seule une case vide se donne encore (rattrapage), puis la direction rouvre', async ({phone}) => {
  const prefet = await phone('prefet', 'cloture');
  const teacher = await phone('titulaire', 'rattrapage');
  await test.step('le préfet clôture la saisie de la 1re période (humanités)', async () => {
    await new CalendarPage(prefet).close(SEMESTERS, '1re période');
  });
  await test.step(`${m.catch_up_course} : une cote déjà donnée est figée, la case vide de ${m.catch_up_pupil} se donne (rattrapage)`, async () => {
    const sheet = await GradeSheet.open(teacher, m.class, m.catch_up_course);
    await expect(sheet.cell(m.pupils[1]), 'cote donnée : figée').toHaveCount(0);
    await sheet.type(m.catch_up_pupil, '6');
    await expect(sheet.row(m.catch_up_pupil)).toHaveClass(/pgr-saved/);
  });
  await test.step('le préfet relance l\'enseignant qui n\'a pas fini, puis rouvre la saisie avec un motif', async () => {
    await new FollowPage(prefet).remind('Robot Enseignant');
    await new CalendarPage(prefet).reopen(SEMESTERS, '1re période', 'Rattrapages autorisés par le conseil');
  });
});
