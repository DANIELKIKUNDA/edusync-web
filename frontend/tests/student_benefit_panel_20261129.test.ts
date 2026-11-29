import {describe,expect,it} from 'vitest';
import {benefitOutcome} from '../src/student_benefit_panel';

describe('avantage après inscription — message en mots simples',()=>{
  it('dit combien de mois changent et que les mois payés restent',()=>{
    expect(benefitOutcome({label:'Famille nombreuse',updated:8,paid_kept:2},true)).toBe('Famille nombreuse accordé : 8 échéances pas encore payées recalculées. 2 échéances déjà payées restent inchangées.');
    expect(benefitOutcome({label:'Enfant d’agent',updated:1,paid_kept:0},false)).toBe('Enfant d’agent retiré : 1 échéance pas encore payée revenue au plein tarif.');
  });
});
