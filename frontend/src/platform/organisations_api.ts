/* Organisations (2026-12-26): the platform's register, the space of an organisation, and what a school reads about its own. */
import type {BellConfig} from './phone_bell';
import type {Payments, Presence, Results} from '../parents/api';
import {UserFacingError, friendlyHttpMessage} from './errors';

const API = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';
const auth = (token: string) => ({Authorization: `Bearer ${token}`, 'Content-Type': 'application/json'});

export type OrganisationKind = 'PRIVATE' | 'COORDINATION' | 'PUBLIC';
export type OrganisationRole = 'RESPONSIBLE' | 'OBSERVER';
export type SubjectState = 'OPEN' | 'CLOSED' | 'FORBIDDEN' | 'NO_MODULE';
export type Subject = {code: string; label: string; state: SubjectState; fixed: boolean; needs: string | null};
export type Policy = {subjects: Subject[]; dropout_alert: number; payment_alert: number; version: number};
export type OrganisationRow = {id: string; code: string; name: string; kind: OrganisationKind; kind_label: string; status: 'ACTIVE' | 'SUSPENDED'; schools: number; members: number};
export type OrganisationSchool = {id: string; code: string; name: string; city: string | null; province: string | null; status: string; attached_at: string};
export type OrganisationMember = {id: string; email: string; full_name: string; active: boolean; role: OrganisationRole; role_label: string; waiting: boolean; last_seen_at: string | null};
export type OrganisationSheet = Omit<OrganisationRow, 'schools' | 'members'> & {contact_name: string | null; contact_phone: string | null; contact_email: string | null;
  version: number; policy: Policy; schools: OrganisationSchool[]; members: OrganisationMember[]; can_manage: boolean;
  history: {occurred_at: string; action: string; reason: string | null; actor: string | null; school: string | null}[]};
export type FreeSchool = {id: string; code: string; name: string; city: string | null; province: string | null};
export type Description = {name: string; kind: OrganisationKind; contact_name: string; contact_phone: string; contact_email: string};
export type SpaceMe = {organisation: {id: string; name: string; kind_label: string}; role: OrganisationRole; role_label: string; sees: string[]; policy: Policy};
export type OwnOrganisation = {attached: false} | {attached: true; name: string; kind_label: string; since: string; suspended: boolean; subjects: Subject[]};

export const KINDS: [OrganisationKind, string, string][] = [
  ['PRIVATE', 'Promoteur privé', 'Suit tout : élèves, résultats et argent'],
  ['COORDINATION', 'Coordination d’écoles conventionnées', 'Suit la scolarité seulement, jamais l’argent'],
  ['PUBLIC', 'Écoles publiques', 'Suit la scolarité seulement, jamais l’argent']];
export const ROLES: [OrganisationRole, string, string][] = [
  ['RESPONSIBLE', 'Responsable', 'Voit tout ce que l’organisation a le droit de voir'],
  ['OBSERVER', 'Observateur', 'Voit les chiffres, jamais les noms des élèves']];

async function answer<T>(r: Response): Promise<T> {
  if (r.ok) return r.json();
  let detail = '';
  try { const b = await r.json(); if (typeof b?.detail === 'string' && b.detail.length < 300) detail = b.detail; } catch { /* non JSON */ }
  throw new UserFacingError(detail || friendlyHttpMessage(r.status));
}
const read = async <T,>(token: string, path: string, signal?: AbortSignal) => answer<T>(await fetch(`${API}${path}`, {headers: auth(token), signal}));
const send = async <T,>(token: string, method: 'POST' | 'PUT', path: string, body: unknown, key: string = crypto.randomUUID()) =>
  answer<T>(await fetch(`${API}/platform/organisations${path}`, {method, headers: {...auth(token), 'Idempotency-Key': key}, body: JSON.stringify(body)}));
const search = (q: string) => q.trim() ? `?q=${encodeURIComponent(q.trim())}` : '';

