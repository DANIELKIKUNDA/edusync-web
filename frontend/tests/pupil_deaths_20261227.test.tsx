import {describe, expect, it} from 'vitest';
import {statusOf, statusTone} from '../src/schooling_kit';

describe('un décès est à part des abandons', () => {
  it('ne dit jamais « abandon »', () => {
    expect(statusOf({status: 'ABANDON', deceased: true})).toBe('Décès'); expect(statusTone({status: 'ABANDON', deceased: true})).toBe('deceased');
    expect(statusOf({status: 'ABANDON'})).toContain('Abandon'); expect(statusTone({status: 'ABANDON', deceased: false})).toBe('abandon');
  });
});
