// The parent's phone talks to its own doors (/api/v1/parent): own session, never the staff's one. What was read is kept on
// this phone, so the screens open without Internet; it is erased when the parent signs out.
import {friendlyHttpMessage, isHumanMessage} from '../platform/errors';
import {quiet} from './bell';

export type Opened = {payments: boolean; bulletins: boolean; attendance: boolean; conduct: boolean; homework?: boolean; bulletin_rule: 'FREE' | 'PAID_MONTHS'};
export type Child = {id: string; full_name: string; matricule: string; class_label: string; section_label: string; school: {id: string; name: string}; opened: Opened};
export type Home = {parent: {full_name: string; phone: string}; children: Child[]};
export type Amount = {currency: string; amount: string};
export type Payment = {id?: string; receipt: string; paid_at: string; amount: string; currency: string; cancelled: boolean; for: string[]};
export type Fee = {label: string; currency: string; expected: string; settled: string; left: string; due_date: string | null; state: 'PAID' | 'LATE' | 'NOW' | 'LATER'; partial: boolean};
export type Payments = {late: Amount[]; late_labels: string[]; now: Amount[]; paid: Amount[]; fees: Fee[]; payments: Payment[]};
export type Letter = {id: string; kind: 'MESSAGE' | 'SUMMONS' | 'FEES'; title: string; body: string; sent_at: string; read: boolean; school: string};
export type Column = {code: string; label: string; proclaimed_on: string; status: 'CLASSE' | 'NON_CLASSE'; place: number | null; ranked: number; total: number | null; maximum: number; percent: string;
  courses: {label: string; points: number | null; maximum: number; failed: boolean}[]; failures: string[]; advice: string[]};
export type Results = {kept_back: {labels: string[]; periods: string[]} | null; columns: Column[]; bulletin?: boolean};
export type Presence = {days_called: number; absent: number; unjustified: number; late: number; days: {day: string; kind: 'ABSENT' | 'LATE'; reason: string | null}[]};
export type HomeworkDay = {due_on: string; tasks: {course: string; body: string; given_on: string}[]};
export type Homework = {tomorrow: string; to_do: HomeworkDay[]; over: HomeworkDay[]};
export type Conduct = {periods: {code: string; label: string; closed: boolean; points: number; mention: string; adjustment: number; facts: {label: string; points: number; day: string}[]}[]};
export type News = {kind: 'LATE'; amounts: Amount[]; labels: string[]} | {kind: 'PAID'; payment: Payment} | {kind: 'ABSENT' | 'LATE_DAY'; day: string; justified: boolean} | {kind: 'RESULTS'; label: string};

const API = '/api/v1/parent', COPY = 'edusync.parents.', FILES = 'parents-files';      // FILES: the name is also in public/sw.js
let token = '';
let refreshing: Promise<boolean> | null = null;
/** Bumped when the parent signs out: an answer that comes back after it is never kept on the phone. */
let epoch = 0;

export class Refused extends Error { constructor(public status: number, message: string, public code = '') { super(message); } }
export class NoNetwork extends Error { constructor() { super('Pas d’Internet pour le moment. Vérifiez vos données mobiles, puis réessayez.'); } }

/** What the parent reads when something fails: our own sentences, never the words of the browser. */
export const said = (e: unknown): string => e instanceof Error && !(e instanceof TypeError) && isHumanMessage(e.message) ? e.message : 'Un problème est arrivé. Réessayez dans un instant.';

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 20_000);
  try {
    return await fetch(API + path, {...init, credentials: 'include', cache: 'no-store', signal: stop.signal,
      headers: {...(init.body ? {'Content-Type': 'application/json'} : {}), ...(token ? {Authorization: `Bearer ${token}`} : {})}});
  } catch { throw new NoNetwork(); } finally { clearTimeout(timer); }
}

