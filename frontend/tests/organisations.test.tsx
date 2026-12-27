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
