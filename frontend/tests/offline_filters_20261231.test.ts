// Robot hors connexion (31/12/2026, école fictive, mode avion) : les filtres qui demandaient le réseau.
import {afterEach, describe, expect, it} from 'vitest';
import {dailyScreens, recoveryDetailScreens, unpaidScreens} from '../src/offline/screen_copies';
import {setSchoolCurrency} from '../src/school_currency';

const Y = 'year-1', now = new Date(2026, 11, 31, 10);
const FIN = ['finance.recovery.monthly.read', 'finance.analysis.by_fee.read'];
afterEach(() => setSchoolCurrency('CDF'));

describe('« Devise » : FC et USD sont gardés tous les deux', () => {
  it('le suivi mensuel, le résumé des impayés et la synthèse école dans les deux devises, celle de l’école d’abord', () => {
    setSchoolCurrency('USD');
    const u = dailyScreens(FIN, Y, now);
    const usd = u.indexOf('/api/v1/finance/recovery/monthly?year_id=year-1&currency=USD');
    const cdf = u.indexOf('/api/v1/finance/recovery/monthly?year_id=year-1&currency=CDF');
    expect(usd).toBeGreaterThan(-1); expect(cdf).toBeGreaterThan(usd);
    expect(u).toContain('/api/v1/finance/recovery/summary/school?year_id=year-1&currency=CDF');
    expect(u).toContain('/api/v1/finance/recovery/unpaid-summary?currency=USD');
    expect(u).toContain('/api/v1/finance/fees/overview?currency=USD');
  });
  it('registre et synthèse de chaque classe dans les deux devises', () => {
    const u = recoveryDetailScreens([{id: 'c1'}], [], Y);
    for (const c of ['CDF', 'USD']) {
      expect(u).toContain(`/api/v1/finance/recovery/class-register?class_id=c1&year_id=year-1&currency=${c}`);
      expect(u).toContain(`/api/v1/finance/recovery/summary/class?year_id=year-1&currency=${c}&class_id=c1`);
    }
  });
  it('« Qui n’a pas payé ? » dans l’autre devise : l’année entière et chaque frais', () => {
    const u = unpaidScreens([{id: 'f1', periods: []}], Y, '2026-09-01', now);
    expect(u).toContain('/api/v1/finance/recovery/direction-report?year_id=year-1&currency=USD&as_of=2026-12-31');
    expect(u).toContain('/api/v1/finance/recovery/direction-report?year_id=year-1&currency=USD&fee_type_id=f1&as_of=2026-12-31');
  });
});

describe('« Type de frais » des synthèses par section et école', () => {
  it('une vue par type de frais, dans chaque devise', () => {
    const u = recoveryDetailScreens([], [{id: 's1'}], Y, ['f1', 'f2']);
    for (const c of ['CDF', 'USD']) {
      expect(u).toContain(`/api/v1/finance/recovery/summary/section?year_id=year-1&currency=${c}&section_id=s1`);
      expect(u).toContain(`/api/v1/finance/recovery/summary/section?year_id=year-1&currency=${c}&section_id=s1&fee_type_id=f2`);
      expect(u).toContain(`/api/v1/finance/recovery/summary/school?year_id=year-1&currency=${c}&fee_type_id=f1`);
    }
    expect(u.filter(x => x.includes('/recovery/fees?')).length).toBe(1);
  });
});

