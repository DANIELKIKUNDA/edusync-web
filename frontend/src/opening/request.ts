/* « Créer mon école »: what the person writes, checked before it leaves, and the sending. */
export const PROVINCES = ['Bas-Uele', 'Équateur', 'Haut-Katanga', 'Haut-Lomami', 'Haut-Uele', 'Ituri', 'Kasaï', 'Kasaï-Central', 'Kasaï-Oriental',
  'Kinshasa', 'Kongo-Central', 'Kwango', 'Kwilu', 'Lomami', 'Lualaba', 'Mai-Ndombe', 'Maniema', 'Mongala', 'Nord-Kivu', 'Nord-Ubangi', 'Sankuru',
  'Sud-Kivu', 'Sud-Ubangi', 'Tanganyika', 'Tshopo', 'Tshuapa'];
export type Wish = {school_name: string; province: string; city: string; person_name: string; person_function: string; phone: string; email: string;
  finance: boolean; pedagogy: boolean; parents: boolean; website: string};
export type Field = keyof Wish;
export const EMPTY: Wish = {school_name: '', province: '', city: '', person_name: '', person_function: '', phone: '', email: '', finance: true, pedagogy: false, parents: false, website: ''};
/** The formula touched on the public site: ?formule=FPR (Finance, Pédagogie, Portail parents). Anything else: the usual start. */
export function firstWish(search: string): Wish {
  const code = new URLSearchParams(search).get('formule') ?? '';
  if (!/^(F|P|FP|FR|PR|FPR)$/.test(code)) return EMPTY;
  return {...EMPTY, finance: code.includes('F'), pedagogy: code.includes('P'), parents: code.includes('R')};
}
export const STEPS = ['Votre école', 'Vous', 'Votre formule'] as const;

const phoneOk = (v: string) => {
  const digits = v.replace(/\D/g, '');
  if (/^(\+|00)/.test(v.trim()) && !/^(00)?243/.test(digits)) return digits.length >= 8 && digits.length <= 15;
  return /^[89]\d{8}$/.test(digits.replace(/^00243|^243|^0/, ''));
};

/** What is missing on this step: field → sentence. */
export function missing(step: number, w: Wish): Partial<Record<Field, string>> {
  const e: Partial<Record<Field, string>> = {};
  if (step === 0) {
    if (w.school_name.trim().length < 2) e.school_name = 'Écrivez le nom de l’école.';
    if (!w.province) e.province = 'Choisissez la province.';
    if (w.city.trim().length < 2) e.city = 'Écrivez la ville.';
  } else if (step === 1) {
    if (w.person_name.trim().length < 2) e.person_name = 'Écrivez votre nom.';
    if (!phoneOk(w.phone)) e.phone = 'Écrivez un numéro correct, par exemple 081 234 56 78.';
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(w.email.trim())) e.email = 'Écrivez une adresse e-mail correcte.';
  } else if (!w.finance && !w.pedagogy) e.finance = 'Choisissez au moins Finance ou Pédagogie.';
  return e;
}

/** The formula and its price for one month, as on the public page (owner, 2026-12-28). */
export function formula(w: Pick<Wish, 'finance' | 'pedagogy' | 'parents'>): {name: string; price: number} | null {
  if (!w.finance && !w.pedagogy) return null;
  if (w.finance && w.pedagogy) return w.parents ? {name: 'Système complet', price: 75} : {name: 'Finance + Pédagogie', price: 50};
  return {name: (w.finance ? 'Finance' : 'Pédagogie') + (w.parents ? ' + Portail parents' : ''), price: w.parents ? 45 : 30};
}

export class Refused extends Error {}

export async function send(w: Wish): Promise<string> {
  let r: Response;
  try {
    r = await fetch(`${import.meta.env.VITE_API_BASE_URL ?? '/api/v1'}/school-openings`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(w)});
  } catch { throw new Refused('Pas de connexion Internet. Vos réponses restent ici : réessayez dans un instant.'); }
  const body = await r.json().catch(() => null);
  if (r.ok && body?.reference) return body.reference;
  if (r.status === 429 && !/WhatsApp/.test(body?.detail ?? '')) throw new Refused('Trop de demandes depuis cette connexion. Réessayez dans une heure.');
  throw new Refused(r.status < 500 && typeof body?.detail === 'string' ? body.detail : 'La demande n’est pas partie. Vos réponses restent ici : réessayez dans un instant.');
}
