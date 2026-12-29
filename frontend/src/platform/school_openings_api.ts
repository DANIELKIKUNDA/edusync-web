/* The schools that ask to open their space, seen by the platform. */
import {UserFacingError, friendlyHttpMessage} from './errors';

const API = `${import.meta.env.VITE_API_BASE_URL ?? '/api/v1'}/platform/school-openings`;
export type OpeningStatus = 'WAITING' | 'ACCEPTED' | 'REFUSED';
export type SchoolOpening = {id: string; reference: string; school_name: string; province: string; city: string; person_name: string; person_function: string | null;
  phone: string; email: string; finance: boolean; pedagogy: boolean; parents: boolean; status: OpeningStatus; refused_reason: string | null; school_id: string | null;
  school_code: string | null; created_at: string; decided_at: string | null; decided_by: string | null; known_account: boolean; known_name: boolean};
export type OpeningsPage = {items: SchoolOpening[]; waiting: number; can_decide: boolean; told: boolean};
export type OpenedSchool = {school_id: string; code: string; name: string; account: 'CREATED' | 'EXISTING'; invitation_sent: boolean; temporary_password: string | null};

async function ask<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(API + path, {...init, headers: {Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', ...init.headers}});
  const body = await r.json().catch(() => null);
  if (!r.ok) throw new UserFacingError(typeof body?.detail === 'string' && body.detail.length < 300 ? body.detail : friendlyHttpMessage(r.status));
  return body;
}
export const fetchOpenings = (token: string, status: OpeningStatus = 'WAITING') => ask<OpeningsPage>(token, `?status=${status}`);
export const acceptOpening = (token: string, id: string, key: string) => ask<OpenedSchool>(token, `/${id}/accept`, {method: 'POST', headers: {'Idempotency-Key': key}});
export const refuseOpening = (token: string, id: string, key: string, reason: string) =>
  ask<{done: true; told: boolean}>(token, `/${id}/refuse`, {method: 'POST', headers: {'Idempotency-Key': key}, body: JSON.stringify({reason})}).then(r => r.told);
