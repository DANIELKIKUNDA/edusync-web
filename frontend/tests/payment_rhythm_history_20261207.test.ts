// Owner, 2026-12-07/08: a family already paying 69 000 FC since September (reprise). The plan has ONE SLOT PER MONTH from
// September — November, not paid, is late and stays to pay (never skipped); what was paid fills the slots in order.
import {describe,expect,it} from 'vitest';
import {monthsSince,planStatement} from '../src/payment_rhythm_panel';
const P=(date:string,amount:string,kind='REPRISE',currency='CDF')=>({date,amount,currency,kind});
const passages=[P('2026-08-31','55000'),P('2026-09-25','69000'),P('2026-10-26','69000'),P('2026-10-26','20','HORS_CAISSE','USD')];
const dec=new Date(2026,11,8);
const view=(s:ReturnType<typeof planStatement>)=>s.slots.map(x=>`${x.ym}:${x.status}:${x.status==='paid'?x.paid:x.due}`);

describe('échéancier du plan d’une famille',()=>{
  it('novembre non payé reste à payer (en retard) : aucun mois sauté',()=>{
    const s=planStatement(357000,69000,null,'2026-09',passages,'CDF',dec);
    expect(view(s)).toEqual(['2026-09:paid:69000','2026-10:paid:69000','2026-11:late:69000','2026-12:now:69000',
      '2027-01:future:69000','2027-02:future:69000','2027-03:future:69000','2027-04:future:12000']);
    expect(s.paidTotal).toBe(138000);expect(s.late).toBe(69000);expect(s.end).toBe('2027-04');
    expect(s.slots[0].dates).toEqual(['2026-09-25']);                                   // août (avant le plan) et USD exclus
  });
  it('chaque passage vaut toujours le montant du plan : un surplus est une avance qui réduit le DERNIER versement',()=>{
    const s=planStatement(264000,69000,null,'2026-09',[...passages,P('2026-12-07','93000','CAISSE')],'CDF',dec);
    expect(view(s)).toEqual(['2026-09:paid:69000','2026-10:paid:69000','2026-11:paid:69000','2026-12:now:69000',
      '2027-01:future:69000','2027-02:future:69000','2027-03:future:57000']);       // décembre jamais coupé en deux
    expect(s.advance).toBe(24000);expect(s.slots[2].dates).toEqual(['2026-12-07']);expect(s.late).toBe(0);
  });
  it('un passage plus petit que le plan ne compte pas comme un mois payé',()=>{
    const s=planStatement(300000,69000,null,'2026-10',[P('2026-10-05','40000')],'CDF',dec);
    expect(s.slots[0].status).toBe('late');expect(s.slots[0].due).toBe(69000);expect(s.advance).toBe(40000);
  });
  it('avec un mois de fin, ce mois prend tout le reste (alerte si trop lourd)',()=>{
    const s=planStatement(357000,69000,'2027-02','2026-09',passages,'CDF',dec);
    expect(s.end).toBe('2027-02');expect(s.balloon).toBe(150000);expect(s.fits).toBe(false);expect(s.evenAmount).toBe(89300);
  });
  it('sans mois de départ : les cases commencent ce mois-ci',()=>{
    const s=planStatement(120000,69000,null,null,passages,'CDF',dec);
    expect(view(s)).toEqual(['2026-12:now:69000','2027-01:future:51000']);expect(s.paidTotal).toBe(0);
  });
  it('« Suivi depuis » propose les mois de l’année scolaire jusqu’à ce mois-ci',()=>{
    expect(monthsSince('2026-09-01',dec)).toEqual(['2026-09','2026-10','2026-11','2026-12']);
  });
});
