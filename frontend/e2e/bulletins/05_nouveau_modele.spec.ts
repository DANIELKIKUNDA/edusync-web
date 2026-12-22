// « Le bulletin de cette année est arrivé » — tous les changements de l'État : ordre, cours non enseigné, cours retiré,
// cours ajouté, puis un changement abandonné (annulé sans rien modifier).
import {test, expect, school} from './fixtures';
import {BulletinsPage} from './pages/bulletins';
import {ModelChangeDialog} from './pages/model_change';

const cls = school.model_change.class;

test('nouveau bulletin : ordre changé, cours pas enseigné ici, cours retiré, cours ajouté par l\'État — appliqué', async ({phone}) => {
  const page = await phone('prefet', 'modele-variantes');
  const b = new BulletinsPage(page);
  await b.openClass(cls);
  await b.openModelChange();
  const dlg = new ModelChangeDialog(page);
  const moved = await dlg.moveUp(2);
  const untaught = await dlg.notTaughtHere(4);
  const removed = await dlg.removeLine(5);
  const added = await dlg.addStateCourse('Ent');
  const diffs = await dlg.differences();
  expect(diffs, `les changements sont listés (${moved}, ${untaught}, ${removed}, ${added})`).not.toBe('');
  await dlg.apply();
  await dlg.close();
  await b.openClass(cls);
  await b.printBulletins(`${cls} bulletin après ordre et cours changés`);
  await b.expectInHistory(cls, 'Appliqué');
});

test('nouveau bulletin commencé puis abandonné : rien ne change', async ({phone}) => {
  const page = await phone('prefet', 'modele-annule');
  const b = new BulletinsPage(page);
  await b.openClass(cls);
  await b.openModelChange();
  const dlg = new ModelChangeDialog(page);
  await dlg.setPoints(0, x => x + 10);
  await dlg.cancelChange();
  await b.expectInHistory(cls, 'Annulé');
});

// 22/12/2026 (propriétaire) — le titulaire change aussi le bulletin de sa classe ; avec des classes parallèles (1re CG A et B),
// un seul le fait pour toutes. Ici il le prépare pour la 1re CG B puis l'abandonne : rien ne change, l'historique dit qui.
test('le titulaire : nouveau bulletin de sa classe préparé puis abandonné, l\'historique dit qui', async ({phone}) => {
  const page = await phone('titulaire', 'modele-titulaire');
  const b = new BulletinsPage(page);
  await b.openClass('1re CG B');
  await b.openModelChange();
  const dlg = new ModelChangeDialog(page);
  await dlg.setPoints(0, x => x + 10);
  await dlg.cancelChange();
  await b.expectInHistory('1re CG B', 'Annulé');
  const row = page.getByRole('region', {name: 'Changements de bulletin'}).locator('li').filter({hasText: 'Annulé'}).first();
  await expect(row.locator('.pmh-who'), 'le nom de celui qui l\'a préparé').toContainText('préparé par');
});
