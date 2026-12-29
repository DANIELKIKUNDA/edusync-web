// Les 30 jours gratuits (propriétaire, 28/12/2026), vus par une école sur téléphone : à l'accueil, puis dans « Mon abonnement ».
import {mkdirSync} from 'node:fs';
import {test, expect, phoneQuality} from './fixtures';

const OUT = `${process.env.ROBOT_OUT || 'robot-bulletins'}/essai-gratuit`; mkdirSync(OUT, {recursive: true});

test('essai gratuit — l’école sait combien de jours il lui reste, et ce qu’elle paiera', async ({phone}) => {
  const p = await phone('sf_admin', 'essai-gratuit');
  const notice = p.getByRole('button', {name: /Encore 2[34] jours gratuits/});
  await expect(notice).toBeVisible({timeout: 30_000});
  await p.screenshot({path: `${OUT}/01-accueil.png`, fullPage: true}); await phoneQuality(p, 'Accueil pendant l’essai');
  await notice.click();
  await expect(p.getByRole('heading', {name: /Encore 2[34] jours gratuits/})).toBeVisible();
  await expect(p.getByText('Pédagogie', {exact: true}).locator('visible=true').first()).toBeVisible();
  await expect(p.getByText('30 $ par mois')).toBeVisible();
  await p.screenshot({path: `${OUT}/02-mon-abonnement.png`, fullPage: true}); await phoneQuality(p, 'Mon abonnement pendant l’essai');
});
