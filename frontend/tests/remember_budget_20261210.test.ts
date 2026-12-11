// @vitest-environment jsdom
// Robot bulletins, 10/12/2026: pages stayed « loading » for minutes although the server had answered in milliseconds — the
// screen waited for the copy kept on the device (offline work) before showing the answer. The copy now has 1.5 s at most.
import {expect, it, vi} from 'vitest';

it('a slow copy on the device never holds back the answer of the server', async () => {
  vi.resetModules(); vi.useFakeTimers();
  vi.doMock('../src/platform/offline_session', async (orig) => ({
    ...(await orig() as object),
    knownContext: () => ({scope: 'school:x', kind: 'SCHOOL'}),
    rememberPlatformRead: () => new Promise(() => undefined),          // the device storage never answers
  }));
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{"ok":true}', {status: 200, headers: {'Content-Type': 'application/json'}})));
  const {resilientFetch, REMEMBER_BUDGET_MS} = await import('../src/platform/connectivity');
  let got: Response | null = null;
  void resilientFetch('/api/v1/pedagogy/results/class?class_id=1&column=P1').then(r => { got = r; });
  await vi.advanceTimersByTimeAsync(REMEMBER_BUDGET_MS + 100);
  expect(got).not.toBeNull();
  expect(await got!.json()).toEqual({ok: true});
  vi.useRealTimers(); vi.unstubAllGlobals(); vi.doUnmock('../src/platform/offline_session');
});
