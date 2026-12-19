// @vitest-environment jsdom
import React from 'react';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import {cleanup, render, screen, waitFor, within} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {PayrollMonth, toCents} from '../src/payroll_month';
import PersonnelPage from '../src/personnel';

const item = (n: number, staff: string, over = {}) => ({staff_id: staff, staff_name: `AGENT ${staff}`, employee_no: `P-${staff}`, student_id: `s${n}`, student_name: `ENFANT ${n}`, class_label: '1re A',
  charge_id: `c${n}`, label: 'Minerval', currency: 'CDF', balance: '50000.00', deducted: '0.00', earlier: [], ...over});
let posts: {path: string; body: any; key: string | null}[]; let fail: boolean;
const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), {status, headers: {'Content-Type': 'application/json'}});
const staff = {id: 'a', version: 1, employee_no: 'P-a', last_name: 'KABILA', middle_name: 'TEST', first_name: 'Jean', status: 'ACTIVE', category: 'ENSEIGNANT', assignments: [], history: []};
beforeEach(() => {
  posts = []; fail = false;
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = new URL(String(input), 'http://x');
    if (init?.method === 'POST') {
      posts.push({path: u.pathname, body: JSON.parse(String(init.body)), key: new Headers(init.headers).get('Idempotency-Key')});
      if (fail) return json({detail: 'La liste a changé : actualisez la page puis vérifiez les enfants'}, 409);
      return json({month_label: 'Novembre', children: 2, settlement_ids: ['x', 'y'], currency_totals: {CDF: '100000.00'}, cancelled: 2});
    }
    if (u.pathname.endsWith('/payroll-deductions/sheet')) return json({month: 3, children: 3, family_payers: 1, items: [item(1, 'a'), item(2, 'a'), item(3, 'b')],
      months: [{order: 2, label: 'Octobre', open: 0, deducted: 3, started: true, advance: false}, {order: 3, label: 'Novembre', open: 3, deducted: 0, started: true, advance: false}, {order: 4, label: 'Décembre', open: 3, deducted: 0, started: false, advance: false}]});
    if (u.pathname.endsWith('/personnel')) return json({items: [staff], total: 1, limit: 200, offset: 0});
    if (u.pathname.endsWith('/personnel/a')) return json(staff);
    return json({detail: 'inattendu'}, 500);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); document.querySelectorAll('.eduDialogBackdrop').forEach(x => x.remove()); });

const all = () => true;
it('tous les enfants sont déjà cochés ; on décoche une exception, on confirme une fois, on peut annuler', async () => {
  render(<PayrollMonth token="t" can={all}/>);
  await screen.findByText('ENFANT 1');
  expect(screen.getAllByRole('checkbox').every(x => (x as HTMLInputElement).checked)).toBe(true);
  expect((screen.getByRole('button', {name: /Décembre/}) as HTMLButtonElement).disabled).toBe(true);
  await userEvent.click(screen.getByRole('checkbox', {name: /ENFANT 3/}));
  await userEvent.click(screen.getByRole('button', {name: 'Confirmer Novembre'}));
  expect(posts).toHaveLength(0);                                             // rien avant le « oui »
  await userEvent.click(await screen.findByRole('button', {name: 'Oui, confirmer'}));
  await screen.findByText(/2 enfants en ordre pour Novembre/);
  expect(posts[0].body).toEqual({month: 3, items: [{charge_id: 'c1', amount: '50000.00'}, {charge_id: 'c2', amount: '50000.00'}]});
  await userEvent.click(screen.getByRole('button', {name: 'Annuler'}));
  await userEvent.click(await screen.findByRole('button', {name: 'Oui, annuler'}));
  await waitFor(() => expect(posts[1]?.path).toContain('/payroll-deductions/cancel-month'));
  expect(posts[1].body.settlement_ids).toEqual(['x', 'y']);
});

it('un montant trop grand bloque la confirmation ; un renvoi garde la même clé', async () => {
  fail = true;
  render(<PayrollMonth token="t" can={all}/>);
  await userEvent.click(await screen.findByRole('button', {name: 'Changer le montant de ENFANT 1'}));
  const box = screen.getByRole('textbox', {name: /ENFANT 1/});
  await userEvent.clear(box); await userEvent.type(box, '60000');
  expect((screen.getByRole('button', {name: 'Confirmer Novembre'}) as HTMLButtonElement).disabled).toBe(true);
  await userEvent.clear(box); await userEvent.type(box, '20000');
  for (let i = 0; i < 2; i++) { await userEvent.click(screen.getByRole('button', {name: 'Confirmer Novembre'})); await userEvent.click(await screen.findByRole('button', {name: 'Oui, confirmer'})); await waitFor(() => expect(posts).toHaveLength(i + 1)); await screen.findByText(/La liste a changé/); }
  expect(posts[0].body.items[0].amount).toBe('20000.00'); expect(posts[0].key).toBe(posts[1].key);
  expect([toCents('12 500,5'), toCents('abc'), toCents('')]).toEqual([1250050, null, null]);
});

it('la fiche de l’agent s’ouvre hors de la page, au-dessus de tout, et Échap la ferme', async () => {
  const {container} = render(<PersonnelPage token="t" permissions={['personnel.read', 'personnel.staff_children.read']} schoolName="École"/>);
  await userEvent.click((await screen.findAllByRole('button', {name: /fiche/i}))[0]);
  const card = await screen.findByRole('dialog', {name: /KABILA/});
  expect(container.contains(card)).toBe(false);
  expect(within(card).getByRole('tab', {name: 'Profil'}).getAttribute('aria-selected')).toBe('true');
  expect(screen.queryByRole('button', {name: /Retenues du mois/})).toBeNull();   // sans le droit de confirmer, pas d'onglet
  await userEvent.keyboard('{Escape}');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
});
