// @vitest-environment jsdom
// Owner, 2026-11-30: « fais-le de manière très professionnelle » — nothing is recorded before « Confirmer »; in cash the
// screen says how much to give back; Mobile Money needs its reference; quick notes match what parents hand over.
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,render,screen} from '@testing-library/react';
afterEach(cleanup);
import userEvent from '@testing-library/user-event';
import {PaymentConfirmSheet,quickNotes,tenderState} from '../src/checkout_confirm';

describe('règle de la monnaie à rendre',()=>{
  it('espèces : montant exact, monnaie, montant insuffisant',()=>{
    expect(tenderState(20000,'CASH','','')).toMatchObject({change:0,short:false,ok:true});
    expect(tenderState(20000,'CASH','50 000','')).toMatchObject({change:30000,ok:true});
    expect(tenderState(20000,'CASH','10000','')).toMatchObject({short:true,ok:false});
  });
  it('Mobile Money : la référence est obligatoire',()=>{
    expect(tenderState(20000,'MOBILE_MONEY','','').ok).toBe(false);
    expect(tenderState(20000,'MOBILE_MONEY','','MP123').ok).toBe(true);
  });
  it('billets rapides au-dessus du montant',()=>{
    expect(quickNotes(20000,'CDF')).toEqual([20000,50000,100000]);
    expect(quickNotes(63000,'CDF')).toEqual([63000,65000,70000,80000]);
  });
});

describe('feuille de confirmation',()=>{
  const req={who:'KASONGO Jean',lines:[{label:'Septembre',amount:20000}],amount:20000,currency:'CDF',modes:['CASH','MOBILE_MONEY'],mode:'CASH',reference:''};
  it('rien n’est confirmé tant qu’il manque de l’argent ; Confirmer transmet le mode',async()=>{
    const onConfirm=vi.fn(),onCancel=vi.fn();
    render(<PaymentConfirmSheet req={req} onConfirm={onConfirm} onCancel={onCancel}/>);
    const given=screen.getByLabelText('Montant reçu du parent');
    await userEvent.type(given,'10000');
    expect((screen.getByRole('button',{name:/^Confirmer/}) as HTMLButtonElement).disabled).toBe(true);
    await userEvent.clear(given);await userEvent.type(given,'50000');
    expect(screen.getByText(/Rendre/).textContent).toContain('30');
    await userEvent.click(screen.getByRole('button',{name:/^Confirmer/}));
    expect(onConfirm).toHaveBeenCalledWith('CASH','');
  });
  it('Annuler ne confirme rien',async()=>{
    const onConfirm=vi.fn(),onCancel=vi.fn();
    render(<PaymentConfirmSheet req={req} onConfirm={onConfirm} onCancel={onCancel}/>);
    await userEvent.click(screen.getByRole('button',{name:'Annuler'}));
    expect(onCancel).toHaveBeenCalled();expect(onConfirm).not.toHaveBeenCalled();
  });
});
