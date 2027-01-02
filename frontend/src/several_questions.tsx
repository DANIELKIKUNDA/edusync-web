import React, {useEffect, useId, useRef, useState} from 'react';
import {previewPdf} from './document_io';
import {friendlyError, friendlyHttpMessage, UserFacingError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {FloatingQuestion} from './question_fab';
import {AnswerFigures, AnswerRows} from './question_parts';
import type {Answer} from './questions';
import './questions.css';

/* The question engine over several schools (owner, 02/01/2027): « combien d'écoles de Lubumbashi organisent la mécanique auto ? ». In the
   space of an organisation it reads the schools of the organisation, within its policy; on the platform, every school, never a pupil. */
const API = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';
const WHERE = {organisation: '/organisation/questions', platform: '/platform/questions/ask'} as const;
export type Several = keyof typeof WHERE;

async function call(token: string, path: string, question?: string): Promise<Response> {
  const r = await fetch(API + path, {method: question === undefined ? 'GET' : 'POST', body: question === undefined ? undefined : JSON.stringify({question}), headers: {Authorization: `Bearer ${token}`, 'Content-Type': 'application/json'}});
  if (r.ok) return r;
  const got = await r.json().catch(() => null);
  throw new UserFacingError(typeof got?.detail === 'string' && got.detail.length < 300 ? got.detail : friendlyHttpMessage(r.status));
}

export function SeveralQuestions({token, space}: {token: string; space: Several}) {
  const field = useId(), turn = useRef(0), result = useRef<HTMLDivElement>(null), path = WHERE[space];
  const [text, setText] = useState(''), [asked, setAsked] = useState(''), [answer, setAnswer] = useState<Answer | null>(null), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [loaded, setExamples] = useState<string[] | null>(null), [printing, setPrinting] = useState(false);
  useEffect(() => { let here = true; call(token, `${path}/examples`).then(r => r.json()).then(r => { if (here) setExamples(r.items); }).catch(() => { if (here) setExamples([]); /* the box works without them */ }); return () => { here = false; }; }, [token, path]);
  useEffect(() => { if (answer || error) result.current?.scrollIntoView?.({block: 'nearest', behavior: 'smooth'}); }, [answer, error]);

  async function ask(question: string) {
    const q = question.trim(), mine = ++turn.current;
    if (!q) return;
    setText(q); setAsked(q); setBusy(true); setError(''); setAnswer(null);
    try { const got = await (await call(token, path, q)).json() as Answer; if (mine === turn.current) { setAnswer(got); setText(''); } }
    catch (e) { if (mine === turn.current) setError(friendlyError(e)); } finally { if (mine === turn.current) setBusy(false); }
  }
  async function print() {
    setPrinting(true); setError('');
    try { previewPdf(await (await call(token, `${path}/print`, asked)).blob(), 'Réponse EduSync'); } catch (e) { setError(friendlyError(e)); } finally { setPrinting(false); }
  }
  const proposed = answer ? answer.proposed : loaded ?? [];
  return <section className="qa-box" aria-label="Posez votre question">
    <form onSubmit={e => { e.preventDefault(); (document.activeElement as HTMLElement | null)?.blur?.(); void ask(text); }}>
      <label htmlFor={field}><NavGlyph g="sparkles" size={18}/>Posez votre question</label>
      <div className="qa-line"><input id={field} type="text" enterKeyHint="search" autoComplete="off" maxLength={200} value={text} placeholder="Ex. : combien d’élèves ont moins de 10 ans ?" onChange={e => setText(e.target.value)}/>
        <button type="submit" className="es-btn es-btn-primary" disabled={busy || !text.trim()}>{busy ? 'Je cherche…' : 'Demander'}</button></div>
    </form>
    <div ref={result} className="qa-result" aria-live="polite">
      {error && <p className="qa-error">{error}</p>}
      {answer && <article className={`qa-answer${answer.understood ? '' : ' qa-unsure'}`}><p className="qa-asked">{asked}</p><p className="qa-sentence">{answer.sentence}</p>
        <AnswerFigures figures={answer.figures}/><AnswerRows rows={answer.rows}/>{answer.notes.map(n => <p className="qa-note" key={n}>{n}</p>)}
        <div className="qa-acts">{answer.understood && answer.rows.length > 0 && <button type="button" className="es-btn es-btn-primary" disabled={printing} onClick={() => void print()}><NavGlyph g="print" size={16}/>{printing ? 'Préparation…' : 'Imprimer la réponse'}</button>}
          <button type="button" className="es-btn es-btn-ghost" onClick={() => { turn.current++; setAnswer(null); setAsked(''); setError(''); }}>Nouvelle question</button></div></article>}
    </div>
    {!loaded && !answer && <div className="qa-proposed qa-waiting" aria-hidden="true"/>}
    {proposed.length > 0 && <div className={`qa-proposed${answer && !answer.understood ? ' qa-choice' : ''}`} role="group" aria-label={answer ? 'Pour continuer' : 'Exemples de questions'}>{proposed.map(p => <button type="button" key={p} disabled={busy} onClick={() => void ask(p)}>{p}</button>)}</div>}
  </section>;
}

export default function SeveralQuestionsButton(props: {token: string; space: Several}) {
  const [open, setOpen] = useState(false);
  return <FloatingQuestion open={open} onOpen={setOpen} subtitle={props.space === 'platform' ? 'Toutes les écoles, sans jamais un nom d’élève' : 'Vos écoles, vos élèves, vos options'}><SeveralQuestions {...props}/></FloatingQuestion>;
}
