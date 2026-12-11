// Le primaire en fin d'année : pas de repêchage (le pourcentage décide), un examen manqué → rattrapage proposé.
import {test, expect, school} from './fixtures';
import {BulletinsPage} from './pages/bulletins';
import {DeliberationPage} from './pages/deliberation';

test('primaire — délibération sans repêchage ; l\'examen manqué donne un rattrapage', async ({phone}) => {
  const page = await phone('titulaire', 'primaire-fin-annee');
  const b = new BulletinsPage(page);
  await b.openClass(school.primary.class);
  await b.openDeliberation();
  const d = new DeliberationPage(page);
  const crit = page.getByRole('region', {name: 'Critères de délibération'});
  await expect(crit.locator('li').filter({hasText: 'repêchage dans cette classe'}), 'pas de repêchage au primaire').toContainText('Non');
  await expect(d.summary.getByRole('button').filter({hasText: 'Rattrapages'}), 'un examen manqué : rattrapage proposé').not.toContainText(/^\s*0/);
  await expect(d.summary.getByRole('button').filter({hasText: 'Repêchages'})).toContainText('0');
  await d.validate();
});
