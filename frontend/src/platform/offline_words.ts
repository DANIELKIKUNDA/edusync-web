/* What the person reads without network (owner, 2026-12-28: « le système doit afficher un message qui correspond à chaque
   utilisateur… le bloc est très grand sur téléphone »): one short line, made from what THIS person really does. */
export type Space = 'PLATFORM' | 'SCHOOL' | 'ORGANISATION';

/* The work kept on the device, the most daily first; the words follow the rights, never the name of a role. */
const WORK: [word: string, feminine: boolean, rights: string[]][] = [
  ['paiements', false, ['finance.checkout.collect']],
  ['cotes', true, ['pedagogy.grades.enter']],
  ['appels', false, ['pedagogy.attendance.take']],
  ['inscriptions', true, ['enrollments.create', 'enrollments.reenroll']],
  ['faits de conduite', false, ['pedagogy.conduct.report']],
  ['dépenses', true, ['finance.cash.expense.create']],
  ['fiches du personnel', true, ['personnel.create', 'personnel.update']],
  ['mouvements de stock', false, ['stewardship.manage']],
  ['réglages', false, ['settings.school_identity.update', 'settings.structure.manage']],
];
const NAMED = 2;

export function offlineWords(space: Space, permissions: readonly string[] = []): string {
  if (space === 'PLATFORM') return 'Vous pouvez consulter ; agir demande Internet.';
  if (space === 'ORGANISATION') return 'Vos tableaux restent ouverts.';
  const held = new Set(permissions);
  const work = WORK.filter(([, , rights]) => rights.some(r => held.has(r))).slice(0, NAMED);
  if (!work.length) return 'Vos écrans restent ouverts.';
  return `Vos ${work.map(([word]) => word).join(' et ')} sont ${work.every(([, feminine]) => feminine) ? 'gardées' : 'gardés'} et partiront seul${work.every(([, feminine]) => feminine) ? 'es' : 's'}.`;
}

/** « 06:56 » today, « hier à 06:56 », then the date: how old the data on the screen is. */
export function dataAge(at: number, now = Date.now()): string {
  const d = new Date(at), today = new Date(now), yesterday = new Date(now); yesterday.setDate(today.getDate() - 1);
  const hour = d.toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'});
  if (d.toDateString() === today.toDateString()) return `Données de ${hour}`;
  if (d.toDateString() === yesterday.toDateString()) return `Données d’hier à ${hour}`;
  return `Données du ${d.toLocaleDateString('fr-FR', {day: 'numeric', month: 'long', ...(d.getFullYear() === today.getFullYear() ? {} : {year: 'numeric'})})}`;
}