async function answer<T>(r: Response): Promise<T> {
  if (r.ok) return r.status === 204 ? undefined as T : r.json() as Promise<T>;
  const detail = await r.json().then(b => b?.detail).catch(() => null);
  const said = typeof detail === 'string' ? detail : detail?.message;
  throw new Refused(r.status, typeof said === 'string' && isHumanMessage(said) ? said : friendlyHttpMessage(r.status), detail?.code);
}

/** Opens the session of this phone again. False: the parent must sign in. No network is not a refusal. */
export function reopen(): Promise<boolean> {
  return refreshing ??= send('/refresh', {method: 'POST'}).then(async r => {
    if (r.status === 401 || r.status === 403) return false;
    token = (await answer<{access_token: string}>(r)).access_token;
    return true;
  }).finally(() => { refreshing = null; });
}

async function enter(path: string, body: object): Promise<void> {
  token = '';
  token = (await answer<{access_token: string}>(await send(path, {method: 'POST', body: JSON.stringify(body)}))).access_token;
}
export const activate = (b: {phone: string; code: string; password: string; forget_old: boolean}) => enter('/activate', b);
export const signIn = (b: {phone: string; password: string}) => enter('/login', b);
export async function changePassword(current: string, next: string): Promise<void> {
  const post = () => send('/password', {method: 'POST', body: JSON.stringify({current, new: next})});
  let r = await post();
  if (r.status === 401 && await reopen()) r = await post();
  token = (await answer<{access_token: string}>(r)).access_token;
}
export async function signOut(): Promise<void> {
  await answer(await send('/logout', {method: 'POST'}));
  preparedAt = 0;        // refused without network: the session would stay open on the server
  token = ''; forget(); quiet();
}

export type Read<T> = {data: T; at: number; old: boolean};
export function kept<T>(path: string): Read<T> | null {
  try { const raw = localStorage.getItem(COPY + path); return raw ? {...JSON.parse(raw), old: true} : null; } catch { return null; }
}
export function forget(): void {
  epoch++;
  try { Object.keys(localStorage).filter(k => k.startsWith(COPY)).forEach(k => localStorage.removeItem(k)); } catch { /* private mode */ }
  if (typeof caches !== 'undefined') void caches.delete(FILES).catch(() => undefined);
}
export async function read<T>(path: string): Promise<Read<T>> {
  try {
    const mine = epoch;
    if (!token && !await reopen()) throw new Refused(401, 'Reconnectez-vous');
    let r = await send(path);
    if (r.status === 401) { if (!await reopen()) throw new Refused(401, 'Reconnectez-vous'); r = await send(path); }
    const out = {data: await answer<T>(r), at: Date.now()};
    if (mine === epoch) try { localStorage.setItem(COPY + path, JSON.stringify(out)); } catch { /* full or private: the screen still works online */ }
    return {...out, old: false};
  } catch (e) {
    const copy = e instanceof NoNetwork || (e instanceof Refused && e.status >= 500) ? kept<T>(path) : null;
    if (copy) return copy;
    if (e instanceof Refused && [403, 404].includes(e.status)) { try { localStorage.removeItem(COPY + path); } catch { /* private mode */ } }
    throw e;
  }
}

/** A paper of the school (bulletin, receipt): the school's own at each opening, the last one read when there is no Internet. */
export async function paper(path: string): Promise<{file: Blob; old: boolean}> {
  const files = typeof caches === 'undefined' ? null : await caches.open(FILES).catch(() => null);
  const mine = epoch;
  try {
    if (!token && !await reopen()) throw new Refused(401, 'Reconnectez-vous');
    let r = await send(path);
    if (r.status === 401) { if (!await reopen()) throw new Refused(401, 'Reconnectez-vous'); r = await send(path); }
    if (!r.ok) await answer<void>(r);
    const file = await r.blob();
    if (mine === epoch) await files?.put(path, new Response(file)).catch(() => undefined);              // full or private: it still opens online
    return {file, old: false};
  } catch (e) {
    const copy = e instanceof NoNetwork || (e instanceof Refused && e.status >= 500) ? await files?.match(path) : undefined;
    if (copy) return {file: await copy.blob(), old: true};
    if (e instanceof Refused && [403, 404].includes(e.status)) await files?.delete(path);
    throw e;
  }
}

