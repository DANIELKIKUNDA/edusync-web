// Owner, 2026-12-07: 69 000 given on a month showing 27 000 → November settled, December 42 000 (13 000 left).
import {describe,expect,it} from 'vitest';
import {nextUnlocked,spreadAmount} from '../src/checkout_spread';
import type {CheckoutCharge} from '../src/api';
const ch=(id:string,label:string,remaining:number,requires:string[]=[],extra:Partial<CheckoutCharge>={}):CheckoutCharge=>({id,label:'Minerval',period_label:label,currency:'CDF',net_amount:'55000',paid_amount:String(55000-remaining),remaining:String(remaining),periodicity:'MONTHLY',eligible:requires.length===0,requires,...extra});
const months=[ch('nov','Novembre',27000),ch('dec','Décembre',55000,['nov']),ch('jan','Janvier',55000,['nov','dec']),
  ch('uni','Uniformes',30000,[],{periodicity:'ONE_OFF',period_label:null,label:'Uniformes'})];

describe('répartition automatique à la caisse',()=>{
  it('69 000 sur novembre (27 000) : novembre soldé, décembre 42 000, reste 13 000',()=>{
    const s=spreadAmount(months,['nov'],69000);
    expect(s.ids).toEqual(['nov','dec']);
    expect(s.added).toEqual([{id:'dec',ids:['dec'],label:'Décembre',applied:42000,due:55000,partial:true}]);
    expect(s.excess).toBe(0);
  });
  it('montant exact : rien ne change',()=>{
    expect(spreadAmount(months,['nov'],27000)).toEqual({ids:['nov'],added:[],excess:0});
  });
  it('plusieurs mois entiers, jamais les uniformes, et le surplus final est signalé',()=>{
    const s=spreadAmount(months,['nov'],150000);
    expect(s.ids).toEqual(['nov','dec','jan']);
    expect(s.added.map(a=>[a.label,a.applied,a.partial])).toEqual([['Décembre',55000,false],['Janvier',55000,false]]);
    expect(s.excess).toBe(13000);
  });
  it('frais liés du même mois (minerval + pratique) : remplis ensemble',()=>{
    const linked=[ch('n1','Novembre',63000),ch('n2','Novembre',20000,[],{label:'Frais de pratique',together:['n1']}),
      ch('d1','Décembre',63000,['n1','n2'],{together:['d2']}),ch('d2','Décembre',20000,['n1','n2'],{label:'Frais de pratique',together:['d1']})];
    linked[0].together=['n2'];
    const s=spreadAmount(linked,['n1','n2'],100000);
    expect(s.ids).toEqual(['n1','n2','d1','d2']);
    expect(s.added[0]).toMatchObject({label:'Décembre',applied:17000,due:83000,partial:true});
  });
  it('le mois suivant débloqué par la sélection est proposé',()=>{
    expect(nextUnlocked(months,['nov'])?.id).toBe('dec');
    expect(nextUnlocked(months,['nov','dec'])?.id).toBe('jan');
    expect(nextUnlocked(months,[])).toBeUndefined();
  });
});

describe('bloc « À venir » intelligent',()=>{
  it('1re tranche cochée : la 2e tranche est proposée directement',()=>{
    const tr=(id:string,label:string,requires:string[]=[])=>ch(id,label,100000,requires,{periodicity:'TRANCHE',label:'Frais scolaires'});
    const tranches=[tr('t1','1re tranche'),tr('t2','2e tranche',['t1']),tr('t3','3e tranche',['t1','t2'])];
    expect(nextUnlocked(tranches,['t1'])?.id).toBe('t2');
    expect(nextUnlocked(tranches,['t1','t2'])?.id).toBe('t3');
  });
});
