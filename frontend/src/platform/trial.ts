/* The free trial of a school: what is said of it, the same words everywhere. */
export type Trial = {starts_on: string; last_day: string; days_left: number; formula: string; monthly_price: string | null; currency: string};
export type SchoolTrial = Trial & {school_id: string; school_name: string; phone: string | null};

export const longDay = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('fr-FR', {day: 'numeric', month: 'long', year: 'numeric'});
export const left = (t: Pick<Trial, 'days_left'>) =>
  t.days_left > 1 ? `Encore ${t.days_left} jours gratuits` : t.days_left === 1 ? 'Dernier jour gratuit' : 'Essai gratuit terminé';
export const price = (t: Pick<Trial, 'monthly_price'>) => (t.monthly_price ? `${Number(t.monthly_price).toLocaleString('fr-FR')} $ par mois` : 'Prix à convenir');
/** Worth a call from us: the last week, or already over. */
export const toCall = (t: Pick<Trial, 'days_left'>) => t.days_left <= 7;
