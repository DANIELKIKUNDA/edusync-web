// « EduSync doit toujours s'ouvrir » (propriétaire, 28/12/2026) : une seule règle décide qui revient à la connexion.
import {expect, it} from 'vitest';
import {isWithdrawn, readRefusal, refusalCode, refusalSentence, type RefusalCode} from '../src/platform/session_refusal';

const answer = (code?: string) => ({detail: code ? {code, message: 'Session à renouveler'} : 'Session à renouveler'});

it.each(['SESSION_REVOKED', 'PASSWORD_CHANGED', 'ACCOUNT_DISABLED', 'ACCESS_CHANGED', 'SCHOOL_SUSPENDED', 'MFA_REQUIRED'] as RefusalCode[])(
  '%s : retrait confirmé, avec une phrase humaine', code => {
    expect(refusalCode(answer(code))).toBe(code); expect(isWithdrawn(code)).toBe(true);
    expect(refusalSentence(code)).toMatch(/^[A-ZÀ-Ý’].+\.$/); expect(refusalSentence(code)).not.toMatch(/session|révoqu|expir/i);
  });

it('un cookie perdu, une session inconnue ou une réponse illisible ne prouvent aucun retrait', async () => {
  for (const body of [answer('COOKIE_MISSING'), answer('SESSION_NOT_FOUND'), answer(), answer('toString'), null, 'texte', {}])
    expect(isWithdrawn(refusalCode(body))).toBe(false);
  expect(await readRefusal(new Response('<html>', {status: 401}))).toBe('SESSION_NOT_FOUND');
});
