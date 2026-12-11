// Étape 3, partie 2 (11/12/2026) — une action de fin d'année sans réseau : le préfet proclame, le réseau coupé ; la
// proclamation est gardée sur le téléphone et part au retour du réseau (bulletin_verify.py le vérifie dans la base).
import {test, expect, school} from './fixtures';
import {BulletinsPage} from './pages/bulletins';

test('sans réseau — le préfet proclame ; la proclamation part au retour du réseau', async ({phone}) => {
  const page = await phone('prefet', 'proclamation-hors-ligne');
  const b = new BulletinsPage(page);
  const cls = school.cancel.deliberation;              // a secondary class of the whole year, 1st period not proclaimed
  await b.openClass(cls);
  await page.waitForTimeout(25_000);                   // the background preparation of the Pédagogie copies
  await page.context().setOffline(true);
  await test.step(`réseau coupé : ${cls} › « Proclamer — 1re période »`, async () => {
    await b.openClass(cls);
    await b.column('P1');
    await page.getByRole('button', {name: /^Proclamer — /}).click();
    const ask = page.getByRole('alertdialog', {name: 'Proclamer quand même ?'});
    if (await ask.isVisible().catch(() => false)) await ask.getByRole('button', {name: 'Proclamer quand même'}).click();
    await expect(page.getByText(/Proclamation : gardé sur l’appareil/)).toBeVisible();
  });
  await test.step('le réseau revient : la proclamation est envoyée', async () => {
    await page.context().setOffline(false);
    await page.waitForTimeout(20_000);                 // the outbox replays as soon as the network is back
  });
});
