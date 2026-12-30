import {afterEach, describe, expect, it, vi} from 'vitest';
import {EMPTY, firstWish, formula, missing, send, type Wish} from '../src/opening/request';

const FULL: Wish = {...EMPTY, school_name: 'École Espoir', province: 'Haut-Katanga', city: 'Lubumbashi', person_name: 'Aline', phone: '0812345678', email: 'a@b.cd'};
afterEach(() => vi.unstubAllGlobals());

describe('Créer mon école', () => {
  it('says what is missing on each step, and nothing when all is there', () => {
    expect(Object.keys(missing(0, EMPTY))).toEqual(['school_name', 'province', 'city']);
    expect(Object.keys(missing(1, EMPTY))).toEqual(['person_name', 'phone', 'email']);
    expect(Object.keys(missing(2, {...EMPTY, finance: false, parents: true}))).toEqual(['finance']);
    for (const s of [0, 1, 2]) expect(missing(s, FULL)).toEqual({});
  });
  it('opens with the formula touched on the public site, and ignores anything else', () => {
    const plan = (s: string) => formula(firstWish(s));
    expect(plan('?formule=FPR')).toEqual({name: 'Système complet', price: 75});
    expect(plan('?formule=PR')).toEqual({name: 'Pédagogie + Portail parents', price: 45});
    for (const s of ['', '?formule=R', '?formule=<b>', '?formule=PF']) expect(firstWish(s)).toEqual(EMPTY);
  });
  it('accepts the usual ways to write a number', () => {
    for (const phone of ['081 234 56 78', '+243 812345678', '00243812345678', '812345678', '+32 470 12 34 56']) expect(missing(1, {...FULL, phone})).toEqual({});
    for (const phone of ['', '123', '0112345678']) expect(missing(1, {...FULL, phone}).phone).toBeTruthy();
  });
  it('gives the six prices of the public page', () => {
    const p = (finance: boolean, pedagogy: boolean, parents: boolean) => formula({finance, pedagogy, parents})?.price;
    expect([p(true, false, false), p(false, true, false), p(true, false, true), p(false, true, true), p(true, true, false), p(true, true, true)]).toEqual([30, 30, 45, 45, 50, 75]);
    expect(p(false, false, true)).toBeUndefined();
  });
  it('returns the number, and speaks simply when it fails', async () => {
    const answer = (status: number, body: unknown) => vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), {status})));
    answer(201, {reference: 'DEM-000007'}); await expect(send(FULL)).resolves.toBe('DEM-000007');
    answer(422, {detail: 'Choisissez la province.'}); await expect(send(FULL)).rejects.toThrow('Choisissez la province.');
    answer(429, {detail: 'Too many'}); await expect(send(FULL)).rejects.toThrow('Réessayez dans une heure');
    answer(500, {detail: 'psycopg'}); await expect(send(FULL)).rejects.toThrow('n’est pas partie');
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('x'); })); await expect(send(FULL)).rejects.toThrow('Pas de connexion');
  });
});
