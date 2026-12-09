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

// Match the year of each named month to the selected school year before comparing it.
const MONTHS = ['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre'];
export function isClosedSchoolMonth(label:string, startDate:string, today=new Date()) {
  const month = MONTHS.indexOf(label.trim().toLowerCase()) + 1;
  if (!month || !/^\d{4}-\d{2}-\d{2}$/.test(startDate)) return false;
  const startMonth = Number(startDate.slice(5,7));
  const year = Number(startDate.slice(0,4)) + Number(month < startMonth);
  const now = new Intl.DateTimeFormat('fr-CD',{year:'numeric',month:'2-digit',timeZone:'Africa/Lubumbashi'}).formatToParts(today);
  return year * 12 + month < Number(now.find(p=>p.type==='year')?.value)*12 + Number(now.find(p=>p.type==='month')?.value);
}
