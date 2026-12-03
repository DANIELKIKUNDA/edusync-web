// @vitest-environment jsdom
import {afterEach, expect, it, vi} from 'vitest';
import {printReceipt} from '../src/api';
import {UserFacingError} from '../src/platform/errors';
import {openProvisionalReceipt} from '../src/platform/provisional_receipt';

afterEach(() => vi.restoreAllMocks());

it('ouvre un reçu provisoire imprimable sans appel au serveur', () => {
  const print = vi.fn();
  const popup = {
    document: document.implementation.createHTMLDocument(),
    opener: window,
    print,
    requestAnimationFrame: (callback: FrameRequestCallback) => { callback(0); return 1; },
  };
  vi.spyOn(window, 'open').mockReturnValue(popup as unknown as Window);
  const fetch = vi.spyOn(window, 'fetch');
  expect(openProvisionalReceipt({
    operationId: 'operation-test', queuedAt: '2026-12-02T10:00:00Z',
    lines: [{child: 'Élève de test', classLabel: '6e', labels: ['Minerval'], amount: '12000', currency: 'CDF'}],
  }, 'École de test', true)).toBe(true);
  expect(popup.document.title).toBe('Reçu provisoire');
  expect(popup.document.body.textContent).toContain('Élève de test · 6e');
  expect(popup.document.body.textContent).toMatch(/12\s000 FC/);
  expect(popup.document.body.textContent).toContain('operation-test');
  expect(popup.opener).toBeNull();
  expect(print).toHaveBeenCalledOnce();
  expect(fetch).not.toHaveBeenCalled();
});

it('ouvre le PDF individuel copié lorsque l’impression serveur est hors ligne', async () => {
  const fetch = vi.spyOn(window, 'fetch')
    .mockRejectedValueOnce(new UserFacingError('Hors connexion', 'OFFLINE_READ_ONLY'))
    .mockResolvedValueOnce(new Response(JSON.stringify({pdf: btoa('%PDF-test')})));
  const pdf = await printReceipt('token-test', 'id-test', '80MM');
  expect(pdf.type).toBe('application/pdf');
  expect(pdf.size).toBe(9);
  expect(fetch.mock.calls[1][0]).toBe('/api/v1/finance/checkout/receipts/id-test/offline-copy?format=80MM');
});

it('respecte le refus de réimpression même si une copie pourrait exister', async () => {
  const fetch = vi.spyOn(window, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({detail: 'Refus'}), {status: 403}));
  await expect(printReceipt('token-test', 'id-test')).rejects.toThrow();
  expect(fetch).toHaveBeenCalledOnce();
});
