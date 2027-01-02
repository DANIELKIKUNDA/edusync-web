import React, {useEffect, useId, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {answerNotRight, answerPaper, askQuestion, keepLessons, myLessons, questionExamples, recoveryDirectionReportPdf} from './api';
import {previewPdf} from './document_io';
import {LessonCoach, startLesson} from './lesson_coach';
import {getConnectivity, subscribeConnectivity} from './platform/connectivity';
import {friendlyError, UserFacingError} from './platform/errors';
import {FloatingQuestion} from './question_fab';
import {AnswerFigures, AnswerRows} from './question_parts';
import {NavGlyph} from './platform/nav_icons';
import {canOpenAnswerScreen, inMyWords, learned, openAnswerScreen, type Answer, type AnswerDocument, type Lesson, type MenuItem} from './questions';
import {DeviceSchoolReads} from './offline/school_reads';
import {answerKept, examplesKept} from './questions_kept';
import './questions.css';

const RESTORING_TRIES = 20, RESTORING_WAIT_MS = 500, REMEMBERED = 12;     // the server takes as many questions before
const restoring = (e: unknown) => e instanceof UserFacingError && e.code === 'SESSION_RESTORING';

/* « Posez votre question » (owner, 2026-12-30): the figure comes from the query of the screen, on the server. Without network
   (owner, 2027-01-01) the same question is answered from the copies of the screens kept on the device, with their date; what is not kept
   says that Internet is needed. « Comment… ? » is explained from the lessons kept on the device. */
type Props = {token: string; person: string; menu: MenuItem[]; onOpen: (module: string) => void; onLesson?: () => void};
export function QuestionBox({token, person, menu, onOpen, onLesson}: Props) {
  const modules = menu.map(m => m.key);
  const field = useId();
  const [text, setText] = useState(''), [asked, setAsked] = useState(''), [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null), [error, setError] = useState(''), [loaded, setExamples] = useState<string[] | null>(null);
  const examples = loaded ?? [];
  const [before, setBefore] = useState<string[]>([]), [lessons, setLessons] = useState<Lesson[] | null>(null), [file, setFile] = useState(''), [judged, setJudged] = useState('');
  const session = useRef(token); session.current = token;
  const turn = useRef(0), result = useRef<HTMLDivElement>(null);
  const [offline, setOffline] = useState(getConnectivity().state === 'OFFLINE');
  useEffect(() => subscribeConnectivity(s => setOffline(s.state === 'OFFLINE')), []);
  useEffect(() => {
    // Without network: what can still be answered, never a question that would be refused.
    const proposals = offline ? myLessons(token).then(p => p.figures ? examplesKept(p) : p.examples) : questionExamples(token).then(r => r.items);
    let here = true; proposals.then(r => { if (here) setExamples(r); }).catch(() => { if (here) setExamples(old => offline ? [] : old ?? []); /* the box works without them */ });
    return () => { here = false; };
  }, [token, offline]);

  async function ask(question: string) {
    const q = question.trim();
    if (!q) return;
    const mine = ++turn.current;
    setText(q); setAsked(q); setBusy(true); setError(''); setAnswer(null); setLessons(null); setFile(''); setJudged('');
    try {
      let got: Answer | null = null;
      // Asked while the session is still being taken back (the application has just been opened): it leaves as soon as it is ready.
      for (let i = 0; !got; i++) {
        try { got = await askQuestion(session.current, q, before); }
        catch (e) { if (!restoring(e) || i >= RESTORING_TRIES || mine !== turn.current) throw e; await new Promise(r => setTimeout(r, RESTORING_WAIT_MS)); }
      }
      const all = got.screen?.key === 'LESSONS' ? (await myLessons(session.current)).items : null;
      if (mine !== turn.current) return;
      setAnswer(got); setLessons(all); setText('');
      // « Et en 7e ? » needs what it goes on from. A question not understood changes nothing to it.
      if (got.understood) setBefore(old => got!.goes_on && old.length < REMEMBERED ? [...old, q] : [q]);
    } catch (e) {
      if (getConnectivity().state !== 'OFFLINE') { if (mine === turn.current) setError(friendlyError(e)); return; }
      const kept = await myLessons(session.current).catch(() => null);
      // A copy made by an older version has no words to read with: as if there were none.
      const got = kept?.figures ? await answerKept(kept, year => new DeviceSchoolReads(session.current, year), q, before).catch(() => null) : null;
      if (mine !== turn.current) return;
      if (kept && got) {
        setAnswer(got); setLessons(got.screen?.key === 'LESSONS' ? kept.items : null); setText('');
        if (got.understood) setBefore(old => got.goes_on && old.length < REMEMBERED ? [...old, q] : [q]);
      }
      else setError('Il faut Internet pour cette question : ce chiffre n’est pas gardé sur cet appareil.');
    } finally {
      if (mine === turn.current) setBusy(false);
    }
  }
  function clear() { turn.current++; setText(''); setAsked(''); setAnswer(null); setError(''); setBusy(false); setBefore([]); setLessons(null); setFile(''); }
  async function open(d: AnswerDocument) {
    setFile(d.currency); setError('');
    try { previewPdf(await recoveryDirectionReportPdf(session.current, {currency: d.currency, feeTypeId: d.fee_id ?? undefined, periodOrder: d.period_order ?? undefined}), 'Qui n’a pas payé'); }
    catch (e) { setError(friendlyError(e)); } finally { setFile(''); }
  }
  async function print() {
    setFile('PRINT'); setError('');
    try { previewPdf(await answerPaper(session.current, asked, answer?.goes_on ? before.slice(0, -1) : []), 'Réponse EduSync'); } catch (e) { setError(friendlyError(e)); } finally { setFile(''); }
  }
  async function notRight() {
    setJudged('Envoi…');
    try { await answerNotRight(session.current, asked); setJudged('Merci. L’équipe EduSync va regarder cette question, sans voir de nom.'); } catch (e) { setJudged(friendlyError(e)); }
  }
  const teach = (lesson: Lesson) => { onLesson?.(); startLesson({...lesson, steps: inMyWords(lesson.steps, lesson.screen, menu)}); };
  const known = lessons ? learned(person) : [];
  useEffect(() => { if (answer || error) result.current?.scrollIntoView?.({block: 'nearest', behavior: 'smooth'}); }, [answer, error]);

  const proposed = answer ? answer.proposed : asked && !(offline && error) ? [] : examples;
  const guide = !!answer?.lesson;
  const hidden = answer ? answer.total_rows - answer.rows.length : 0;
  return <section className="qa-box" aria-label="Posez votre question">
    <form onSubmit={e => { e.preventDefault(); (document.activeElement as HTMLElement | null)?.blur?.(); void ask(text); }}>
      <label htmlFor={field}><NavGlyph g="sparkles" size={18}/>Posez votre question</label>
      <div className="qa-line"><input id={field} type="text" enterKeyHint="search" autoComplete="off" maxLength={200} value={text} placeholder="Ex. : qui n’a pas payé septembre ?" onChange={e => setText(e.target.value)}/>
        <button type="submit" className="es-btn es-btn-primary" disabled={busy || !text.trim()}>{busy ? 'Je cherche…' : 'Demander'}</button></div>
    </form>
    <div ref={result} className="qa-result" aria-live="polite">
      {error && <p className={offline ? 'qa-note qa-offline' : 'qa-error'}>{error}</p>}
      {answer && <article className={`qa-answer${answer.understood ? '' : ' qa-unsure'}`}>
        <p className="qa-asked">{asked}{answer.goes_on && <small> · suite de votre question</small>}</p>
        <p className="qa-sentence">{answer.sentence}</p>
        <AnswerFigures figures={answer.figures}/>
        {guide ? <ol className="qa-steps">{(answer.screen ? inMyWords(answer.rows.map(r => r.title), answer.screen, menu) : answer.rows.map(r => r.title)).map(s => <li key={s}>{s}</li>)}</ol>
          : <AnswerRows rows={answer.rows}/>}
        {hidden > 0 && <p className="qa-note">Et {hidden.toLocaleString('fr-FR')} de plus, dans la liste complète.</p>}
        {answer.notes.map(n => <p className={/^(Sans|Avec) Internet/.test(n) ? 'qa-note qa-offline' : 'qa-note'} key={n}>{n}</p>)}
        {lessons && <><p className="qa-note">{lessons.filter(l => known.includes(l.title)).length} sur {lessons.length} déjà suivies sur cet appareil.</p>
          <ul className="qa-lessons">{lessons.map(l => <li key={l.title}><button type="button" onClick={() => teach(l)}><span><b>{l.title}</b><small>{l.steps.length} étapes</small></span><em>{known.includes(l.title) ? 'Refaire' : 'Commencer'}</em></button></li>)}</ul></>}
        <div className="qa-acts">{guide && answer.screen && <button type="button" className="es-btn es-btn-primary" onClick={() => teach({title: answer.sentence, steps: answer.rows.map(r => r.title), screen: answer.screen!})}><NavGlyph g="sparkles" size={16}/>Montrez-moi sur l’écran</button>}
          {(answer.documents ?? []).map(d => <button type="button" key={d.currency} className="es-btn" disabled={!!file} onClick={() => void open(d)}><NavGlyph g="download" size={16}/>{file === d.currency ? 'Préparation…' : d.label}</button>)}
          {answer.screen && canOpenAnswerScreen(answer.screen, modules) && <button type="button" className={`es-btn ${guide ? '' : 'es-btn-primary'}`} onClick={() => openAnswerScreen(answer.screen!, onOpen)}>
          <NavGlyph g="chevronRight" size={16}/>{answer.screen.label}</button>}
          {answer.understood && !answer.kept && !guide && !lessons && answer.rows.length > 0 && !(answer.documents ?? []).length && <button type="button" className="es-btn" disabled={!!file} onClick={() => void print()}><NavGlyph g="print" size={16}/>{file === 'PRINT' ? 'Préparation…' : 'Imprimer la liste'}</button>}
          <button type="button" className="es-btn es-btn-ghost" onClick={clear}>Nouvelle question</button></div>
        {answer.understood && !answer.kept && !guide && !lessons && (judged ? <p className="qa-note" role="status">{judged}</p> : <div className="qa-judge" role="group" aria-label="Cette réponse est-elle juste ?"><span>Cette réponse est-elle juste ?</span>
          <button type="button" className="es-btn" onClick={() => setJudged('Merci.')}>Oui</button><button type="button" className="es-btn" onClick={() => void notRight()}>Non</button></div>)}
      </article>}
    </div>
    {!loaded && !answer && !asked && <div className="qa-proposed qa-waiting" aria-hidden="true"/>}
    {proposed.length > 0 && <div className={`qa-proposed${answer && !answer.understood ? ' qa-choice' : ''}`} role="group" aria-label={answer?.understood ? 'Pour continuer' : answer ? 'Questions proposées' : 'Exemples de questions'}>{proposed.map(p => <button type="button" key={p} onClick={() => void ask(p)}>{p}</button>)}</div>}
  </section>;
}

/** The lessons are kept as soon as the button is there, and again each time the network comes back: a cashier cut off a moment later
 *  is still shown how to work, and so is a school that has no school year yet. */
function useKeptLessons(token: string) {
  const kept = useRef(false);
  const [offline, setOffline] = useState(getConnectivity().state === 'OFFLINE');
  useEffect(() => subscribeConnectivity(s => { if (s.state === 'OFFLINE') kept.current = false; setOffline(s.state === 'OFFLINE'); }), []);
  useEffect(() => {
    if (offline || kept.current) return;
    let here = true, tries = 0, later: number | undefined;
    // The application has just been opened: the session is still being taken back, so it is asked again until it is ready.
    const keep = () => void keepLessons(token).catch(() => false).then(fresh => {
      if (fresh) kept.current = true;
      else if (here && ++tries < RESTORING_TRIES) later = window.setTimeout(keep, RESTORING_WAIT_MS * tries);
    });
    keep();
    return () => { here = false; window.clearTimeout(later); };
  }, [token, offline]);
}
export function QuestionButton(props: Props) {
  useKeptLessons(props.token);
  const [open, setOpen] = useState(false), [learning, setLearning] = useState(false);
  return <><FloatingQuestion open={open} onOpen={setOpen} hidden={learning} subtitle="Un chiffre, un élève, un écran, ou comment faire">
    <QuestionBox {...props} onLesson={() => setOpen(false)} onOpen={m => { setOpen(false); props.onOpen(m); }}/></FloatingQuestion>
    {createPortal(<div className="qa-window"><LessonCoach person={props.person} modules={props.menu.map(m => m.key)} onOpen={props.onOpen} onRunning={setLearning}/></div>, document.body)}</>;
}
