import React, {useEffect, useId, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {askQuestion, questionExamples} from './api';
import {getConnectivity} from './platform/connectivity';
import {friendlyError, UserFacingError} from './platform/errors';
import {Modal} from './platform/account';
import {NavGlyph} from './platform/nav_icons';
import {canOpenAnswerScreen, openAnswerScreen, type Answer} from './questions';
import './questions.css';

const RESTORING_TRIES = 20, RESTORING_WAIT_MS = 500;
const restoring = (e: unknown) => e instanceof UserFacingError && e.code === 'SESSION_RESTORING';

/* « Posez votre question » (owner, 2026-12-30): the figure comes from the query of the screen, on the server. Without network
   there is no answer rather than an old one. */
type Props = {token: string; modules: string[]; onOpen: (module: string) => void};
export function QuestionBox({token, modules, onOpen}: Props) {
  const field = useId();
  const [text, setText] = useState(''), [asked, setAsked] = useState(''), [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null), [error, setError] = useState(''), [examples, setExamples] = useState<string[]>([]);
  const session = useRef(token); session.current = token;
  const turn = useRef(0), result = useRef<HTMLDivElement>(null);
  useEffect(() => { questionExamples(token).then(r => setExamples(r.items)).catch(() => {/* the box works without them */}); }, [token]);

  async function ask(question: string) {
    const q = question.trim();
    if (!q) return;
    const mine = ++turn.current;
    setText(q); setAsked(q); setBusy(true); setError(''); setAnswer(null);
    try {
      let got: Answer | null = null;
      // Asked while the session is still being taken back (the application has just been opened): it leaves as soon as it is ready.
      for (let i = 0; !got; i++) {
        try { got = await askQuestion(session.current, q); }
        catch (e) { if (!restoring(e) || i >= RESTORING_TRIES || mine !== turn.current) throw e; await new Promise(r => setTimeout(r, RESTORING_WAIT_MS)); }
      }
      if (mine === turn.current) setAnswer(got);
    } catch (e) {
      if (mine === turn.current) setError(getConnectivity().state === 'OFFLINE' ? 'Il faut Internet pour répondre : le chiffre est calculé à l’instant.' : friendlyError(e));
    } finally {
      if (mine === turn.current) setBusy(false);
    }
  }
  function clear() { turn.current++; setText(''); setAsked(''); setAnswer(null); setError(''); setBusy(false); }
  useEffect(() => { if (answer || error) result.current?.scrollIntoView?.({block: 'nearest', behavior: 'smooth'}); }, [answer, error]);

  const proposed = answer ? answer.proposed : asked ? [] : examples;
  const guide = !!answer?.understood && answer.rows.length > 0 && answer.rows.every(r => !r.detail && !r.value);
  const hidden = answer ? answer.total_rows - answer.rows.length : 0;
  return <section className="qa-box" aria-label="Posez votre question">
    <form onSubmit={e => { e.preventDefault(); (document.activeElement as HTMLElement | null)?.blur?.(); void ask(text); }}>
      <label htmlFor={field}><NavGlyph g="sparkles" size={18}/>Posez votre question</label>
      <div className="qa-line"><input id={field} type="text" enterKeyHint="search" autoComplete="off" maxLength={200} value={text} placeholder="Ex. : qui n’a pas payé septembre ?" onChange={e => setText(e.target.value)}/>
        <button type="submit" className="es-btn es-btn-primary" disabled={busy || !text.trim()}>{busy ? 'Je cherche…' : 'Demander'}</button></div>
    </form>
    <div ref={result} className="qa-result" aria-live="polite">
      {error && <p className="qa-error">{error}</p>}
      {answer && <article className={`qa-answer${answer.understood ? '' : ' qa-unsure'}`}>
        <p className="qa-asked">{asked}</p>
        <p className="qa-sentence">{answer.sentence}</p>
        {answer.figures.length > 0 && <dl className="qa-figures">{answer.figures.map(f => <div key={f.title}><dt>{f.title}</dt><dd>{f.value}</dd></div>)}</dl>}
        {guide ? <ol className="qa-steps">{answer.rows.map(r => <li key={r.title}>{r.title}</li>)}</ol>
          : answer.rows.length > 0 && <ul className="qa-rows">{answer.rows.map((r, i) => <li key={i}><span><b>{r.title}</b>{r.detail && <small>{r.detail}</small>}</span>{r.value && <em>{r.value}</em>}</li>)}</ul>}
        {hidden > 0 && <p className="qa-note">Et {hidden.toLocaleString('fr-FR')} de plus, dans l’écran complet.</p>}
        {answer.notes.map(n => <p className="qa-note" key={n}>{n}</p>)}
        <div className="qa-acts">{answer.screen && canOpenAnswerScreen(answer.screen, modules) && <button type="button" className="es-btn es-btn-primary" onClick={() => openAnswerScreen(answer.screen!, onOpen)}>
          <NavGlyph g="chevronRight" size={16}/>{answer.screen.label}</button>}
          <button type="button" className="es-btn es-btn-ghost" onClick={clear}>Autre question</button></div>
      </article>}
    </div>
    {proposed.length > 0 && <div className="qa-proposed" role="group" aria-label="Exemples de questions">{proposed.map(p => <button type="button" key={p} onClick={() => void ask(p)}>{p}</button>)}</div>}
  </section>;
}

/* The same box on every screen: one tap on the star of the top bar (owner, 2026-12-30). */
export function QuestionButton(props: Props) {
  const [open, setOpen] = useState(false);
  return <><button type="button" className="es-icon-btn qa-open" aria-label="Poser une question" title="Poser une question" aria-haspopup="dialog" onClick={() => setOpen(true)}><NavGlyph g="sparkles" size={20}/></button>
    {/* out of the top bar: its blur would hold a full-screen window inside it */}
    {open && createPortal(<div className="qa-window"><Modal title="Demandez à EduSync" subtitle="Un chiffre, un élève, un écran, ou comment faire" onClose={() => setOpen(false)} wide><QuestionBox {...props} onOpen={m => { setOpen(false); props.onOpen(m); }}/></Modal></div>, document.body)}</>;
}
