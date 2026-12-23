import {describe, expect, it} from 'vitest';
import {promiseDates, withUnsent, type AgentFamilies, type AgentFamily} from '../src/finance_agent';
import {dailyScreens} from '../src/offline/screen_copies';

const family = (id: string): AgentFamily => ({family_id: id, family_name: id, contact_name: '', contact_phone: '', months_late: 2, promise_broken: true,
  reasons: ['Promesse non tenue : devait payer le 20/12', '2 mois en retard : Octobre, Novembre'], amounts: [], last_paid_on: null, children: [], answer: null});
const data = (): AgentFamilies => ({as_of: '2026-12-23', may_record: true, call: [family('A'), family('B')], waiting: [], tried: [], dispute: []});

describe('agent finance', () => {
  it('moves the family at once when its answer waits for the network, the last answer wins', () => {
    const start = data();
    const out = withUnsent(start, [{family_id: 'A', outcome: 'UNREACHABLE', promised_on: null, note: null}, {family_id: 'A', outcome: 'PROMISE', promised_on: '2026-12-26', note: null}]);
    expect([out.call.map(f => f.family_id), out.tried.length, out.waiting.length]).toEqual([['B'], 0, 1]);
    expect(out.waiting[0].reasons).toEqual(['A promis de payer le 26/12', '2 mois en retard : Octobre, Novembre']);
    expect(start.call).toHaveLength(2);
  });
  it('offers future dates only, each once', () => {
    expect(promiseDates(new Date(2026, 11, 23)).map(d => d.day)).toEqual(['2026-12-24', '2026-12-26', '2026-12-30', '2026-12-31']);
    expect(promiseDates(new Date(2026, 11, 31)).map(d => d.day)).toEqual(['2027-01-01', '2027-01-02', '2027-01-07']);
  });
  it('keeps the lists on the device only for whoever may read them', () => {
    const copies = (p: string[]) => dailyScreens(p, 'Y').filter(u => u.includes('/agent/'));
    expect(copies(['students.read'])).toEqual([]);
    expect(copies(['finance.cash.close'])).toEqual(['/api/v1/finance/agent/today']);
    expect(copies(['finance.recovery.monthly.read', 'finance.recovery.tab.unpaid'])).toHaveLength(2);
  });
});
