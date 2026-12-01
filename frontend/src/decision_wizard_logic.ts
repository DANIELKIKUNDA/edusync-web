// Règles pures du parcours « Nouvelle décision » (propriétaire, 01/12/2026 : « je ne vois pas où sont les mois »).
// L'écran ne parle jamais de « portée » : on coche des mois, ou « toute l'année » pour un frais, ou « tous les frais » ;
// ces règles traduisent ce choix en décisions du serveur (ALL_FEES, FEE_CODE ou CHARGE), une par cible.
import type {OperatorCharge} from './api';

export type Nature = {kind: string; title: string; hint: string; full: boolean; icon: string};
/** Les trois choix courants, dans les mots de l'école ; les autres restent sous « Autres décisions ». */
export const NATURES: Nature[] = [
  {kind: 'EXEMPTION', title: 'Ne pas faire payer', hint: 'Le mois ou le frais devient gratuit pour cet élève.', full: true, icon: 'gift'},
  {kind: 'DISCOUNT', title: 'Faire payer moins', hint: 'Une réduction, en pourcentage ou en francs.', full: false, icon: 'tag'},
  {kind: 'THIRD_PARTY_COVERAGE', title: 'Quelqu’un d’autre paie', hint: 'Une bourse, un organisme ou un parrain prend une part en charge.', full: false, icon: 'users'},
];
export const OTHER_NATURES: Nature[] = [
  {kind: 'INDIVIDUAL_FREE', title: 'Gratuité individuelle', hint: 'Gratuit, décidé pour cet élève seul.', full: true, icon: 'check'},
  {kind: 'COLLECTIVE_EXEMPTION', title: 'Exonération collective', hint: 'Gratuit, dans le cadre d’une mesure pour un groupe.', full: true, icon: 'students'},
  {kind: 'DIRECTION_EXCEPTION', title: 'Exception de la direction', hint: 'Un cas particulier décidé par la direction.', full: false, icon: 'shield'},
];
export const natureOf = (kind: string) => [...NATURES, ...OTHER_NATURES].find(n => n.kind === kind) ?? NATURES[0];

/** Motifs proposés d'un toucher (on peut toujours écrire le sien). */
export const REASONS: Record<string, string[]> = {
  EXEMPTION: ['Inscrit tard : ce mois n’est pas dû', 'Enfant d’un agent de l’école', 'Prise en charge : famille nombreuse', 'Décision de la direction', 'Erreur de facturation'],
  DISCOUNT: ['Réduction accordée par la direction', 'Famille en difficulté', 'Plusieurs enfants dans l’école', 'Arrangement avec la famille'],
  THIRD_PARTY_COVERAGE: ['Bourse d’études', 'Pris en charge par un organisme', 'Pris en charge par un parrain'],
};

export type FeeGroup = {key: string; code: string | null; label: string; months: OperatorCharge[]};
/** Les frais de l'élève, chacun avec ses mois dans l'ordre de l'année. */
export function groupCharges(charges: OperatorCharge[]): FeeGroup[] {
  const out = new Map<string, FeeGroup>();
  for (const c of charges) {
    const key = c.fee_code || c.fee_label || c.label;
    const g = out.get(key) ?? {key, code: c.fee_code ?? null, label: c.fee_label || c.label, months: []};
    g.months.push(c); out.set(key, g);
  }
  return [...out.values()];
}
/** Un mois déjà gratuit ne peut pas être choisi de nouveau. */
export const selectable = (c: OperatorCharge) => c.status !== 'EXONEREE' && c.status !== 'NEUTRALISEE';

export type Choice = {all: boolean; wholeFees: string[]; months: string[]};
export type Target = {scope_type: 'ALL_FEES' | 'FEE_CODE' | 'CHARGE'; scope_ref: string | null; label: string};
/** Le choix de l'écran → les décisions à créer (une par cible). Un frais « toute l'année » couvre aussi ses mois futurs. */
export function targets(choice: Choice, groups: FeeGroup[]): Target[] {
  if (choice.all) return [{scope_type: 'ALL_FEES', scope_ref: null, label: 'Tous les frais'}];
  const out: Target[] = [];
  for (const g of groups) {
    if (g.code && choice.wholeFees.includes(g.key)) { out.push({scope_type: 'FEE_CODE', scope_ref: g.code, label: `${g.label} — toute l’année`}); continue; }
    for (const m of g.months) if (choice.months.includes(m.id)) out.push({scope_type: 'CHARGE', scope_ref: m.id, label: `${g.label} — ${m.period_label || m.label}`});
  }
  return out;
}

/** Les échéances touchées par le choix (pour le récapitulatif). */
export function touched(choice: Choice, groups: FeeGroup[]): OperatorCharge[] {
  return groups.flatMap(g => g.months.filter(m => selectable(m) && (choice.all || (g.code && choice.wholeFees.includes(g.key)) || choice.months.includes(m.id))));
}

const n = (s: string | number) => Number(String(s).replace(/\s/g, '').replace(',', '.')) || 0;
/** Ce que la famille ne paiera plus, d'après le net actuel de chaque échéance (estimation affichée avant d'enregistrer). */
export function relief(charges: OperatorCharge[], full: boolean, valueType: 'PERCENT' | 'FIXED', value: string): number {
  return charges.reduce((s, c) => {
    const net = n(c.net);
    const cut = full ? net : valueType === 'PERCENT' ? net * Math.min(100, n(value)) / 100 : Math.min(net, n(value));
    return s + Math.max(0, Math.round(cut * 100) / 100);
  }, 0);
}
/** Une échéance déjà payée et rendue gratuite laisse un avoir : on le dit avant d'enregistrer. */
export const alreadyPaid = (charges: OperatorCharge[]) => charges.filter(c => n(c.settled) > 0);

/** La valeur saisie est-elle acceptable ? (message simple, sinon null) */
export function valueError(full: boolean, valueType: 'PERCENT' | 'FIXED', value: string): string | null {
  if (full) return null;
  if (!/^\d+([.,]\d{1,2})?$/.test(value.trim())) return valueType === 'PERCENT' ? 'Tapez un pourcentage, par exemple 50.' : 'Tapez un montant en chiffres, par exemple 20000.';
  const v = n(value);
  if (v <= 0) return 'La valeur doit être plus grande que zéro.';
  if (valueType === 'PERCENT' && v > 100) return 'Un pourcentage ne dépasse pas 100.';
  return null;
}
