// « Suivi des frais » : une recherche sans réseau (robot hors connexion, 01/01/2027: a name typed offline said « pas
// disponible »). The device searches the list it keeps for the same filters — only when that copy holds every row — the way
// the server does (matricule or name contains the words, case ignored). The totals of a search are the server's to compute:
// none is shown for a search made on the device, the rows keep the amounts the server wrote.
export type SearchableRow = {matricule: string; student_name: string};
export type KeptList<T> = {items: T[]; total: number; totals?: unknown};

export function searchOnDevice<T extends SearchableRow>(kept: KeptList<T>, q: string): {items: T[]; total: number} | null {
  if (kept.total > kept.items.length) return null;                 // the copy is not the whole list: never a false answer
  const term = q.trim().toLocaleLowerCase('fr');
  const items = kept.items.filter(r => r.matricule.toLocaleLowerCase('fr').includes(term) || r.student_name.toLocaleLowerCase('fr').includes(term));
  return {items, total: items.length};
}