// platform
export const listOrganisations = (token: string, q = '', signal?: AbortSignal) => read<{items: OrganisationRow[]; can_manage: boolean}>(token, `/platform/organisations${search(q)}`, signal);
export const organisationSheet = (token: string, id: string, signal?: AbortSignal) => read<OrganisationSheet>(token, `/platform/organisations/${id}`, signal);
export const freeSchools = (token: string, q: string, signal?: AbortSignal) => read<{items: FreeSchool[]}>(token, `/platform/organisations/free-schools${search(q)}`, signal);
export const createOrganisation = (token: string, key: string, v: Description) => send<{id: string}>(token, 'POST', '', v, key);
export const updateOrganisation = (token: string, id: string, version: number, v: Description) => send(token, 'PUT', `/${id}`, {...v, version});
export const savePolicy = (token: string, id: string, v: {subjects: string[]; dropout_alert: number; payment_alert: number; version: number}) => send(token, 'PUT', `/${id}/policy`, v);
export const switchOrganisation = (token: string, id: string, action: 'suspend' | 'reopen', reason: string) => send(token, 'POST', `/${id}/${action}`, {reason});
export const attachSchool = (token: string, id: string, schoolId: string) => send(token, 'POST', `/${id}/schools`, {school_id: schoolId});
export const detachSchool = (token: string, id: string, schoolId: string, reason: string) => send(token, 'POST', `/${id}/schools/${schoolId}/detach`, {reason});
export const addMember = (token: string, id: string, key: string, v: {email: string; full_name: string; role: OrganisationRole}) =>
  send<{account: 'CREATED' | 'EXISTING'; full_name: string; temporary_password: string | null}>(token, 'POST', `/${id}/members`, v, key);
export const changeMemberRole = (token: string, id: string, userId: string, role: OrganisationRole) => send(token, 'PUT', `/${id}/members/${userId}`, {role});
export const withdrawMember = (token: string, id: string, userId: string, reason: string) => send(token, 'POST', `/${id}/members/${userId}/withdraw`, {reason});
// the space of the organisation, then the school
export const spaceMe = (token: string, signal?: AbortSignal) => read<SpaceMe>(token, '/organisation/me', signal);
export const spaceSchools = (token: string, q: string, signal?: AbortSignal) => read<{items: OrganisationSchool[]}>(token, `/organisation/schools${search(q)}`, signal);
export const ownOrganisation = (token: string, signal?: AbortSignal) => read<OwnOrganisation>(token, '/settings/organisation', signal);

// the dashboards of the organisation: the server adds up, the screen shows
export type People = {girls: number; boys: number; total: number};
export type FigureLine = {code: string; label: string; schools: number; classes: number; pupils: People; girls_share: number; per_class: number; largest: number; detail: FigureLine[];
  enrolled?: People; dropouts?: People; transfers?: People; deaths?: number; dropout_rate?: number; alarming?: boolean};
type Synthesis = {organisation: string; movements: boolean; dropout_alert: number; years: string[]; total: FigureLine; by_section: FigureLine[]; by_level: FigureLine[]; by_option: FigureLine[]};
export type OrganisationFigures = Synthesis & {schools: number; by_school: FigureLine[]; most_dropouts: FigureLine[]; missing: {id: string; name: string; why: string}[]};
export type ClassLine = {id: string; label: string; section: string; level: string; pupils: People; dropouts?: People; transfers?: People; deaths?: number};
export type SchoolFigures = Synthesis & {school: {id: string; name: string; place: string; code: string; sees: string[]}; missing: string | null; classes: ClassLine[]};
const figuresPath = (school?: string) => school ? `/organisation/schools/${school}/figures` : '/organisation/figures';
export const organisationFigures = (token: string, signal?: AbortSignal) => read<OrganisationFigures>(token, figuresPath(), signal);
export const schoolFigures = (token: string, school: string, signal?: AbortSignal) => read<SchoolFigures>(token, figuresPath(school), signal);
const paper = async (token: string, path: string, query = ''): Promise<Blob> => { const r = await fetch(`${API}${path}.pdf${query}`, {headers: auth(token)}); return r.ok ? r.blob() : answer<Blob>(r); };
export const figuresPaper = (token: string, school?: string) => paper(token, figuresPath(school));

