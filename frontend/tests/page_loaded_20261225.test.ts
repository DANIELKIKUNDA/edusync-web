// @vitest-environment jsdom
import {afterEach, describe, expect, it, vi} from 'vitest';
import {whenPageLoaded} from '../src/platform/page_loaded';

const state = (v: DocumentReadyState) => vi.spyOn(document, 'readyState', 'get').mockReturnValue(v);
afterEach(() => vi.restoreAllMocks());
describe('whenPageLoaded', () => {
  it('runs at once when the page is already loaded (the application arrives in a second step)', () => {
    state('complete'); const run = vi.fn(); whenPageLoaded(run); expect(run).toHaveBeenCalledTimes(1);
  });
  it('waits for the page otherwise, and runs once', () => {
    state('interactive'); const run = vi.fn(); whenPageLoaded(run); expect(run).not.toHaveBeenCalled();
    window.dispatchEvent(new Event('load')); window.dispatchEvent(new Event('load')); expect(run).toHaveBeenCalledTimes(1);
  });
});
