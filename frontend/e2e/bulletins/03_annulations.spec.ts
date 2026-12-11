// Annuler, comme le prévoit le système : proclamation (direction, motif, archive gardée), délibération, E13.
import {test, expect, school} from './fixtures';
import {BulletinsPage} from './pages/bulletins';
import {DeliberationPage} from './pages/deliberation';

const c = school.cancel;

test('proclamation : réimprimer la liste lue, puis l\'annuler (direction, motif)', async ({phone}) => {
  const page = await phone('prefet', 'annulation-proclamation');
  const b = new BulletinsPage(page);
  await b.openClass(c.proclaim);
  await b.proclaim();
  await b.reprintProclamation();
  await b.cancelProclamation('Liste proclamée avant les rattrapages');
});

test('délibération validée puis annulée : les cotes d\'avant reviennent', async ({phone}) => {
  const page = await phone('prefet', 'annulation-deliberation');
  const b = new BulletinsPage(page);
  await b.openClass(c.deliberation);
  await b.openDeliberation();
  const d = new DeliberationPage(page);
  await d.validate();
  await d.cancel();
});

test('E13 appliqué puis annulé : les cotes d\'avant reviennent', async ({phone}) => {
  const page = await phone('titulaire', 'annulation-e13');
  const b = new BulletinsPage(page);
  await b.openClass(c.e13);
  await b.applyE13(c.e13_percents);
  await b.cancelE13();
});
