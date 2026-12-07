// Owner, 2026-12-07: a family plan (« 69 000 FC à chaque passage, tout soldé en avril ») is proposed at the cash desk.
import {describe,expect,it} from 'vitest';
import {rhythmAmount} from '../src/checkout_spread';
import {monthsUntil} from '../src/payment_rhythm_panel';
import type {CheckoutCharge} from '../src/api';
const ch=(id:string,label:string,remaining:number,requires:string[]=[],extra:Partial<CheckoutCharge>={}):CheckoutCharge=>({id,label:'Minerval',period_label:label,currency:'CDF',net_amount:'55000',paid_amount:String(55000-remaining),remaining:String(remaining),periodicity:'MONTHLY',eligible:requires.length===0,requires,...extra});
const months=[ch('dec','Décembre',13000),ch('jan','Janvier',55000,['dec']),ch('feb','Février',55000,['dec','jan']),
  ch('uni','Uniformes',30000,[],{periodicity:'ONE_OFF',period_label:null,label:'Uniformes'})];
const plan={amount:'69000',currency:'CDF',until_month:'2027-04'};
const dec=new Date(2026,11,7),apr=new Date(2027,3,3);

describe('plan de paiement d’un élève à la caisse',()=>{
  it('propose le montant du plan (la répartition fait le reste)',()=>{
    expect(rhythmAmount(months,['dec'],plan,dec)).toEqual({amount:69000,reachable:123000,last:false});
  });
  it('au mois de fin, propose tout le reste de la suite (jamais les uniformes)',()=>{
    expect(rhythmAmount(months,['dec'],plan,apr)).toEqual({amount:123000,reachable:123000,last:true});
  });
  it('le dernier versement complète : jamais plus que ce qui reste',()=>{
    expect(rhythmAmount([ch('feb','Février',40000)],['feb'],plan,dec)).toEqual({amount:40000,reachable:40000,last:true});
  });
  it('sans plan, ou dans une autre devise : rien',()=>{
    expect(rhythmAmount(months,['dec'],null,dec)).toBeNull();
    expect(rhythmAmount(months,['dec'],{...plan,currency:'USD'},dec)).toBeNull();
  });
  it('mois proposés pour la fin : du mois courant à la fin de l’année',()=>{
    expect(monthsUntil('2027-07-02',new Date(2026,11,7))).toEqual(['2026-12','2027-01','2027-02','2027-03','2027-04','2027-05','2027-06','2027-07']);
    expect(monthsUntil(null)).toEqual([]);
  });
});
