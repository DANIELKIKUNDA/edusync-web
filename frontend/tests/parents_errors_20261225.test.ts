import {expect, test} from 'vitest';
import {NoNetwork, Refused, said} from '../src/parents/api';

test('le parent lit nos phrases, jamais celles du navigateur', () => {
  for (const e of [new NoNetwork(), new Refused(401, 'Numéro ou mot de passe incorrect.'),
    new Error('Votre téléphone refuse les notifications. Autorisez EduSync Parents dans les réglages du téléphone.'),
    new Error('Les notifications n’ont pas pu s’ouvrir. Vérifiez Internet, puis réessayez.')]) expect(said(e)).toBe(e.message);
  for (const e of [new TypeError("Cannot read properties of undefined (reading 'x')"), new Error('Failed to fetch'), 'x']) expect(said(e)).toContain('Un problème est arrivé');
});
