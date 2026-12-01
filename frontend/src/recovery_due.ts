// Règle métier RDC : les frais scolaires mensuels sont payés après le mois
// consommé. Le mois courant reste payable en avance, mais ne devient échu
// qu'au premier jour du mois suivant.
export const SCHOOL_MONTH_LABELS = [
  'septembre', 'octobre', 'novembre', 'décembre',
  'janvier', 'février', 'mars', 'avril', 'mai', 'juin',
  'juillet', 'août',
] as const;

export function completedSchoolMonthIndex(asOf: Date): number {
  // September = 0. Returning -1 in September intentionally means that no
  // school month is overdue yet; in January, December (index 3) is overdue.
  return ((asOf.getMonth() + 4) % 12) - 1;
}

export function isCompletedSchoolMonth(label: unknown, asOf: Date): boolean {
  const index = SCHOOL_MONTH_LABELS.indexOf(
    String(label ?? '').trim().toLowerCase() as (typeof SCHOOL_MONTH_LABELS)[number],
  );
  return index >= 0 && index <= completedSchoolMonthIndex(asOf);
}
