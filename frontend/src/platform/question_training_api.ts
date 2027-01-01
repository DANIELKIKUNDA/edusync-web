import {friendlyHttpMessage, UserFacingError} from './errors';

const API = `${import.meta.env.VITE_API_BASE_URL ?? '/api/v1'}/platform/questions`;
export type HeardQuestion = {id: string; kind: 'UNCLEAR' | 'WRONG'; words: string; unknown: string[]; times: number; last_on: string};
export type TaughtSaying = {id: string; said: string; means: string; whole: boolean; taught_at: string; taught_by: string | null};
export type TrainingPage = {waiting: HeardQuestion[]; taught: TaughtSaying[]};
export type QuestionLesson = {said: string; means: string; whole: boolean};
export type Tried = {understood: boolean; question: string | null; unknown: string[]};

async function call<T>(token: string, path = '', body?: unknown, key?: string): Promise<T> {
  const r = await fetch(API + path, {method: body === undefined ? 'GET' : 'POST', body: body === undefined ? undefined : JSON.stringify(body),
    headers: {Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', ...(key ? {'Idempotency-Key': key} : {})}});
  const got = await r.json().catch(() => null);
  if (!r.ok) throw new UserFacingError(typeof got?.detail === 'string' && got.detail.length < 300 ? got.detail : friendlyHttpMessage(r.status));
  return got;
}
export const trainingPage = (token: string) => call<TrainingPage>(token);
export const tryLesson = (token: string, sentence: string, lesson: QuestionLesson) => call<Tried>(token, '/try', {...lesson, sentence});
export const teachLesson = (token: string, key: string, lesson: QuestionLesson, heardId: string) => call<{id: string}>(token, '/lessons', {...lesson, heard_id: heardId}, key);
export const withdrawLesson = (token: string, id: string) => call<unknown>(token, `/lessons/${id}/withdraw`, {}, crypto.randomUUID());
export const setAside = (token: string, id: string) => call<unknown>(token, `/${id}/set-aside`, {}, crypto.randomUUID());
