// Robot bulletins — Playwright Test (propriétaire, 11/12/2026 : « à chaque niveau appliquer des vrais patterns »).
// Joué sur un TÉLÉPHONE Android simulé (le module sera utilisé à 99 % sur téléphone), une fiche par écran (pages/),
// une trace complète gardée à chaque échec (npx playwright show-trace), rapport HTML en artefact.
// Lancé par .github/workflows/bulletin-robot.yml après bulletin_robot_seed.py (école fictive, base jetable).
import {defineConfig, devices} from '@playwright/test';

const out = process.env.ROBOT_OUT || 'robot-bulletins';
export default defineConfig({
  testDir: './bulletins',
  outputDir: `${out}/playwright`,
  fullyParallel: false, workers: 1,           // one school year, in order: titular, préfet, titular, préfet
  retries: 0,                                 // a flaky step is a defect to understand, never retried away
  timeout: 15 * 60_000,
  expect: {timeout: 20_000},
  reporter: [['list'], ['html', {outputFolder: `${out}/rapport`, open: 'never'}], ['json', {outputFile: `${out}/resultats.json`}]],
  use: {
    baseURL: process.env.ROBOT_APP || 'http://127.0.0.1:5380/',
    locale: 'fr-FR', timezoneId: 'Africa/Lubumbashi',
    trace: 'retain-on-failure', screenshot: 'only-on-failure', video: 'off',
    actionTimeout: 20_000, navigationTimeout: 60_000, acceptDownloads: true,
    ...(process.env.ROBOT_CHROME ? {launchOptions: {executablePath: process.env.ROBOT_CHROME}} : {}),
  },
  projects: [{
    name: 'telephone',
    // a modest Android phone: small screen, touch, mobile user agent
    use: {...devices['Pixel 5'], viewport: {width: 360, height: 740}, deviceScaleFactor: 2},
  }],
});
