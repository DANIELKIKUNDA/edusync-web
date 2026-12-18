import {describe, expect, it} from 'vitest';
import {explainHttpError, friendlyError, shownMessage, TECHNICAL_SENTENCE} from '../src/platform/errors';

// Production 2026-12-16 : une erreur SQL brute est arrivée à l'écran. Plus jamais de texte de programme montré.
const SQL = '(psycopg.errors.CheckViolation) new row for relation "class_assignments" violates check constraint "class_assignments_check" [SQL: UPDATE class_assignments SET effective_until=%(d)s] [parameters: {\'d\': datetime.date(2026, 9, 14)}]';

describe('aucun texte technique à l’écran', () => {
  it('un refus serveur technique devient une phrase', () => {
    expect(explainHttpError(409, {detail: SQL})).toBe(TECHNICAL_SENTENCE);
    expect(explainHttpError(404, {detail: "'class_id'"})).toBe(TECHNICAL_SENTENCE);
  });
  it('une phrase écrite pour les gens passe telle quelle', () => {
    const ok = 'L’abandon ne peut pas être daté du 14/09/2026 : l’élève est inscrit dans sa classe depuis le 20/09/2026.';
    expect(explainHttpError(409, {detail: ok})).toBe(ok);
    expect(shownMessage(new Error(ok))).toBe(ok);
  });
  it('les erreurs du navigateur et du programme sont remplacées', () => {
    expect(shownMessage(new Error(SQL))).not.toMatch(/SQL|psycopg|class_assignments/);
    expect(friendlyError(new Error("Cannot read properties of undefined (reading 'id')"))).not.toMatch(/undefined/);
    expect(shownMessage(new Error('Unexpected token < in JSON at position 0'), 'Envoi impossible.')).toBe('Envoi impossible.');
    expect(shownMessage(new TypeError('Failed to fetch'))).toMatch(/Connexion interrompue/);
    expect(shownMessage('bizarre', 'Données indisponibles')).toBe('Données indisponibles');
  });
});
