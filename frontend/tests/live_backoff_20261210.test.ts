// Robot bulletins, 10/12/2026: a live stream that ends without « ready » (real-time service down) must not be retried at
// once — one browser reconnected 184 000 times in a run and saturated the API. It now waits 2 s, 4 s, 8 s… up to 30 s.
import {afterEach, describe, expect, it, vi} from 'vitest';
import {startLive} from '../src/platform/live';

const closedAtOnce = () => new Response(new ReadableStream({start(c) { c.enqueue(new TextEncoder().encode('retry: 30000\nevent: unavailable\ndata: {}\n\n')); c.close(); }}),
  {status: 200, headers: {'content-type': 'text/event-stream'}});

describe('live stream without the real-time service', () => {
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });
  it('waits longer and longer instead of reconnecting in a loop', async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(async () => closedAtOnce());
    vi.stubGlobal('fetch', fetchMock);
    const stop = startLive(() => 'jeton');
    await vi.advanceTimersByTimeAsync(10);
    expect(fetchMock).toHaveBeenCalledTimes(1);          // no storm: one try, then a pause
    await vi.advanceTimersByTimeAsync(2100);
    expect(fetchMock).toHaveBeenCalledTimes(2);          // after 2 s
    await vi.advanceTimersByTimeAsync(4100);
    expect(fetchMock).toHaveBeenCalledTimes(3);          // after 4 s more
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetchMock.mock.calls.length).toBeLessThan(8); // 8 s, 16 s, 30 s… never hundreds
    stop();
  });
});
