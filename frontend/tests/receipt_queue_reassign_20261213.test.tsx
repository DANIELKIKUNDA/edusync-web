// @vitest-environment jsdom
// Owner, 13/12/2026: « pour une caisse déjà passée, c'est dans quel onglet ? » — « Mauvais élève » on any receipt of the queue,
// even of a closed day; the dialog offers only the correction (no cancellation, no refund).
import React from 'react';
import {render, screen, fireEvent, waitFor} from '@testing-library/react';
import {expect, it, vi} from 'vitest';

vi.mock('../src/api', async (orig) => ({
  ...(await orig() as object),
  receiptQueue: async () => ({counts: {PENDING: 0, SUBMITTED: 0, PRINTED: 1, FAILED: 0}, has_more: false,
    items: [{payment_id: 'p1', status: 'PRINTED', queued_at: '2026-12-01T09:12:00Z', printed_at: null, failed_at: null, failure_reason: null, attempts: 1,
             receipt_number: 'REC-2026-000101', amount: '60000', currency: 'CDF', actor_user_id: 'u', student: 'KALALA Banze'}]}),
}));

it('« Mauvais élève » sur un ancien reçu ouvre la correction seule', async () => {
  const {default: ReceiptQueue} = await import('../src/receipt_queue');
  render(<ReceiptQueue token="t" canPrint canReassign/>);
  fireEvent.click(await screen.findByRole('button', {name: /reçus en attente/}));
  fireEvent.click(await screen.findByRole('button', {name: 'Mauvais élève'}));
  await waitFor(() => expect(screen.getByRole('dialog', {name: /REC-2026-000101/})).toBeTruthy());
  expect(screen.queryByText(/Remboursement \(argent rendu\)/)).toBeNull();
  expect(screen.getByText(/Mauvais élève : corriger l’élève/)).toBeTruthy();
});
