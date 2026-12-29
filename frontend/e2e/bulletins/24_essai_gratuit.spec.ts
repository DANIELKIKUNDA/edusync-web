// Les 30 jours gratuits (propriétaire, 28/12/2026), vus par une école sur téléphone : à l'accueil, puis dans « Mon abonnement ».
import {mkdirSync} from 'node:fs';
import {test, expect, phoneQuality} from './fixtures';

const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/essai-gratuit`; mkdirSync(OUT, {recursive: true});

test('essai gratuit — l’école sait combien de jours il lui reste, et ce qu’elle paiera', async ({phone}) => {
  const p = await phone('sf_admin', 'essai-gratuit');
  const notice = p.getByRole('button', {name: /Encore 2[34] jours gratuits/});
  await expect(notice).toBeVisible({timeout: 30_000});
  await p.screenshot({path: `${OUT}/01-accueil.png`, fullPage: true}); await phoneQuality(p, 'Accueil pendant l’essai');
  await test.step('EduSync propose de faire sonner ce téléphone, à l’accueil', async () => {
    await p.addInitScript(() => {                                                    // the person says yes; the windowless Chromium of the CI says no by itself
      Object.defineProperty(Notification, 'permission', {configurable: true, get: () => 'granted'});
      Notification.requestPermission = async () => 'granted';
    });
    await p.reload();
    await expect(p.getByText('Ne manquez aucun message')).toBeVisible({timeout: 30_000});
    await expect(p.getByRole('button', {name: 'Plus tard'})).toBeVisible();
    await p.screenshot({path: `${OUT}/01b-alerte.png`, fullPage: true}); await phoneQuality(p, 'Accueil avec l’offre d’alerte');
    await p.getByRole('button', {name: 'Activer l’alerte'}).click();
    await expect(p.getByText('Cet appareil sonnera pour vos messages.')).toBeVisible();
    await expect(p.getByText('Ne manquez aucun message')).toHaveCount(0);
  });
  await notice.click();
  await expect(p.getByRole('heading', {name: /Encore 2[34] jours gratuits/})).toBeVisible();
  await expect(p.getByText('Pédagogie', {exact: true}).locator('visible=true').first()).toBeVisible();
  await expect(p.getByText('30 $ par mois')).toBeVisible();
  await p.screenshot({path: `${OUT}/02-mon-abonnement.png`, fullPage: true}); await phoneQuality(p, 'Mon abonnement pendant l’essai');
});
