// Onglet Synchronisation (robot hors connexion, 31/12/2026) : ce que gardent les appareils, dit sans mentir.
import {describe, expect, it} from 'vitest';
import {deviceLabel, snapshot} from '../src/offline/device_report';
import {headline, installationState, offlineCash} from '../src/sync_view';
import {cacheableSchoolPath} from '../src/platform/offline_session';
import type {OutboxRequest} from '../src/offline/outbox';

const NOW = Date.parse('2026-12-31T18:00:00Z');
const row = (o: Partial<OutboxRequest>): OutboxRequest => ({id: 'r', scope: 's', method: 'POST', path: '/api/v1/finance/checkout/collect', body: '{}',
  idempotencyKey: 'k', kind: 'PAYMENT', label: 'Encaissement', createdAt: '2026-12-31T08:00:00.000Z', attempts: 0, status: 'PENDING', ...o});

describe('l’instantané de la file de cet appareil', () => {
  it('compte les opérations en attente, garde la plus ancienne et chaque refus avec sa raison', () => {
    const s = snapshot([row({id: 'a', createdAt: '2026-12-31T09:00:00.000Z'}), row({id: 'b'}),
      row({id: 'c', status: 'CONFLICT', idempotencyKey: 'k3', lastError: 'Caisse d’un jour passé'})], NOW, 'dev-1', 'Téléphone Android · Chrome');
    expect(s.pending).toBe(2); expect(s.oldest_pending_at).toBe('2026-12-31T08:00:00.000Z');
    expect(s.refusals).toEqual([{operation_key: 'k3', label: 'Encaissement', reason: 'Caisse d’un jour passé', made_at: '2026-12-31T08:00:00.000Z'}]);
    expect(s.device_id).toBe('dev-1'); expect(s.last_sync_at).toBe('2026-12-31T18:00:00.000Z');
  });
  it('un nom d’appareil que l’administrateur reconnaît', () => {
    expect(deviceLabel('Mozilla/5.0 (Linux; Android 13; SM-A145F) AppleWebKit/537.36 Chrome/128.0 Mobile Safari/537.36')).toBe('Téléphone Android · Chrome');
    expect(deviceLabel('Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/128.0 Safari/537.36 Edg/128.0')).toBe('Ordinateur Windows · Edge');
  });
});

describe('ce que dit l’en-tête', () => {
  const fresh = new Date(NOW - 30_000).toISOString(), old = '2026-12-31T12:05:00Z';
  it('« Tout est synchronisé » seulement avec des nouvelles fraîches et rien en attente', () => {
    expect(headline({as_of: fresh, devices_pending: 0, devices_refused: 0}, {pending: 0, conflicts: 0}, true, NOW).text).toBe('Tout est synchronisé');
    expect(headline({as_of: fresh, devices_pending: 3}, {pending: 0, conflicts: 0}, true, NOW).text).toContain('3 opération(s) en attente');
  });
  it('hors connexion, il dit l’heure de ses dernières nouvelles, jamais « tout est synchronisé »', () => {
    const h = headline({as_of: old, devices_pending: 0}, {pending: 2, conflicts: 0}, false, NOW);
    expect(h.text).toMatch(/^Dernières nouvelles du serveur : \d\d:\d\d · 2 en attente sur cet appareil$/);
    expect(headline(null, {pending: 0, conflicts: 0}, false, NOW).text).toBe('Hors connexion : état du serveur inconnu');
  });
  it('un refus passe avant tout', () => {
    expect(headline({as_of: fresh, devices_refused: 1}, {pending: 0, conflicts: 0}, true, NOW).tone).toBe('warn');
    expect(headline({as_of: fresh}, {pending: 0, conflicts: 2}, true, NOW).text).toBe('2 opération(s) de cet appareil à vérifier');
  });
});

describe('les appareils et la caisse hors connexion', () => {
  it('l’état de chaque appareil', () => {
    const base = {installation_id: 'i', user_id: 'u', member: 'Robot', device_id: null, label: 'Téléphone', last_sync_at: null, reported_at: '2026-12-31T17:00:00Z'};
    expect(installationState({...base, pending: 0, oldest_pending_at: null, open_refusals: 1, state: 'REFUSED'}, NOW)).toEqual({tone: 'bad', text: '1 refus à régler'});
    expect(installationState({...base, pending: 0, oldest_pending_at: null, open_refusals: 0, state: 'SYNCED'}, NOW).text).toBe('À jour');
  });
  it('le vrai réglage de l’école, pas une valeur fixe', () => {
    expect(offlineCash({offline_cash_holders: 2}).value).toBe('Autorisée');
    expect(offlineCash({offline_cash_holders: 0}).value).toBe('Fermée');
  });
  it('les deux lectures restent lisibles sans internet', () => {
    expect(cacheableSchoolPath('/api/v1/sync/installations')).toBe(true);
    expect(cacheableSchoolPath('/api/v1/sync/refusals')).toBe(true);
    expect(cacheableSchoolPath('/api/v1/sync/installations/x/report')).toBe(false);
  });
});

describe('le lien de l’appareil suit le serveur', () => {
  it('autorisé depuis le bureau : la copie l’apprend ; révoqué : elle l’oublie', async () => {
    const {authorizedDevice, sendSnapshot} = await import('../src/offline/device_report');
    const store: Record<string, string> = {};
    Object.defineProperty(globalThis, 'localStorage', {configurable: true, value: {getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => { store[k] = v; }, removeItem: (k: string) => { delete store[k]; }}});
    (globalThis as any).window = globalThis;
    const answers = [{device_id: 'dev-9', device_authorized: true}, {device_id: null, device_authorized: false}];
    (globalThis as any).fetch = async () => new Response(JSON.stringify(answers.shift()), {status: 200, headers: {'Content-Type': 'application/json'}});
    const body = {label: 'x', pending: 0, oldest_pending_at: null, last_sync_at: null, device_id: null, refusals: []};
    await sendSnapshot('t', body, 's:u'); expect(authorizedDevice('s:u')).toBe('dev-9');
    await sendSnapshot('t', body, 's:u'); expect(authorizedDevice('s:u')).toBeNull();
  });
});
