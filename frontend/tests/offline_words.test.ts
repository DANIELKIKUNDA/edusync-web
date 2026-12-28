import {expect, it} from 'vitest';
import {dataAge, offlineWords} from '../src/platform/offline_words';

it('chaque personne lit son propre travail, jamais celui d’un autre', () => {
  expect(offlineWords('SCHOOL', ['finance.checkout.collect', 'enrollments.create'])).toBe('Vos paiements et inscriptions sont gardés et partiront seuls.');
  const teacher = offlineWords('SCHOOL', ['pedagogy.grades.enter', 'pedagogy.attendance.take', 'pedagogy.conduct.report']);
  expect(teacher).toBe('Vos cotes et appels sont gardés et partiront seuls.');
  expect(teacher).not.toMatch(/caisse|paiement|clôture|argent/i);
  expect(offlineWords('SCHOOL', ['enrollments.create'])).toBe('Vos inscriptions sont gardées et partiront seules.');
  expect(offlineWords('SCHOOL', ['pedagogy.conduct.report'])).toBe('Vos faits de conduite sont gardés et partiront seuls.');
  expect(offlineWords('SCHOOL', ['finance.recovery.monthly.read', 'students.read'])).toBe('Vos écrans restent ouverts.');      // promoteur : il ne saisit rien
  expect(offlineWords('ORGANISATION')).toBe('Vos tableaux restent ouverts.');
  expect(offlineWords('PLATFORM', ['platform.team.manage'])).toBe('Vous pouvez consulter ; agir demande Internet.');
});
it('reste court : deux lignes au plus sur un téléphone', () => {
  const all = ['finance.checkout.collect', 'pedagogy.grades.enter', 'pedagogy.attendance.take', 'enrollments.create', 'personnel.create', 'stewardship.manage', 'settings.school_identity.update'];
  expect(`Hors connexion. ${offlineWords('SCHOOL', all)} ${dataAge(Date.now())}.`.length).toBeLessThan(100);
});
it('dit simplement l’âge des données', () => {
  const now = new Date(2026, 11, 28, 9, 0).getTime();
  expect(dataAge(new Date(2026, 11, 28, 6, 56).getTime(), now)).toBe('Données de 06:56');
  expect(dataAge(new Date(2026, 11, 27, 18, 5).getTime(), now)).toBe('Données d’hier à 18:05');
  expect(dataAge(new Date(2026, 11, 20, 8, 0).getTime(), now)).toBe('Données du 20 décembre');
  expect(dataAge(new Date(2026, 11, 20, 8, 0).getTime(), new Date(2027, 0, 5).getTime())).toBe('Données du 20 décembre 2026');
});
