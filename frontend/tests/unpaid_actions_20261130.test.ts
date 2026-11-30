// Owner, 2026-11-30 (mobile pass): from « Qui n'a pas payé ? » the school calls or writes to the parent in one tap, with
// the reminder already written; the list is sorted by what is owed first.
import {describe, expect, it} from 'vitest';
import {internationalDigits, relanceLinks, reminderText, sortPupils} from '../src/unpaid_actions';

describe('numéros de téléphone congolais pour WhatsApp et l’appel', () => {
  it('le numéro écrit à la locale devient international', () => {
    expect(internationalDigits('0812 345 678')).toBe('243812345678');
    expect(internationalDigits('+243 81 234 5678')).toBe('243812345678');
    expect(internationalDigits('00243812345678')).toBe('243812345678');
  });
  it('un numéro vide ou trop court ne donne aucun lien', () => {
    expect(internationalDigits('')).toBeNull();
    expect(internationalDigits('12345')).toBeNull();
    expect(relanceLinks({contact_phone: null}, '60 000 FC')).toBeNull();
  });
});

describe('rappel déjà rédigé', () => {
  const pupil = {student_name: 'KASONGO Jean', class_label: '1re année A', contact_name: 'Mme Kasongo', contact_phone: '0812345678', missing: ['Septembre', 'Octobre'], remaining: 120000};
  it('le message nomme le parent, l’élève, la classe, le montant et les mois', () => {
    const t = reminderText(pupil, '120 000 FC');
    expect(t).toContain('Mme Kasongo');
    expect(t).toContain('KASONGO Jean (1re année A)');
    expect(t).toContain('120 000 FC restent dus (Septembre, Octobre)');
  });
  it('appel, WhatsApp et SMS sont prêts', () => {
    const l = relanceLinks(pupil, '120 000 FC')!;
    expect(l.tel).toBe('tel:+243812345678');
    expect(l.whatsapp.startsWith('https://wa.me/243812345678?text=Bonjour%20Mme%20Kasongo')).toBe(true);
    expect(l.sms.startsWith('sms:+243812345678?body=')).toBe(true);
  });
});

describe('tri de la liste', () => {
  const rows = [{student_name: 'B', class_label: '2e', remaining: 10}, {student_name: 'A', class_label: '10e', remaining: 50}, {student_name: 'C', class_label: '1re', remaining: 50}];
  it('le reste dû le plus élevé d’abord, puis le nom', () => {
    expect(sortPupils(rows, 'due').map(r => r.student_name)).toEqual(['A', 'C', 'B']);
  });
  it('par nom, par classe (2e avant 10e)', () => {
    expect(sortPupils(rows, 'name').map(r => r.student_name)).toEqual(['A', 'B', 'C']);
    expect(sortPupils(rows, 'class').map(r => r.class_label)).toEqual(['1re', '2e', '10e']);
  });
});
