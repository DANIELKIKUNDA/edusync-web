// @vitest-environment jsdom
// Owner, 11/12/2026 (screenshot of « File des reçus » without network: « Hors connexion : cette action demande le réseau »).
// Several receipts print from the copies kept on the device; the paper state of a receipt is kept and replayed later.
import {PDFDocument} from 'pdf-lib';
import {afterEach, expect, it, vi} from 'vitest';
import {UserFacingError} from '../src/platform/errors';

afterEach(() => { vi.unstubAllGlobals(); vi.resetModules(); });

const onePagePdf = async () => { const d = await PDFDocument.create(); d.addPage(); return Buffer.from(await d.save()).toString('base64'); };

it('« Imprimer les reçus affichés » sans réseau : un seul document fait des copies de chaque reçu gardées sur l’appareil', async () => {
  const copy = await onePagePdf();
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') throw new UserFacingError('Hors connexion : cette action demande le réseau', 'OFFLINE_READ_ONLY');
    if (String(url).includes('/offline-copy')) return new Response(JSON.stringify({pdf: copy}), {status: 200, headers: {'Content-Type': 'application/json'}});
    return new Response('{}', {status: 404});
  }));
  const api = await import('../src/api');
  const ids = ['11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222', '33333333-3333-3333-3333-333333333333'];
  const pdf = await api.receiptQueuePdf('t', ids);
  const doc = await PDFDocument.load(await pdf.arrayBuffer());
  expect(doc.getPageCount()).toBe(3);
  expect(api.isLocalReceiptPdf(pdf)).toBe(true);
});

it('« Confirmer imprimé », « Échec » et « Les classer dans Envoyés » se gardent sur l’appareil sans réseau', async () => {
  const {offlineWriteKind} = await import('../src/offline/outbox');
  expect(offlineWriteKind('/api/v1/finance/checkout/receipt-queue/11111111-1111-1111-1111-111111111111/status')?.[0]).toBe('RECEIPT');
  expect(offlineWriteKind('/api/v1/finance/checkout/receipt-queue/status')?.[0]).toBe('RECEIPT');
  expect(offlineWriteKind('/api/v1/finance/checkout/receipt-queue/clear-older')?.[0]).toBe('RECEIPT');
});
