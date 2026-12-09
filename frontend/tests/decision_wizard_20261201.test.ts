// Owner, 2026-12-01: « quand je choisis minerval je ne vois pas où sont les mois ». The guided decision turns what the
// user touches (months, « toute l'année », « tous les frais ») into server decisions, and shows what the family saves.
import {describe, expect, it} from 'vitest';
import type {OperatorCharge} from '../src/api';
import {alreadyPaid, groupCharges, relief, selectable, targets, touched, valueError} from '../src/decision_wizard_logic';

const ch = (id: string, fee: string, month: string, net: number, status: OperatorCharge['status'] = 'A_REGLER', settled = 0): OperatorCharge =>
  ({id, label: month, fee_code: fee === 'Minerval' ? 'MINERVAL' : 'FORMATION', fee_label: fee, period_label: month, currency: 'CDF',
    gross: String(net), net: String(net), settled: String(settled), remaining: String(net - settled), status, decisions: []});
const charges = [ch('f', 'Frais de formation', '', 6000), ch('s', 'Minerval', 'Septembre', 75000), ch('o', 'Minerval', 'Octobre', 75000, 'SOLDEE', 75000),
  ch('j', 'Minerval', 'Juin', 80000, 'EXONEREE')];
const groups = groupCharges(charges);

describe('chaque frais avec ses mois', () => {
  it('les mois du minerval sont sous le minerval, dans l’ordre', () => {
    expect(groups.map(g => g.label)).toEqual(['Frais de formation', 'Minerval']);
    expect(groups[1].months.map(m => m.period_label)).toEqual(['Septembre', 'Octobre', 'Juin']);
  });
  it('un mois déjà gratuit ne se choisit pas une 2e fois', () => {
    expect(selectable(charges[3])).toBe(false);
    expect(selectable(charges[1])).toBe(true);
  });
});

describe('le choix de l’écran devient des décisions', () => {
  it('septembre seul : une décision sur cette échéance', () => {
    expect(targets({all: false, wholeFees: [], months: ['s']}, groups)).toEqual([{scope_type: 'CHARGE', scope_ref: 's', label: 'Minerval — Septembre'}]);
  });
  it('« toute l’année » : une décision sur le frais (mois futurs compris)', () => {
    expect(targets({all: false, wholeFees: ['MINERVAL'], months: []}, groups)).toEqual([{scope_type: 'FEE_CODE', scope_ref: 'MINERVAL', label: 'Minerval — toute l’année'}]);
  });
  it('« tous les frais » : une seule décision', () => {
    expect(targets({all: true, wholeFees: [], months: ['s']}, groups)).toEqual([{scope_type: 'ALL_FEES', scope_ref: null, label: 'Tous les frais'}]);
  });
  it('rien de touché : rien à enregistrer', () => {
    expect(targets({all: false, wholeFees: [], months: []}, groups)).toEqual([]);
  });
});

describe('ce que la famille paiera en moins', () => {
  it('exonération de septembre : 75 000 FC', () => {
    expect(relief(touched({all: false, wholeFees: [], months: ['s']}, groups), true, 'PERCENT', '')).toBe(75000);
  });
  it('réduction de 50 % sur l’année (le mois déjà gratuit ne compte pas)', () => {
    expect(relief(touched({all: false, wholeFees: ['MINERVAL'], months: []}, groups), false, 'PERCENT', '50')).toBe(75000);
  });
  it('montant fixe : jamais plus que le mois', () => {
    expect(relief([charges[0]], false, 'FIXED', '10000')).toBe(6000);
  });
  it('un mois déjà payé est signalé (avoir)', () => {
    expect(alreadyPaid(touched({all: false, wholeFees: ['MINERVAL'], months: []}, groups)).map(c => c.period_label)).toEqual(['Octobre']);
  });
});

describe('valeur saisie', () => {
  it('messages simples', () => {
    expect(valueError(true, 'PERCENT', '')).toBeNull();
    expect(valueError(false, 'PERCENT', '150')).toBe('Un pourcentage ne dépasse pas 100.');
    expect(valueError(false, 'FIXED', 'abc')).toContain('montant en chiffres');
    expect(valueError(false, 'PERCENT', '0')).toBe('La valeur doit être plus grande que zéro.');
    expect(valueError(false, 'PERCENT', '50')).toBeNull();
  });
});