/** A small gesture of the parent (« J’ai lu », the notifications): never kept for later, so it is said when it did not leave. */
export async function act(path: string, method: 'POST' | 'PUT' | 'DELETE', body?: object): Promise<void> {
  const go = () => send(path, {method, ...(body ? {body: JSON.stringify(body)} : {})});
  let r = await go();
  if (r.status === 401 && await reopen()) r = await go();
  await answer<void>(r);
}

/** What the touched notification asks to open: /parents?enfant=…&voir=payments&recu=… It leaves the address at once. */
export type Wish = {child: string; page: string; receipt: string};
export function wishOf(link: string): Wish | null {
  const q = new URL(link, location.origin).searchParams, child = q.get('enfant');
  return child ? {child, page: q.get('voir') ?? 'home', receipt: q.get('recu') ?? ''} : null;
}
export function takeWish(): Wish | null {
  const wish = wishOf(location.href);
  if (wish) history.replaceState(null, '', location.pathname + location.hash);
  return wish;
}

/** /parents#243812345678-12345678, printed as a QR code. What follows « # » never leaves the phone by itself. */
export function takePaper(): {phone: string; code: string} | null {
  const m = /^#(\d{9,15})-(\d{8})$/.exec(location.hash);
  if (!m) return null;
  history.replaceState(null, '', location.pathname);
  return {phone: `+${m[1]}`, code: m[2]};
}

export const money = (a: Amount) => `${Number(a.amount).toLocaleString('fr-FR')} ${a.currency === 'CDF' ? 'FC' : a.currency}`;
export const sums = (list: Amount[]) => list.map(money).join(' + ');
export const day = (iso: string) => new Date(iso.length === 10 ? `${iso}T12:00:00` : iso).toLocaleDateString('fr-FR', {weekday: 'short', day: 'numeric', month: 'long'});
/** The date of this phone, « 2026-12-28 ». */
export const isoToday = () => new Date().toLocaleDateString('sv-SE');
export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n > 1 ? many : one}`;

/* « Nous sommes en brousse » (owner, 31/12/2026): what the parent will open is read while there is Internet, not only what he
   already opened. Every child, every part the school opened, the letters, the bulletin and the last receipts — quietly, one
   after the other, at most every ten minutes. Each read is the screen's own read, kept the screen's own way. */
export const LAST_RECEIPTS = 5;
export function partsOf(child: Child): string[] {
  const o = child.opened;
  return ['news', ...(o.homework ? ['homework'] : []), ...(o.payments ? ['payments'] : []), ...(o.bulletins ? ['results'] : []),
    ...(o.attendance ? ['presence'] : []), ...(o.conduct ? ['conduct'] : [])];
}
let preparedAt = 0;
export async function prepare(home: Home, now = Date.now()): Promise<number> {
  if (now - preparedAt < 10 * 60_000 || (typeof navigator !== 'undefined' && navigator.onLine === false)) return 0;
  preparedAt = now;
  let done = 0;
  const mine = epoch;
  const quietly = async (work: () => Promise<unknown>) => {
    if (mine !== epoch) return;                                   // signed out meanwhile: nothing more is read or kept
    try { await work(); done++; } catch { /* the screen will say it, if it is opened */ }
  };
  await quietly(() => read('/letters'));
  for (const child of home.children) {
    for (const part of partsOf(child)) {
      const path = `/children/${child.id}/${part}`;
      if (part === 'payments') await quietly(async () => {
        const got = await read<Payments>(path);
        for (const p of got.data.payments.filter(x => x.id && !x.cancelled).slice(0, LAST_RECEIPTS)) await quietly(() => paper(`/children/${child.id}/receipts/${p.id}.pdf`));
      });
      else if (part === 'results') await quietly(async () => {
        const got = await read<Results>(path);
        if (got.data.bulletin) await quietly(() => paper(`/children/${child.id}/bulletin.pdf`));
      });
      else await quietly(() => read(path));
    }
  }
  return done;
}
