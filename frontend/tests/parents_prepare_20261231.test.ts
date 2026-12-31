import {afterEach, beforeEach, expect, test, vi} from 'vitest';
import {type Child, type Home, kept, partsOf, prepare} from '../src/parents/api';

const opened = {payments: true, bulletins: true, attendance: false, conduct: true, homework: true, bulletin_rule: 'FREE' as const};
const child = (id: string, o = opened): Child => ({id, full_name: 'KASONGO MBUYI Daniel', matricule: 'M1', class_label: '3e A', section_label: 'Primaire',
  school: {id: 's', name: 'École'}, opened: o});

const store = new Map<string, string>();
const memory = {getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v); }, removeItem: (k: string) => { store.delete(k); }};
beforeEach(() => { store.clear(); vi.stubGlobal('localStorage', memory); });
afterEach(() => { vi.unstubAllGlobals(); });

test('seules les parties que l’école a ouvertes sont lues', () => {
  expect(partsOf(child('a'))).toEqual(['news', 'homework', 'payments', 'results', 'conduct']);
  expect(partsOf(child('b', {...opened, payments: false, bulletins: false, conduct: false, homework: false, attendance: true}))).toEqual(['news', 'presence']);
});

test('en ligne, tout ce que le parent ouvrira est gardé : chaque enfant, le bulletin, les derniers reçus — une fois par dix minutes', async () => {
  const asked: string[] = [];
  const payments = Array.from({length: 7}, (_, i) => ({id: `p${i}`, receipt: `R${i}`, paid_at: '2026-12-01', amount: '10', currency: 'USD', cancelled: i === 0, for: ['Septembre']}));
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const path = String(url).replace('/api/v1/parent', ''); asked.push(path);
    if (path === '/refresh') return new Response(JSON.stringify({access_token: 't'}), {status: 200});
    if (path.endsWith('.pdf')) return new Response('pdf', {status: 200});
    if (path.endsWith('/payments')) return new Response(JSON.stringify({late: [], late_labels: [], now: [], paid: [], fees: [], payments}), {status: 200});
    if (path.endsWith('/results')) return new Response(JSON.stringify({kept_back: null, columns: [], bulletin: true}), {status: 200});
    return new Response(JSON.stringify({items: []}), {status: 200});
  }));
  vi.stubGlobal('caches', {open: async () => ({put: async () => undefined, match: async () => undefined, delete: async () => true})});
  const home: Home = {parent: {full_name: 'P', phone: '+243'}, children: [child('a'), child('b', {...opened, payments: false, bulletins: false})]};
  const done = await prepare(home, 1_000_000_000);
  expect(asked).toContain('/letters');
  expect(asked).toContain('/children/a/bulletin.pdf');
  expect(asked.filter(p => p.startsWith('/children/a/receipts/'))).toEqual(['p1', 'p2', 'p3', 'p4', 'p5'].map(id => `/children/a/receipts/${id}.pdf`));
  expect(asked.some(p => p.startsWith('/children/b/payments') || p.startsWith('/children/b/results'))).toBe(false);
  expect(kept('/children/b/conduct')).not.toBeNull();
  expect(done).toBeGreaterThan(8);
  expect(await prepare(home, 1_000_000_000 + 60_000)).toBe(0);          // not again within ten minutes
});

test('le parent se déconnecte pendant la préparation : rien de plus n’est gardé sur le téléphone', async () => {
  const {forget} = await import('../src/parents/api');
  let release: () => void = () => undefined;
  const gate = new Promise<void>(res => { release = res; });
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const path = String(url).replace('/api/v1/parent', '');
    if (path === '/refresh') return new Response(JSON.stringify({access_token: 't'}), {status: 200});
    if (path === '/letters') await gate;                                         // the first read is slow
    return new Response(JSON.stringify({items: []}), {status: 200});
  }));
  vi.stubGlobal('caches', {open: async () => ({put: async () => undefined, match: async () => undefined, delete: async () => true}), delete: async () => true});
  const running = prepare({parent: {full_name: 'P', phone: '+243'}, children: [child('z')]}, 9_000_000_000);
  await new Promise(res => setTimeout(res, 20));
  forget(); release(); await running;
  expect([...store.keys()].filter(k => k.startsWith('edusync.parents./'))).toEqual([]);
});
