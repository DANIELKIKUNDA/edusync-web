// @vitest-environment jsdom
import React from 'react';
import {afterEach, beforeEach, expect, test, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react';
import {OrganisationsModule} from '../src/platform/organisations';
import {OrganisationField} from '../src/platform/organisation_field';
import OrganisationApp from '../src/organisation_space';
import {OwnOrganisationCard} from '../src/own_organisation';
import {spaceKey, spaceKind} from '../src/platform/spaces';

const subject = (code: string, label: string, state: string, needs: string | null = null, fixed = false) => ({code, label, state, needs, fixed});
const SUBJECTS = [subject('HEADCOUNTS', 'Effectifs', 'OPEN', null, true), subject('MONEY', 'Argent', 'FORBIDDEN'), subject('PUPIL_NAMES', 'Noms des élèves', 'CLOSED'), subject('FAMILIES', 'Familles', 'CLOSED', 'PUPIL_NAMES')];
const POLICY = {subjects: SUBJECTS, dropout_alert: 10, payment_alert: 60, version: 3};
const ROW = {id: 'o1', code: 'ORG-000001', name: 'Coordination Est', kind: 'COORDINATION', kind_label: 'Coordination', status: 'ACTIVE', schools: 1, members: 1};
const SCHOOL = {id: 's1', code: 'ECO-1', name: 'École Une', city: 'Goma', province: 'Nord-Kivu', status: 'ACTIVE', attached_at: '2026-12-27T08:00:00Z'};
const SHEET = {...ROW, version: 2, contact_name: null, contact_phone: null, contact_email: null, policy: POLICY, schools: [SCHOOL], can_manage: true, history: [],
  members: [{id: 'u1', email: 'a@b.cd', full_name: 'Personne Une', active: true, role: 'RESPONSIBLE', role_label: 'Responsable', waiting: false, last_seen_at: null}]};
let calls: {url: string; method: string; body: any; key: string | null}[] = [];
let answers: Record<string, unknown> = {};

beforeEach(() => {
  calls = []; answers = {};
  vi.stubGlobal('scrollTo', () => undefined);
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal('matchMedia', () => ({matches: false, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined}));
  vi.stubGlobal('fetch', vi.fn(async (input: any, init: any = {}) => {
    const url = String(input?.url ?? input); const method = init.method || 'GET';
    calls.push({url, method, body: init.body ? JSON.parse(init.body) : null, key: new Headers(init.headers).get('Idempotency-Key')});
    const hit = Object.keys(answers).sort((a, b) => b.length - a.length).find(k => `${method} ${url}`.startsWith(k));
    return new Response(JSON.stringify(hit ? answers[hit] : {}), {status: hit ? 200 : 404, headers: {'Content-Type': 'application/json'}});
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const write = () => calls.filter(c => c.method !== 'GET');

test('the three kinds of space never share a key', () => {
  expect(spaceKey({scope: 'ORGANISATION', organisation_code: 'org-000001'})).toBe('ORGANISATION:ORG-000001');
  expect(spaceKey({scope: 'SCHOOL', school_code: 'eco-1'})).toBe('SCHOOL:ECO-1');
  expect(spaceKind({scope: 'ORGANISATION', organisation_code: 'ORG-000001'})).toBe('Organisation · ORG-000001');
});

test('the money of a coordination can never be ticked, and what needs another setting takes it along', async () => {
  answers = {'GET /api/v1/platform/organisations': {items: [ROW], can_manage: true}, 'GET /api/v1/platform/organisations/o1': SHEET, 'PUT /api/v1/platform/organisations/o1/policy': {}};
  render(<OrganisationsModule token="t"/>);
  fireEvent.click(await screen.findByRole('button', {name: /Coordination Est/}));
  expect((await screen.findByRole('checkbox', {name: /Argent/}) as HTMLInputElement).disabled).toBe(true);
  expect((screen.getByRole('checkbox', {name: /Effectifs/}) as HTMLInputElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('checkbox', {name: /Familles/}));
  expect((screen.getByRole('checkbox', {name: /Noms des élèves/}) as HTMLInputElement).checked).toBe(true);
  fireEvent.click(screen.getByRole('button', {name: 'Enregistrer'}));
  await waitFor(() => expect(write()).toHaveLength(1));
  expect(write()[0].body).toEqual({subjects: ['HEADCOUNTS', 'FAMILIES', 'PUPIL_NAMES'], dropout_alert: 10, payment_alert: 60, version: 3});
  expect(write()[0].key).toBeTruthy();
});

test('detaching a school asks why before anything is sent', async () => {
  answers = {'GET /api/v1/platform/organisations': {items: [ROW], can_manage: true}, 'GET /api/v1/platform/organisations/o1': SHEET, 'POST /api/v1/platform/organisations/o1/schools/s1/detach': {}};
  render(<OrganisationsModule token="t"/>);
  fireEvent.click(await screen.findByRole('button', {name: /Coordination Est/}));
  fireEvent.click(await screen.findByRole('button', {name: 'Détacher'}));
  const box = await screen.findByRole('dialog');
  expect(box.textContent).toContain('garde toutes ses données');
  fireEvent.click(within(box).getByRole('button', {name: 'Détacher'}));
  expect(write()).toHaveLength(0);
  fireEvent.change(within(box).getByLabelText('Motif *'), {target: {value: 'Fin du contrat'}});
  fireEvent.click(within(box).getByRole('button', {name: 'Détacher'}));
  await waitFor(() => expect(write()[0]?.body).toEqual({reason: 'Fin du contrat'}));
});

test('without the right to manage, the sheet only shows', async () => {
  answers = {'GET /api/v1/platform/organisations': {items: [ROW], can_manage: false}, 'GET /api/v1/platform/organisations/o1': {...SHEET, can_manage: false}};
  render(<OrganisationsModule token="t"/>);
  expect(await screen.findByRole('button', {name: /Coordination Est/})).toBeTruthy();
  expect(screen.queryByRole('button', {name: /Nouvelle organisation/})).toBeNull();
  fireEvent.click(screen.getByRole('button', {name: /Coordination Est/}));
  expect(await screen.findByText('Jamais visible')).toBeTruthy();
  for (const name of [/Détacher/, /Retirer/, /Rattacher/, /Suspendre/, /Ajouter/]) expect(screen.queryByRole('button', {name})).toBeNull();
});

test('a new school may stay alone, and only organisations in service are offered', async () => {
  answers = {'GET /api/v1/platform/organisations': {items: [ROW, {...ROW, id: 'o2', name: 'Ancienne', status: 'SUSPENDED'}], can_manage: true}};
  const chosen = vi.fn(); render(<OrganisationField token="t" value="" onChange={chosen}/>);
  const list = await screen.findByLabelText('Appartient-elle à une organisation ?');
  expect(within(list).getAllByRole('option').map(o => o.textContent)).toEqual(['Non, elle est seule', 'Coordination Est']);
  fireEvent.change(list, {target: {value: 'o1'}}); expect(chosen).toHaveBeenCalledWith('o1');
});

test('the space of the organisation lists its schools and says what an observer does not see', async () => {
  answers = {'GET /api/v1/organisation/me': {organisation: {id: 'o1', name: 'Coordination Est', kind_label: 'Coordination'}, role: 'OBSERVER', role_label: 'Observateur', sees: ['HEADCOUNTS'],
    policy: {...POLICY, subjects: SUBJECTS.map(s => s.code === 'PUPIL_NAMES' ? {...s, state: 'OPEN'} : s)}}, 'GET /api/v1/organisation/schools': {items: [SCHOOL]}};
  render(<OrganisationApp session={{token: 't', organisation: {id: 'o1', code: 'ORG-000001', name: 'Coordination Est', role_label: 'Observateur'}, user: {id: 'u', email: 'a@b.cd', full_name: 'Personne Une'}}} onLogout={() => undefined}/>);
  fireEvent.click((await screen.findAllByRole('button', {name: /Mes écoles/}))[0]);
  expect(await screen.findByText('École Une')).toBeTruthy();
  fireEvent.click(screen.getAllByRole('button', {name: /Ce que je vois/})[0]);
  const names = (await screen.findByText('Noms des élèves')).closest('li')!;
  expect(names.textContent).toContain('Non visible');
  expect(write()).toHaveLength(0);
});

test('a school alone sees nothing new in its settings; an attached one reads what is seen of it', async () => {
  answers = {'GET /api/v1/settings/organisation': {attached: false}};
  const first = render(<OwnOrganisationCard token="t"/>);
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(first.container.innerHTML).toBe('');
  cleanup();
  answers = {'GET /api/v1/settings/organisation': {attached: true, name: 'Coordination Est', kind_label: 'Coordination', since: '2026-12-27T08:00:00Z', suspended: false, subjects: SUBJECTS}};
  render(<OwnOrganisationCard token="t"/>);
  expect(await screen.findByText('Votre organisation : Coordination Est')).toBeTruthy();
  expect(screen.getByText('Argent').closest('li')!.textContent).toContain('Jamais visible');
});

const people = (girls: number, boys: number) => ({girls, boys, total: girls + boys});
const line = (code: string, label: string, girls: number, boys: number, more: object = {}) => ({code, label, schools: 1, classes: 2, pupils: people(girls, boys), girls_share: 50, per_class: 20, largest: 25, detail: [],
  enrolled: people(girls, boys), dropouts: people(0, 0), transfers: people(0, 0), dropout_rate: 0, alarming: false, ...more});
const BAD = line('s1', 'École Une', 20, 20, {dropouts: people(3, 2), dropout_rate: 12.5, alarming: true});
const FIGURES = {organisation: 'Coordination Est', movements: true, dropout_alert: 10, years: ['2026-2027'], schools: 2, total: line('', 'Total', 1020, 980, {schools: 2, classes: 50}),
  by_section: [line('PRIMAIRE', 'Primaire', 20, 20, {detail: [BAD]})], by_level: [line('P1', '1re primaire', 9, 8, {detail: [BAD]})], by_option: [], by_school: [BAD], most_dropouts: [BAD],
  missing: [{id: 's2', name: 'École Neuve', why: 'Aucune année scolaire en cours'}]};
const space = () => render(<OrganisationApp session={{token: 't', organisation: {id: 'o1', code: 'ORG-000001', name: 'Coordination Est', role_label: 'Responsable'}, user: {id: 'u', email: 'a@b.cd', full_name: 'Personne Une'}}} onLogout={() => undefined}/>);

test('the home speaks at once: totals, what to look at, sections that open to their schools', async () => {
  answers = {'GET /api/v1/organisation/figures': FIGURES}; space();
  expect((await screen.findByText('Élèves')).closest('button')!.textContent?.replace(/\s/g, ' ')).toContain('2 000');
  const watch = screen.getByText('À regarder').closest('section')!;
  expect(watch.textContent).toContain('5 abandons (12,5 %)'); expect(watch.textContent).toContain('n’est pas dans les totaux');
  const row = screen.getByRole('button', {name: /^Primaire/}); expect(row.getAttribute('aria-expanded')).toBe('false');
  fireEvent.click(row); expect(row.getAttribute('aria-expanded')).toBe('true');
  expect(within(row.closest('li')!).getByRole('button', {name: /École Une/})).toBeTruthy();
  expect(screen.queryByRole('button', {name: 'Par option'})).toBeNull(); expect(write()).toHaveLength(0);
});

test('a school opens to its classes, and back returns', async () => {
  answers = {'GET /api/v1/organisation/figures': FIGURES, 'GET /api/v1/organisation/schools/s1/figures': {...FIGURES, missing: null, school: {id: 's1', name: 'École Une', place: 'Goma', code: 'ECO-1', sees: ['HEADCOUNTS', 'MOVEMENTS']},
    classes: [{id: 'c1', label: '1re A', section: 'Primaire', level: '1re primaire', pupils: people(11, 12), dropouts: people(1, 0), transfers: people(0, 0)}]}}; space();
  fireEvent.click(within((await screen.findByText('À regarder')).closest('section')!).getByRole('button', {name: /École Une/}));
  expect((await screen.findByText('1re A')).closest('li')!.textContent).toContain('11 filles · 12 garçons');
  fireEvent.click(screen.getAllByRole('button', {name: /Retour/})[0]);
  expect(await screen.findByText('À regarder')).toBeTruthy();
});

test('when the organisation does not see the movements, the word does not appear', async () => {
  const {dropouts, transfers, enrolled, dropout_rate, alarming, ...bare} = BAD;
  answers = {'GET /api/v1/organisation/figures': {...FIGURES, movements: false, total: bare, by_section: [bare], by_level: [bare], by_school: [bare], most_dropouts: [], missing: []}};
  const {container} = space(); await screen.findByText('Filles et garçons');
  expect(container.textContent).not.toMatch(/abandon/i);
});

/* part 3: the money and the entry in a school */
const fee = (due: string, paid: string, late: string, rate: number | null, currency = 'CDF') => ({currency, expected: '900000', settled: paid, left: '500000', due, due_settled: paid, late, rate});
const PAID = {code: 's1', label: 'École Une', fees: [fee('100000', '40000', '60000', 40)], received: [{currency: 'CDF', today: '12500', week: '12500', month: '40000', year: '40000'}], alarming: true};
const MONEY = {organisation: 'Groupe', payment_alert: 60, years: ['2026-2027'], total: {...PAID, code: '', label: 'Total'}, by_section: [], schools: 1, by_school: [PAID], missing: []};
const see = (...sees: string[]) => ({organisation: {id: 'o1', name: 'Groupe', kind_label: 'Promoteur privé'}, role: 'RESPONSIBLE', role_label: 'Responsable', sees, policy: POLICY});
const inSchool = (...sees: string[]) => ({...FIGURES, school: {id: 's1', name: 'École Une', place: 'Goma', code: 'ECO-1', sees}, missing: null,
  classes: [{id: 'c1', label: '1re A', section: 'Primaire', level: '1re', pupils: {girls: 1, boys: 1, total: 2}}]});
const plain = (e: Element) => (e.textContent ?? '').replace(/\s/g, ' ');

test('a promoter reads the money of the day and is told which school collects too little', async () => {
  answers = {'GET /api/v1/organisation/me': see('HEADCOUNTS', 'MONEY'), 'GET /api/v1/organisation/figures': {...FIGURES, missing: []}, 'GET /api/v1/organisation/money': MONEY};
  const {container} = space();
  const glance = (await screen.findByText('Reçu aujourd’hui')).closest('button')!;
  expect(plain(glance)).toContain('12 500 FC'); expect(plain(container)).toContain('40 % payé : votre alerte est à 60 %');
  fireEvent.click(glance);
  expect(await screen.findByText('À payer jusqu’à aujourd’hui')).toBeTruthy(); expect(plain(container)).toContain('En retard60 000 FC');
});

test('without the money, nothing is asked and the word does not appear', async () => {
  answers = {'GET /api/v1/organisation/me': see('HEADCOUNTS'), 'GET /api/v1/organisation/figures': {...FIGURES, missing: []}, 'GET /api/v1/organisation/schools/s1/figures': inSchool('HEADCOUNTS')};
  const {container} = space(); await screen.findByText('Filles et garçons');
  expect(container.textContent).not.toMatch(/argent|reçu/i); expect(calls.some(c => c.url.includes('/money'))).toBe(false);
});

test('a class opens to its pupils, and a pupil to the parts that were sent, nothing else', async () => {
  answers = {'GET /api/v1/organisation/me': see('HEADCOUNTS', 'PUPIL_NAMES', 'ENTER_SCHOOL'), 'GET /api/v1/organisation/figures': {...FIGURES, missing: []},
    'GET /api/v1/organisation/schools': {items: [SCHOOL]}, 'GET /api/v1/organisation/schools/s1/figures': inSchool('HEADCOUNTS', 'PUPIL_NAMES', 'ENTER_SCHOOL'),
    'GET /api/v1/organisation/schools/s1/classes/c1/pupils': {items: [{id: 'p1', name: 'Amani Un', matricule: 'A1', gender: 'F', class_id: 'c1', class_label: '1re A', state: 'LEFT', state_label: 'Abandon'}], movements: true, limit: 40},
    'GET /api/v1/organisation/schools/s1/pupils/p1': {pupil: {id: 'p1', name: 'Amani Un', matricule: 'A1', gender: 'F', class_id: 'c1', class_label: '1re A'}, validated: true,
      guardians: [{name: 'Maman Un', role: 'Mère', phone: '0990000001', main: true}]}};
  const {container} = space();
  fireEvent.click((await screen.findAllByRole('button', {name: /Mes écoles/}))[0]);
  fireEvent.click(await screen.findByRole('button', {name: /École Une/}));
  fireEvent.click(await screen.findByRole('button', {name: /1re A/}));
  const one = await screen.findByRole('button', {name: /Amani Un/}); expect(one.textContent).toContain('Abandon');
  fireEvent.click(one);
  expect((await screen.findByRole('link', {name: /0990000001/})).getAttribute('href')).toBe('tel:0990000001');
  expect(container.textContent).not.toMatch(/Paiements|Résultats|Présences/);
  fireEvent.click(screen.getAllByRole('button', {name: 'Retour'})[0]);
  expect(await screen.findByRole('button', {name: /Amani Un/})).toBeTruthy();
  expect(write()).toHaveLength(0);
});

const ALERT = {id: 'a1', school: {id: 's1', name: 'École Une'}, urgent: true, title: 'Paiements trop bas', body: '40 % payé, contre 80 % en moyenne dans vos autres écoles.', since: '2026-12-20', settled_on: null, new: true, opens: 'money'};
const ALERTS = {checked_at: '2026-12-27T07:05:00+02:00', unseen: 1, open: [ALERT, {...ALERT, id: 'a2', urgent: false, new: false, title: 'Classe très chargée', body: '2e B a 84 élèves.', opens: 'counts'}],
  settled: [{...ALERT, id: 'a3', new: false, title: 'Caisse restée ouverte', settled_on: '2026-12-26'}]};

test('the alerts: the bell counts, the page says the school and the comparison, and opening it is told once', async () => {
  answers = {'GET /api/v1/organisation/figures': FIGURES, 'GET /api/v1/organisation/alerts': ALERTS, 'POST /api/v1/organisation/alerts/seen': {}}; space();
  const bell = await screen.findByRole('button', {name: 'Alertes, 1 nouvelle'});
  expect((await screen.findByRole('button', {name: /1 alerte urgente · 1 à surveiller/})).textContent).toContain('École Une');
  fireEvent.click(bell);
  const urgent = (await screen.findByRole('heading', {name: 'Urgent'})).closest('section')!;
  expect(urgent.textContent).toContain('École Une'); expect(urgent.textContent).toContain('contre 80 %'); expect(urgent.textContent).toContain('Nouveau');
  expect(screen.getByRole('heading', {name: 'À surveiller'}).closest('section')!.textContent).toContain('84 élèves');
  expect(screen.getByRole('heading', {name: 'Réglé ces derniers jours'}).closest('section')!.textContent).toContain('réglé le 26 décembre');
  await waitFor(() => expect(screen.queryByRole('button', {name: 'Alertes, 1 nouvelle'})).toBeNull());
  expect(write().map(c => c.url)).toEqual(['/api/v1/organisation/alerts/seen']);
});

test('no alert: a calm sentence, and nothing on the home', async () => {
  answers = {'GET /api/v1/organisation/figures': FIGURES, 'GET /api/v1/organisation/alerts': {...ALERTS, open: [], settled: [], unseen: 0}, 'POST /api/v1/organisation/alerts/seen': {}}; space();
  fireEvent.click(await screen.findByRole('button', {name: 'Alertes'}));
  expect(await screen.findByText('Rien à signaler dans vos écoles.')).toBeTruthy(); expect(screen.queryByRole('heading', {name: 'Urgent'})).toBeNull();
});

test('touching the notification of the phone opens the alerts', async () => {
  answers = {'GET /api/v1/organisation/figures': FIGURES, 'GET /api/v1/organisation/alerts': ALERTS, 'POST /api/v1/organisation/alerts/seen': {}};
  sessionStorage.setItem('edusync.pending.push', '/?page=alertes'); space();
  expect(await screen.findByRole('heading', {name: 'Urgent'})).toBeTruthy(); expect(sessionStorage.getItem('edusync.pending.push')).toBeNull();
});
