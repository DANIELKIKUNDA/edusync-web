import {expect, test} from 'vitest';
import {platformScreens} from '../src/offline/platform_copies';
import {cacheablePlatformPath} from '../src/platform/offline_session';

test('chaque module du menu prépare son premier écran et ses filtres, aux adresses mêmes des écrans', () => {
  const all = platformScreens(['dashboard', 'schools', 'organisations', 'access', 'team', 'billing', 'notifications', 'audit', 'diagnostics', 'messaging']);
  for (const url of ['/api/v1/platform/schools-page?sort=name&limit=25', '/api/v1/platform/schools-page?config=COMPLETE&sort=name&limit=25',
    '/api/v1/platform/organisations', '/api/v1/platform/identities?status=ACTIVE&limit=25', '/api/v1/platform/team/roles',
    '/api/v1/platform/billing/subscriptions?limit=200', '/api/v1/platform/notification-campaigns?severity=INFO&limit=25',
    '/api/v1/platform/audit-log?sort=newest&limit=50', '/api/v1/platform/system/health', '/api/v1/platform/messaging/wallets?limit=30']) expect(all).toContain(url);
  // every one of them may be kept on the device (the same rule as any read: never sessions, MFA or exports)
  for (const url of all) expect(cacheablePlatformPath(url.split('?')[0])).toBe(true);
});

test('seulement ce que le menu ouvre', () => {
  expect(platformScreens(['dashboard'])).toEqual(['/api/v1/platform/dashboard']);
  expect(platformScreens([])).toEqual([]);
});

test('les filtres dont les choix viennent des données : rôles des utilisateurs, actions du journal', async () => {
  const {followUps} = await import('../src/offline/platform_copies');
  expect(followUps('/api/v1/platform/identities/filters', {roles: [{code: 'CAISSIER', label: 'Caissier', level: 'SCHOOL'}]}))
    .toEqual(['/api/v1/platform/identities?role=CAISSIER&limit=25']);
  expect(followUps('/api/v1/platform/audit-log?sort=newest&limit=50', {items: [], actions: ['MFA_VERIFIED']}))
    .toEqual(['/api/v1/platform/audit-log?action=MFA_VERIFIED&sort=newest&limit=50']);
  expect(followUps('/api/v1/platform/organisations', {items: []})).toEqual([]);
});

test('recherche sans réseau : seulement dans une liste gardée complète, par nom, code ou e-mail', async () => {
  const {searchKept, platformScreens} = await import('../src/offline/platform_copies');
  const kept = {items: [{name: 'Collège Saint-Joseph', code: 'CSJ'}, {name: 'Institut Maendeleo', code: 'IMA'}], next_cursor: null};
  expect(searchKept(kept, 'joseph')).toEqual({items: [kept.items[0]], next_cursor: null, device_search: true});
  expect(searchKept({items: kept.items, next_cursor: 'x'}, 'joseph')).toBeNull();           // more pages exist: no answer
  expect(searchKept({items: kept.items, total: 2}, 'ima')).toMatchObject({total: 1});
  expect(platformScreens(['schools', 'access', 'team'])).toEqual(expect.arrayContaining(['/api/v1/platform/schools-page?status=ACTIVE&sort=name&limit=25',
    '/api/v1/platform/identities?scope=PLATFORM&limit=25', '/api/v1/platform/team/users?status=PENDING&limit=25']));
});

test('une liste sans pages (Organisations) se cherche aussi sur l’appareil', async () => {
  const {searchKept} = await import('../src/offline/platform_copies');
  expect(searchKept({items: [{name: 'Réseau Saint-Paul'}, {name: 'Groupe Amani'}]}, 'amani', false)).toMatchObject({items: [{name: 'Groupe Amani'}]});
  expect(searchKept({items: [{name: 'Groupe Amani'}]}, 'amani', true)).toBeNull();           // paged, no marker: no answer
});
