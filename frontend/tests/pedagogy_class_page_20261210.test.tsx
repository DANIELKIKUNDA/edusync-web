// @vitest-environment jsdom
// Robot bulletins, 10/12/2026: the page of a class with a « non classé » pupil stayed « loading » for ever although every
// answer had arrived (fictitious robot school, answers captured from the real API).
import React from 'react';
import {render, screen, fireEvent, waitFor} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';
import page from './fixtures/bulletins_class_page_20261210.json';

const pick = (label: '1re A' | '2e CG') => (page as any)[label];
let current: any = null;
vi.mock('../src/api', async (orig) => ({
  ...(await orig() as object),
  getMyTeaching: async () => ({titular_of: [{class_id: current.results.class.id, label: current.results.class.label}], classes: []}),
  getGradeProgress: async () => ({items: []}),
  getClassResults: async () => current.results,
  getMissingMarks: async () => current.missing,
  getProclamationState: async () => current.state,
  getBulletinAvailability: async () => current.avail,
  getE13: async () => { if (current.e13?.detail) throw new Error('409'); return current.e13; },
}));

describe('page of a class in « Bulletins »', () => {
  for (const label of ['2e CG', '1re A'] as const) {
    it(`${label} : the results are shown`, async () => {
      current = pick(label);
      const {BulletinsTab} = await import('../src/pedagogy_bulletins');
      const errors: unknown[] = []; const spy = vi.spyOn(console, 'error').mockImplementation((...a) => { errors.push(a); });
      render(<BulletinsTab token="t" direction={false}/>);
      fireEvent.click(await screen.findByText(label));
      await waitFor(() => expect(document.querySelector('label.pgb-col select')).not.toBeNull(), {timeout: 3000})
        .catch(e => { throw new Error(`${label} : page restée en chargement — ${String(errors[0] ?? '').slice(0, 600)}`); });
      spy.mockRestore();
    });
  }
  it('choosing the period already shown keeps the results (the page used to stay « loading » for ever)', async () => {
    current = pick('1re A');
    const {BulletinsTab} = await import('../src/pedagogy_bulletins');
    render(<BulletinsTab token="t" direction={false}/>);
    fireEvent.click(await screen.findByText('1re A'));
    const select = await waitFor(() => { const x = document.querySelector('label.pgb-col select'); expect(x).not.toBeNull(); return x as HTMLSelectElement; });
    select.dispatchEvent(new Event('change', {bubbles: true}));   // what a browser robot (or some phones) sends
    await new Promise(r => setTimeout(r, 300));
    expect(document.querySelector('label.pgb-col select')).not.toBeNull();
    expect(screen.getAllByRole('button', {name: /^Bulletins officiels de la classe/}).length).toBeGreaterThan(0);
  });
});
