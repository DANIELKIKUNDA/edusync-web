// @vitest-environment jsdom
// Owner, 2026-11-30 (« Je travaille comme… »): the chosen role travels with every API request of the member who chose it;
// never for another account, never on an offline operation replayed later, never on a request without a token.
import {beforeEach, describe, expect, it, vi} from 'vitest';

describe('rôle actif envoyé au serveur', () => {
  let seen: Headers[];
  beforeEach(async () => {
    vi.resetModules(); localStorage.clear(); seen = [];
    window.fetch = vi.fn(async (_i: RequestInfo | URL, init?: RequestInit) => { seen.push(new Headers(init?.headers)); return new Response('{}'); }) as typeof fetch;
  });
  const load = async () => { const m = await import('../src/platform/active_role'); m.installActiveRoleHeader(); return m; };
  const call = (url: string, headers: Record<string, string> = {'Authorization': 'Bearer t'}) => window.fetch(url, {headers});

  it('le rôle choisi part avec chaque requête de ce membre', async () => {
    const m = await load(); m.setActiveMembership('mem-1'); m.rememberActiveRole('role-caisse');
    await call('/api/v1/finance/checkout/search?q=a');
    expect(seen[0].get('X-EduSync-Role')).toBe('role-caisse');
  });
  it('jamais pour un autre compte, ni sans jeton, ni hors de l’API', async () => {
    const m = await load(); m.setActiveMembership('mem-1'); m.rememberActiveRole('role-caisse');
    m.setActiveMembership('mem-2'); await call('/api/v1/access/me');
    m.setActiveMembership('mem-1'); await call('/api/v1/access/me', {}); await call('/icons/logo.svg');
    expect(seen.map(h => h.get('X-EduSync-Role'))).toEqual([null, null, null]);
  });
  it('une opération hors connexion rejouée garde les droits du moment où elle a été faite', async () => {
    const m = await load(); m.setActiveMembership('mem-1'); m.rememberActiveRole('role-caisse');
    await call('/api/v1/finance/checkout/collect', {'Authorization': 'Bearer t', 'X-EduSync-Made-At': '2026-11-30T08:00:00Z'});
    expect(seen[0].get('X-EduSync-Role')).toBeNull();
  });
  it('« Tous mes rôles » efface le choix', async () => {
    const m = await load(); m.setActiveMembership('mem-1'); m.rememberActiveRole('role-caisse'); m.rememberActiveRole(null);
    await call('/api/v1/access/me');
    expect(seen[0].get('X-EduSync-Role')).toBeNull();
  });
});
