import {useEffect} from 'react';
import {copyOrganisation} from './organisation_copies';
import {rememberOrganisationSight} from '../platform/offline_session';

const EVERY_MS = 30 * 60_000, LISTS_MS = 6 * 3600_000, FIRST_MS = 3_000, PAUSE_MS = 120;   // the screen in use first, and a phone that stays responsive

/** Prepares the whole space on the device while the network is there; stops as soon as the server stops answering. */
export function useOrganisationCopies(token: string, sees: string[] | undefined) {
  const subjects = sees?.join(',');
  useEffect(() => {
    if (subjects === undefined) return;
    let alive = true, busy = false, copied = 0, listed = 0;
    const list = subjects.split(',').filter(Boolean);
    const get = async (path: string): Promise<unknown> => {
      if (!alive || navigator.onLine === false) throw new Error('unreachable');
      const r = await fetch(path, {headers: {Authorization: `Bearer ${token}`}});
      if (r.headers.has('X-EduSync-Cached-At')) throw new Error('unreachable');       // answered by the device: try again later
      await new Promise(ok => setTimeout(ok, PAUSE_MS));
      return r.ok ? r.json() : null;
    };
    const copy = async () => {
      if (busy || !alive || navigator.onLine === false || Date.now() - copied < EVERY_MS / 2) return;      // a network that comes and goes copies nothing twice
      busy = true;
      const lists = Date.now() - listed > LISTS_MS;
      try { await copyOrganisation(list, get, lists); copied = Date.now(); if (lists) listed = copied; } catch { /* the previous copy stays; next round */ } finally { busy = false; }
    };
    rememberOrganisationSight(list);
    const first = window.setTimeout(copy, FIRST_MS), timer = window.setInterval(copy, EVERY_MS);
    window.addEventListener('online', copy);
    return () => { alive = false; window.clearTimeout(first); window.clearInterval(timer); window.removeEventListener('online', copy); };
  }, [token, subjects]);
}