// the money, only for a private promoter; amounts stay strings, francs and dollars are never added
export type Fees = {currency: string; expected: string; settled: string; left: string; due: string; due_settled: string; late: string; rate: number | null};
export type Received = {currency: string; today: string; week: string; month: string; year: string};
export type MoneyLine = {code: string; label: string; fees: Fees[]; received: Received[]; alarming: boolean};
type MoneySynthesis = {organisation: string; payment_alert: number; years: string[]; total: MoneyLine; by_section: MoneyLine[]};
export type OrganisationMoney = MoneySynthesis & {schools: number; by_school: MoneyLine[]; missing: {id: string; name: string; why: string}[]};
export type SchoolMoney = MoneySynthesis & {school: {id: string; name: string}; missing: string | null; classes: MoneyLine[]};
const moneyPath = (school?: string) => school ? `/organisation/schools/${school}/money` : '/organisation/money';
export const organisationMoney = (token: string, signal?: AbortSignal) => read<OrganisationMoney>(token, moneyPath(), signal);
export const schoolMoney = (token: string, school: string, signal?: AbortSignal) => read<SchoolMoney>(token, moneyPath(school), signal);
export const moneyPaper = (token: string, school?: string) => paper(token, moneyPath(school));

// the results, one section and one period at a time; the names only when the organisation may see the pupils
export type ResultsChoice = {section: string; column: string};
export type ResultLine = {code: string; label: string; schools: number; classes: number; waiting_classes: number; taking_part: number; passed: number; rate: number | null; detail: ResultLine[]};
export type OrganisationLaureate = {student_id: string; place: number; name: string; sex: string | null; school_id: string; school: string; class: string; percent: string; mention: string};
export type ResultsSynthesis = {organisation: string; sections: {code: string; label: string; columns: {code: string; label: string}[]}[]; section: string | null; column: string | null; names: boolean;
  total: ResultLine; by_level: ResultLine[]; by_option: ResultLine[]; best?: OrganisationLaureate[]; best_by_option?: {label: string; best: OrganisationLaureate[]}[]};
export type OrganisationResults = ResultsSynthesis & {schools: number; by_school: ResultLine[]; missing: {id: string; name: string; why: string}[]};
export type SchoolResults = ResultsSynthesis & {school: {id: string; name: string}; missing: string | null; classes: ResultLine[]};
const chosen = (c: ResultsChoice) => { const q = new URLSearchParams(); if (c.section) q.set('section', c.section); if (c.column) q.set('column', c.column); return q.size ? `?${q}` : ''; };
const resultsPath = (school?: string) => school ? `/organisation/schools/${school}/results` : '/organisation/results';
export const organisationResults = (token: string, c: ResultsChoice, signal?: AbortSignal) => read<OrganisationResults>(token, resultsPath() + chosen(c), signal);
export const schoolResults = (token: string, school: string, c: ResultsChoice, signal?: AbortSignal) => read<SchoolResults>(token, resultsPath(school) + chosen(c), signal);
export const resultsPaper = (token: string, c: ResultsChoice, school?: string) => paper(token, resultsPath(school), chosen(c));

// the calls of one month: no pupil is named
export type CallLine = {code: string; label: string; called: number; absent: number; late: number; absence_rate: number | null; late_rate: number | null; calls: number; expected: number; missing_calls: number;
  unjustified: number; alarming: boolean; detail: CallLine[]};
export type AttendanceSynthesis = {organisation: string; month: string; until: string; months: string[]; total: CallLine; by_section: CallLine[]; by_level: CallLine[]};
export type OrganisationAttendance = AttendanceSynthesis & {schools: number; by_school: CallLine[]; missing: {id: string; name: string; why: string}[]};
export type SchoolAttendance = AttendanceSynthesis & {school: {id: string; name: string}; missing: string | null; classes: CallLine[]};
const callsPath = (school?: string) => school ? `/organisation/schools/${school}/attendance` : '/organisation/attendance';
const inMonth = (m: string) => m ? `?month=${m}` : '';
export const organisationAttendance = (token: string, month: string, signal?: AbortSignal) => read<OrganisationAttendance>(token, callsPath() + inMonth(month), signal);
export const schoolAttendance = (token: string, school: string, month: string, signal?: AbortSignal) => read<SchoolAttendance>(token, callsPath(school) + inMonth(month), signal);
export const attendancePaper = (token: string, month: string, school?: string) => paper(token, callsPath(school), inMonth(month));

// this year beside last year; the movements come only when the policy opens them
export type EvolutionLine = {code: string; label: string; schools: number; pupils: number; pupils_last: number; difference: number; growth: number | null; shrinking: boolean; girls_share: number | null; girls_share_last: number | null;
  detail: EvolutionLine[]; dropouts?: number; dropout_rate?: number | null; dropouts_same_day?: number; dropout_rate_same_day?: number | null; dropouts_last_year?: number; new?: number; expected?: number; back?: number;
  not_back?: number; back_rate?: number | null};
