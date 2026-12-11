// La conduite (permis à points) : un fait, un fait pour plusieurs élèves, un fait annulé, un ajustement de la discipline.
import {test, expect, school, phoneQuality} from './fixtures';
import {ConductPage} from './pages/conduct';

const m = school.marks;

test('conduite — signaler, signaler pour plusieurs, annuler ; le directeur de discipline ajuste', async ({phone}) => {
  const page = await phone('titulaire', 'conduite');
  const c = new ConductPage(page);
  await c.open(m.class);
  await phoneQuality(page, 'Conduite');
  const before = await c.points(m.pupils[0]);
  await test.step(`un fait pour ${m.pupils[0]}, les points baissent`, async () => {
    await c.report(m.pupils[0], 0);
    await expect.poll(() => c.points(m.pupils[0])).not.toBe(before);
  });
  await test.step('annuler ce fait avec un motif : les points reviennent', async () => {
    await c.cancelLast(m.pupils[0], 'Erreur : ce n\'était pas lui');
    await expect.poll(() => c.points(m.pupils[0])).toBe(before);
  });
  await test.step('« Plusieurs élèves » : un fait pour deux élèves en une fois', async () => {
    await c.reportMany([m.pupils[1], m.pupils[2]], 0);
  });
  const discipline = await phone('discipline', 'conduite-discipline');
  await test.step(`le directeur de discipline ajuste la conduite de ${m.pupils[3]} (+10, motif)`, async () => {
    const d = new ConductPage(discipline);
    await d.open(m.class);
    await d.adjust(m.pupils[3], 2, 'Comportement exemplaire pendant la sortie');
  });
});
