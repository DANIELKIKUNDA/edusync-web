/* Changement de classe et frais (propriétaire, 24 et 25/12/2026) : ce que l'écran dit, avant et après. Le calcul est fait par le serveur. */
export type ChangeFees = {since: string; new_price: number; stopped: number; kept: number; advance: boolean};
const MONTHS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const from = (month: string) => `${/^[ao]/.test(month) ? 'd’' : 'de '}${month}`;
const monthOf = (iso: string) => MONTHS[Number(iso.slice(5, 7)) - 1];

export function feesOfChange(iso: string): string {
  const month = monthOf(iso);
  return month ? `Frais : à partir ${from(month)}, l’élève paie le prix de la nouvelle classe. Les mois d’avant gardent l’ancien prix ; rien n’est recalculé.` : '';
}

export function feesDone(fees?: ChangeFees | null): string {
  if (!fees) return '';
  const said = [];
  if (fees.new_price) said.push(`Nouveau prix à partir ${from(monthOf(fees.since))}.`);
  if (fees.advance) said.push('Le trop-payé est gardé comme avance de la famille.');
  if (fees.kept) said.push('Un frais déjà payé garde son ancien prix : voyez la fiche de l’élève.');
  return said.join(' ');
}
