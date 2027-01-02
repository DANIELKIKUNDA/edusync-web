import React, {useEffect, useState, type ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {Modal} from './platform/account';
import {NavGlyph} from './platform/nav_icons';
import './questions.css';

/* One way in, on every screen (owner, 2027-01-01): a floating button, like the assistants people already know. It covers nothing one
   needs: it sits above the menu; on a phone, a screen with its own action bar (« Encaisser 45 000 FC ») sends it to the top bar, where it
   hides no amount; it leaves while one writes or learns. */
const LOOK_MS = 700, GAP = 12, TYPING = 'input:not([type=checkbox]):not([type=radio]):not([type=button]), textarea, select';
/** What the screen keeps at its bottom: how high it goes, and whether it is more than the menu (« Encaisser », « Enregistrer »…). */
function bottomTaken(): {up: number; acting: boolean} {
  const tall = window.innerHeight, x = window.innerWidth - 44;
  let top = tall, acting = false;
  for (let y = tall - 6; y > Math.max(tall / 2, top - 40); y -= 16) {
    for (const e of document.elementsFromPoint?.(x, y) ?? []) {
      const style = getComputedStyle(e);
      if ((style.position !== 'fixed' && style.position !== 'sticky') || style.bottom === 'auto' || e.closest('.qa-window')) continue;
      const r = e.getBoundingClientRect();
      if (r.height < tall / 2) { top = Math.min(top, r.top); acting ||= !e.closest('.es-bottom'); }
    }
  }
  return {up: tall - top, acting};
}
type Floating = {open: boolean; onOpen: (open: boolean) => void; hidden?: boolean; subtitle: string; children: ReactNode};
export function FloatingQuestion({open, onOpen, hidden = false, subtitle, children}: Floating) {
  const [typing, setTyping] = useState(false), [up, setUp] = useState(0), [aside, setAside] = useState(false), [small, setSmall] = useState(false);
  useEffect(() => {
    const look = () => { if (document.hidden) return; const phone = window.innerWidth < 768, taken = bottomTaken(); setUp(taken.up); setAside(phone && taken.acting); setSmall(window.scrollY > 40); setTyping(phone && !!document.activeElement?.matches(TYPING)); };
    look();
    const every = window.setInterval(look, LOOK_MS);
    window.addEventListener('scroll', look, {passive: true}); document.addEventListener('focusin', look); document.addEventListener('focusout', look);
    return () => { window.clearInterval(every); window.removeEventListener('scroll', look); document.removeEventListener('focusin', look); document.removeEventListener('focusout', look); };
  }, []);
  const shown = !open && !hidden && !typing, say = {'aria-label': 'Poser une question', title: 'Poser une question', 'aria-haspopup': 'dialog' as const, onClick: () => onOpen(true)};
  return <>{shown && aside && <button type="button" className="es-icon-btn qa-open" {...say}><NavGlyph g="sparkles" size={20}/></button>}{createPortal(<div className="qa-window">
    {shown && !aside && <button type="button" className={`qa-fab${small ? ' qa-small' : ''}`} style={{bottom: up + GAP}} {...say}><NavGlyph g="sparkles" size={24}/><span aria-hidden="true">Demander</span></button>}
    {open && <Modal title="Demandez à EduSync" subtitle={subtitle} onClose={() => onOpen(false)} wide>{children}</Modal>}</div>, document.body)}</>;
}
