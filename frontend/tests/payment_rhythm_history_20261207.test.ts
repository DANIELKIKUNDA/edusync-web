// Owner, 2026-12-07: a family already paying 69 000 FC since September (reprise) — the plan shows what was paid,
// the months without a passage, and the coming passages; the « Suivi depuis » list covers the school year.
import {describe,expect,it} from 'vitest';
import {monthsSince,planHistory,rhythmSchedule} from '../src/payment_rhythm_panel';
const P=(date:string,amount:string,kind='REPRISE',currency='CDF')=>({date,amount,currency,kind});
const passages=[P('2026-08-31','55000'),P('2026-09-25','69000'),P('2026-10-26','69000'),P('2026-10-26','20','HORS_CAISSE','USD')];
const dec=new Date(2026,11,7);

describe('historique du plan d’une famille',()=>{
  it('montre les versements depuis le mois de départ, le mois sans versement, et commence l’avenir ce mois-ci',()=>{
    const h=planHistory(passages,'2026-09','CDF',dec);
    expect(h.paid.map(p=>p.date)).toEqual(['2026-09-25','2026-10-26']);          // août (avant le plan) et USD exclus
    expect(h.total).toBe(138000);expect(h.missed).toEqual(['2026-11']);expect(h.from).toBe('2026-12');
  });
  it('si la famille a déjà versé ce mois-ci, le prochain versement est le mois suivant',()=>{
    const h=planHistory([...passages,P('2026-12-07','69000','CAISSE')],'2026-09','CDF',dec);
    expect(h.paidThisMonth).toBe(true);expect(h.from).toBe('2027-01');
    expect(rhythmSchedule(150000,69000,null,dec,'CDF',h.from).lines.map(l=>l.ym)).toEqual(['2027-01','2027-02','2027-03']);
  });
  it('sans mois de départ : rien de passé, l’échéancier commence ce mois-ci comme avant',()=>{
    const h=planHistory(passages,null,'CDF',dec);
    expect(h.paid).toEqual([]);expect(h.missed).toEqual([]);expect(h.from).toBe('2026-12');
  });
  it('« Suivi depuis » propose les mois de l’année scolaire jusqu’à ce mois-ci',()=>{
    expect(monthsSince('2026-09-01',dec)).toEqual(['2026-09','2026-10','2026-11','2026-12']);
    expect(monthsSince(null,dec)).toEqual([]);
  });
});
