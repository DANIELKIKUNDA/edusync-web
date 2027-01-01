import React, {useEffect, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {NavGlyph} from './platform/nav_icons';
import {canOpenAnswerScreen, markLearned, openAnswerScreen, quoted, type Lesson} from './questions';
import './questions.css';

/* « Un vrai enseignant » (owner, 2026-12-31): the lesson is done on the real screen. The button named by the step lights up, the
   person touches it, the next step comes. Nothing is ever touched in their place. */
const EVENT = 'edusync:lesson', LOOK_MS = 300, AFTER_TOUCH_MS = 250, SETTLE_MS = 2000;
/** The step that writes for good: the person is told it is their real school. */
const WRITES = /confirmez|enregistrez|envoyez|«\s(Préparer l’année|Créer l|Enregistrer|Valider|Importer définitivement)/;
export const startLesson = (lesson: Lesson) => window.dispatchEvent(new CustomEvent<Lesson>(EVENT, {detail: lesson}));

const plain = (s: string) => s.replace(/\s+/g, ' ').trim();
const visible = (e: HTMLElement) => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
/** Under a menu or a window: seen by nobody. Out of the screen, or under the lesson itself, it can still be brought into view. */
function covered(e: HTMLElement): boolean {
  const r = e.getBoundingClientRect(), at = document.elementFromPoint?.(r.left + r.width / 2, r.top + r.height / 2);
  return !!at && !e.contains(at) && !at.contains(e) && !at.closest('.qa-coach, .es-top, .es-bottom');
}
/** A button by the name written on it; a badge or a count may follow the name. */
function named(name: string): HTMLElement | null {
  const all = Array.from(document.querySelectorAll<HTMLElement>('button, a, [role=tab], summary')).filter(e => !e.closest('.qa-coach') && visible(e) && !covered(e));
  const says = (e: HTMLElement) => [e.getAttribute('aria-label') ?? '', e.textContent ?? '', e.querySelector('b')?.textContent ?? '', e.firstChild?.textContent ?? ''].map(t => plain(t).replace(/^\+\s*/, ''));
  return all.find(e => says(e).includes(name)) ?? all.find(e => says(e).some(t => t.startsWith(name) && /^\s*[\d:(·—]/.test(t.slice(name.length)))) ?? null;
}
type Target = {element: HTMLElement; last: boolean; menu: boolean};
function target(step: string, first: boolean): Target | null {
  const names = quoted(step);
  for (let i = names.length - 1; i >= 0; i--) { const element = named(names[i]); if (element) return {element, last: i === names.length - 1, menu: false}; }
  const menu = first && names.length ? named('Tous les modules') : null;      // on a phone, a module may be only in the menu
  return menu && {element: menu, last: false, menu: true};
}

export function LessonCoach({person, modules, onOpen, onRunning}: {person: string; modules: string[]; onOpen: (module: string) => void; onRunning?: (running: boolean) => void}) {
  const [lesson, setLesson] = useState<Lesson | null>(null), [at, setAt] = useState(0), [done, setDone] = useState(false);
  const [box, setBox] = useState<{top: number; left: number; width: number; height: number; menu: boolean} | null>(null);
  const found = useRef<Target | null>(null);
  useEffect(() => {
    const start = (e: Event) => { setLesson((e as CustomEvent<Lesson>).detail); setAt(0); setDone(false); };
    window.addEventListener(EVENT, start); return () => window.removeEventListener(EVENT, start);
  }, []);
  const running = !!lesson, tell = useRef(onRunning); tell.current = onRunning;
  useEffect(() => { tell.current?.(running); }, [running]);
  const steps = lesson?.steps ?? [], step = steps[at] ?? '';
  useEffect(() => {
    if (!lesson || done) { found.current = null; setBox(null); return; }
    let since = 0;
    const look = () => {
      const t = target(step, at === 0);
      if (t && t.element !== found.current?.element) since = Date.now();
      if (t && Date.now() - since < SETTLE_MS) {      // a screen that opens goes back to its top; later, the person scrolls as they like
        const r = t.element.getBoundingClientRect();
        if (r.top < 0 || r.bottom > window.innerHeight || r.left < 0 || r.right > window.innerWidth) t.element.scrollIntoView?.({block: 'center', inline: 'center'});      // tabs slide sideways on a phone
      }
      found.current = t;
      const r = t?.element.getBoundingClientRect();
      setBox(old => !t || !r ? null : old && old.top === r.top && old.left === r.left && old.width === r.width && old.height === r.height && old.menu === t.menu ? old
        : {top: r.top, left: r.left, width: r.width, height: r.height, menu: t.menu});
    };
    let timer = 0;
    const touched = (e: Event) => {
      const t = found.current;
      if (!t?.last || !(e.target instanceof Node) || !t.element.contains(e.target)) return;
      if (at < steps.length - 1) timer = window.setTimeout(() => setAt(at + 1), AFTER_TOUCH_MS);
    };
    look();
    const every = window.setInterval(look, LOOK_MS);
    window.addEventListener('scroll', look, true); document.addEventListener('click', touched, true);
    return () => { window.clearInterval(every); window.clearTimeout(timer); window.removeEventListener('scroll', look, true); document.removeEventListener('click', touched, true); };
  }, [lesson, at, done, step, steps.length]);
  if (!lesson) return null;

  const close = () => setLesson(null);
  const finish = () => { markLearned(person, lesson.title); setDone(true); };
  const above = !!box && box.top + box.height / 2 > window.innerHeight / 2;
  return createPortal(<div className="qa-window qa-coach">
    {box && <span className="qa-light" aria-hidden="true" style={{top: box.top - 5, left: box.left - 5, width: box.width + 10, height: box.height + 10}}/>}
    <section className={`qa-teacher${above ? ' qa-above' : ''}`} role="region" aria-label={`Leçon : ${lesson.title}`} aria-live="polite">
      <div className="qa-teacher-top"><span><b>{lesson.title}</b>{!done && <small>Étape {at + 1} sur {steps.length}</small>}</span><button type="button" className="es-icon-btn" aria-label="Arrêter la leçon" title="Arrêter la leçon" onClick={close}><NavGlyph g="close" size={20}/></button></div>
      {done ? <><p>Bravo, vous connaissez ce geste. Vous pouvez refaire la leçon quand vous voulez.</p><div className="qa-acts"><button type="button" className="es-btn es-btn-primary" onClick={close}>Terminer</button></div></> : <>
        <p>{step}</p>
        {box && <p className="qa-note">{box.menu ? 'Touchez d’abord le menu, en haut à gauche.' : 'Touchez le bouton entouré.'}</p>}
        {WRITES.test(step) && <p className="qa-note">C’est votre vrai écran : terminez seulement si c’est une vraie opération.</p>}
        <div className="qa-acts">
          {at > 0 ? <button type="button" className="es-btn es-btn-ghost" onClick={() => setAt(at - 1)}>Étape d’avant</button>
            : canOpenAnswerScreen(lesson.screen, modules) && <button type="button" className="es-btn es-btn-ghost" onClick={() => { openAnswerScreen(lesson.screen, onOpen); setAt(Math.min(1, steps.length - 1)); }}>Ouvrir pour moi</button>}
          {at < steps.length - 1 ? <button type="button" className="es-btn es-btn-primary" onClick={() => setAt(at + 1)}>Étape suivante</button>
            : <button type="button" className="es-btn es-btn-primary" onClick={finish}>J’ai compris</button>}</div></>}
    </section></div>, document.body);
}
