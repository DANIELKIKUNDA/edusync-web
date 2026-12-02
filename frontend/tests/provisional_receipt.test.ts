// @vitest-environment jsdom
import {afterEach, expect, it, vi} from 'vitest';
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
