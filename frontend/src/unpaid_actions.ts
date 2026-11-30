// « Qui n'a pas payé ? » — agir depuis la liste (propriétaire, 30/11/2026) : appeler, écrire sur WhatsApp ou par SMS avec
// le rappel déjà rédigé, partager la liste en PDF (feuille de partage du téléphone), trier par ce qui est dû.
import {previewPdf} from './document_io';

export type PupilSort = 'due' | 'name' | 'class';
type Pupil = {student_name?: string; class_label?: string; contact_name?: string | null; contact_phone?: string | null; missing?: string[]; remaining?: string | number};

/** Numéro international sans « + » (WhatsApp) : 0812345678 → 243812345678 ; +243 81… → 24381… ; sinon null. */
export function internationalDigits(phone?: string | null): string | null {
  let d = String(phone ?? '').replace(/[^0-9+]/g, '');
  if (!d) return null;
  if (d.startsWith('+')) d = d.slice(1);
  else if (d.startsWith('00')) d = d.slice(2);
  else if (d.startsWith('0') && d.length === 10) d = '243' + d.slice(1);   // numéro congolais écrit à la locale
  d = d.replace(/\D/g, '');
  return d.length >= 9 ? d : null;
}

export function reminderText(p: Pupil, amount: string, school?: string): string {
  const who = (p.contact_name || '').trim();
  const periods = (p.missing ?? []).filter(Boolean).join(', ');
  return `Bonjour${who ? ' ' + who : ''}, ${p.student_name ?? 'votre enfant'}${p.class_label ? ` (${p.class_label})` : ''} n’est pas en ordre : `
    + `${amount} restent dus${periods ? ` (${periods})` : ''}. Merci de passer régulariser à la caisse de l’école. — ${school?.trim() ? `La direction, ${school.trim()}` : 'La direction'}`;
}

/** Liens prêts à toucher, ou null quand l'élève n'a aucun numéro enregistré. */
export function relanceLinks(p: Pupil, amount: string, school?: string): {tel: string; whatsapp: string; sms: string} | null {
  const intl = internationalDigits(p.contact_phone);
  if (!intl) return null;
  const text = encodeURIComponent(reminderText(p, amount, school));
  return {tel: `tel:+${intl}`, whatsapp: `https://wa.me/${intl}?text=${text}`, sms: `sms:+${intl}?body=${text}`};
}

export function sortPupils<T extends Pupil>(rows: T[], sort: PupilSort): T[] {
  const name = (x: Pupil) => (x.student_name ?? '').toLocaleLowerCase('fr');
  const cls = (x: Pupil) => (x.class_label ?? '').toLocaleLowerCase('fr');
  const copy = [...rows];
  if (sort === 'due') copy.sort((a, b) => Number(b.remaining || 0) - Number(a.remaining || 0) || name(a).localeCompare(name(b), 'fr'));
  else if (sort === 'name') copy.sort((a, b) => name(a).localeCompare(name(b), 'fr'));
  else copy.sort((a, b) => cls(a).localeCompare(cls(b), 'fr', {numeric: true}) || name(a).localeCompare(name(b), 'fr'));
  return copy;
}

/** Feuille de partage du téléphone (WhatsApp, e-mail…) quand elle accepte un fichier ; sinon l'aperçu PDF habituel. */
export async function shareOrPreviewPdf(blob: Blob, filename: string, title: string): Promise<'shared' | 'preview'> {
  const file = typeof File !== 'undefined' ? new File([blob], filename, {type: 'application/pdf'}) : null;
  const nav = typeof navigator !== 'undefined' ? navigator as Navigator & {canShare?: (d: unknown) => boolean} : null;
  if (file && nav?.share && nav.canShare?.({files: [file]})) {
    try { await nav.share({files: [file], title}); return 'shared'; }
    catch (e) { if ((e as {name?: string})?.name === 'AbortError') return 'shared'; }
  }
  previewPdf(blob, title);
  return 'preview';
}