export type EvolutionSynthesis = {organisation: string; movements: boolean; years: {last: string; now: string}[]; total: EvolutionLine; by_section: EvolutionLine[]; by_level: EvolutionLine[]};
export type OrganisationEvolution = EvolutionSynthesis & {schools: number; by_school: EvolutionLine[]; missing: {id: string; name: string; why: string}[]};
export type SchoolEvolution = EvolutionSynthesis & {school: {id: string; name: string}; missing: string | null};
export type RateLine = {code: string; label: string; rate: number; rate_last: number; difference: number};
export type EvolutionResults = {sections: {code: string; label: string; columns: {code: string; label: string}[]}[]; section: string | null; column: string | null; total: RateLine | null; by_school: RateLine[]};
const evolutionPath = (school?: string) => school ? `/organisation/schools/${school}/evolution` : '/organisation/evolution';
export const organisationEvolution = (token: string, signal?: AbortSignal) => read<OrganisationEvolution>(token, evolutionPath(), signal);
export const schoolEvolution = (token: string, school: string, signal?: AbortSignal) => read<SchoolEvolution>(token, evolutionPath(school), signal);
export const evolutionResults = (token: string, c: ResultsChoice, school?: string, signal?: AbortSignal) => read<EvolutionResults>(token, `${evolutionPath(school)}/results${chosen(c)}`, signal);
export const evolutionPaper = (token: string, school?: string) => paper(token, evolutionPath(school));

// what each school still has to finish, its pupils in danger (counted), and the month on one page
export type WorkTask = {code: string; label: string; done: number; total: number; left: number; share: number};
export type Danger = {pupils: number; both: number; absent: number; failing: number; share: number};
export type WorkLine = {id: string; name: string; last_use: string | null; to_finish: number; tasks: WorkTask[]; danger: Danger | null};
export type OrganisationWork = {organisation: string; on: string; schools: number; up_to_date: number; danger: Danger | null; by_school: WorkLine[]; missing: {id: string; name: string; why: string}[]};
export const organisationWork = (token: string, signal?: AbortSignal) => read<OrganisationWork>(token, '/organisation/work', signal);
export const workPaper = (token: string) => paper(token, '/organisation/work');
export const reportPaper = (token: string) => paper(token, '/organisation/report');

// inside a school, by name, when the policy opens it
export type PupilRow = {id: string; name: string; matricule: string | null; gender: string | null; class_id: string; class_label: string; state?: 'PRESENT' | 'LEFT' | 'MOVED'; state_label?: string};
export type PupilList = {items: PupilRow[]; movements: boolean; limit: number};
export type PupilFile = {pupil: PupilRow; validated: boolean; guardians?: {name: string; role: string; phone: string | null; main: boolean}[]; money?: Payments; results?: Results; presence?: Presence};
export const classPupils = (token: string, school: string, cls: string, signal?: AbortSignal) => read<PupilList>(token, `/organisation/schools/${school}/classes/${cls}/pupils`, signal);
export const findPupils = (token: string, school: string, q: string, signal?: AbortSignal) => read<PupilList>(token, `/organisation/schools/${school}/pupils${search(q)}`, signal);
export const pupilFile = (token: string, school: string, id: string, signal?: AbortSignal) => read<PupilFile>(token, `/organisation/schools/${school}/pupils/${id}`, signal);

// the alerts, and the notifications of this phone
export type Alert = {id: string; school: {id: string; name: string}; urgent: boolean; title: string; body: string; since: string; settled_on: string | null; new: boolean; opens: 'counts' | 'money'};
export type Alerts = {checked_at: string | null; open: Alert[]; settled: Alert[]; unseen: number};
const act = async (token: string, method: 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown): Promise<void> => {
  const r = await fetch(`${API}/organisation${path}`, {method, headers: auth(token), body: body ? JSON.stringify(body) : undefined});
  if (!r.ok) await answer(r);
};
export const organisationAlerts = (token: string, signal?: AbortSignal) => read<Alerts>(token, '/organisation/alerts', signal);
export const alertsSeen = (token: string) => act(token, 'POST', '/alerts/seen');
export const phoneConfig = (token: string, signal?: AbortSignal) => read<BellConfig>(token, '/organisation/push', signal);
export const keepPhone = (token: string, phone: string) => act(token, 'PUT', '/push', {token: phone});
export const silencePhone = (token: string) => act(token, 'DELETE', '/push');