describe('Surveillance, Documents et Paramètres', () => {
  it('chaque état × domaine de la Surveillance', () => {
    const u = dailyScreens(['students.read'], Y, now);
    expect(u).toContain('/api/v1/supervision/incidents?state=resolved&domain=');
    expect(u).toContain('/api/v1/supervision/incidents?state=active&domain=DISCIPLINE');
    expect(u.filter(x => x.startsWith('/api/v1/supervision/incidents')).length).toBe(30);             // 3 states × 10 domains (01/01/2027)
  });
  it('les sections des Paramètres, seulement pour qui a un droit des Paramètres', () => {
    const admin = dailyScreens(['settings.school_identity.read'], Y, now);
    // « Qui voit quoi » only for who manages the accesses (01/01/2027: no copy asked without its right, no 403 on the school's bandwidth)
    expect(admin).not.toContain('/api/v1/settings/visibility-policy');
    expect(dailyScreens(['access.roles.manage'], Y, now)).toContain('/api/v1/settings/visibility-policy');
    for (const k of ['payment-policy', 'document-settings', 'policies/ENROLLMENT'])
      expect(admin).toContain(`/api/v1/settings/${k}`);
    expect(admin).toContain('/api/v1/settings/admission-conditions?year_id=year-1');
    expect(admin).not.toContain('/api/v1/settings/fee-schedules?year_id=year-1');                  // needs settings.tariffs.read
    expect(dailyScreens(['settings.tariffs.read'], Y, now)).toContain('/api/v1/settings/fee-schedules?year_id=year-1');
    expect(admin).toContain('/api/v1/finance/checkout/print-settings');
    expect(dailyScreens(['students.read'], Y, now).some(x => x.startsWith('/api/v1/settings/payment-policy'))).toBe(false);
  });
  it('« Mes documents » pour qui lit les documents', () => {
    expect(dailyScreens(['documents.history.read'], Y, now)).toContain('/api/v1/documents/history?offset=0&limit=50&scope=mine');
  });
});

describe('Suivi des frais, Décisions financières, Rapports', () => {
  it('« Classe » et « Situation » du suivi des frais', async () => {
    const {feeSectionScreens} = await import('../src/offline/screen_copies');
    const u = feeSectionScreens([{id: 'c1', section_id: 's1'}]);
    expect(u).toContain('/api/v1/finance/fees/students?currency=CDF&class_id=c1&limit=200');
    expect(u).toContain('/api/v1/finance/fees/students?currency=CDF&section_id=s1&status=NOT_IN_ORDER&limit=200');
  });
  it('les onglets des décisions et l’analyse de gestion', () => {
    const u = dailyScreens(['finance.decisions.read', 'finance.reports.periodic.generate'], Y, now);
    expect(u).toContain('/api/v1/finance/controls/credits?status=REFUNDED');
    expect(u).toContain('/api/v1/finance/controls/payment-rhythm-suggestions');
    expect(u).not.toContain('/api/v1/finance/reports/analysis/fees');                         // its own right, below
    expect(dailyScreens(['finance.analysis.by_fee.read'], Y, now)).toContain('/api/v1/finance/reports/analysis/fees');
  });
});

describe('ce que l’appareil a le droit de garder', async () => {
  const {cacheablePlatformPath, cacheableSchoolPath, OFFLINE_POLICY} = await import('../src/platform/offline_session');
  it('les listes de la plateforme ouvertes en ligne, jamais les secrets', () => {
    for (const path of ['/api/v1/platform/schools-page', '/api/v1/platform/school-openings', '/api/v1/platform/organisations', '/api/v1/platform/billing/subscriptions', '/api/v1/platform/billing/catalog'])
      expect(cacheablePlatformPath(path)).toBe(true);
    for (const path of ['/api/v1/platform/messaging/config', '/api/v1/platform/billing/export', '/api/v1/auth/platform/mfa'])
      expect(cacheablePlatformPath(path)).toBe(false);
    expect(OFFLINE_POLICY.PLATFORM.maxReads).toBeGreaterThanOrEqual(400);
  });
  it('le palmarès et les classes du portail parents côté école', () => {
    expect(cacheableSchoolPath('/api/v1/pedagogy/honours/sections')).toBe(true);
    expect(cacheableSchoolPath('/api/v1/pedagogy/honours/section')).toBe(true);
    expect(cacheableSchoolPath('/api/v1/parents/classes')).toBe(true);
    expect(cacheableSchoolPath('/api/v1/parents/codes')).toBe(false);
  });
});
