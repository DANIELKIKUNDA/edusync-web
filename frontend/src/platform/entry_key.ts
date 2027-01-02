import {useRef} from 'react';

/** What an entry screen watches instead of the token (robot, 2027-01-02). The session renews its token by itself every few
 *  minutes: a screen that reloads on it erases what is being typed, or comes back to its first class or period. Once the
 *  screen is loaded, a new token changes nothing; a screen still waiting (no network) keeps trying with each new one. */
export function useEntryKey(token: string, loaded: boolean): string {
  const kept = useRef(token);
  if (!loaded) kept.current = token;
  return kept.current;
}
