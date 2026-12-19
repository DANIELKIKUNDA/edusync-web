// One window for every record — agent, pupil, family (owner, 2026-12-19: « elle s'affiche en se cachant en haut […] ça doit
// s'afficher au centre de l'écran »). Drawn at the top of the application, never inside an animated page; full screen on a
// phone; the phone's back button (mobile_back: .drawerBackdrop), Escape and a click beside it close it.
import React, {useEffect, useRef} from 'react';
import {createPortal} from 'react-dom';
import {NavGlyph} from './nav_icons';
import './record_window.css';

export type RecordTab = {id: string; label: string};
type Props = {title: string; avatar: React.ReactNode; badge?: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; tabs?: RecordTab[]; tab?: string; onTab?: (id: string) => void;
  onClose: () => void; children: React.ReactNode; layer?: React.ReactNode};
const DIALOGS = '[role=dialog][aria-modal=true],[role=alertdialog],.modalBackdrop,.nestedModal';

/** `layer`: the dialogs opened from the record (edit, change of class); they appear above it and keep their own Escape key. */
export function RecordWindow({title, avatar, badge, subtitle, actions, tabs, tab, onTab, onClose, children, layer}: Props) {
  const card = useRef<HTMLDivElement>(null); const close = useRef(onClose); close.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null; const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden'; card.current?.focus();
    const key = (e: KeyboardEvent) => {
      const el = card.current; if (!el || [...document.querySelectorAll(DIALOGS)].some(x => x !== el)) return;
      if (e.key === 'Escape') { const menu = el.querySelector<HTMLDetailsElement>('.rw-more[open]'); if (menu) { menu.open = false; menu.querySelector('summary')?.focus(); } else close.current(); return; }
      if (e.key !== 'Tab') return;
      const all = [...el.querySelectorAll<HTMLElement>('button:not([disabled]),input:not([disabled]),select:not([disabled]),summary,a[href]')]; if (!all.length) return;
      const at = document.activeElement;
      if (e.shiftKey && (at === all[0] || at === el)) { e.preventDefault(); all[all.length - 1].focus(); } else if (!e.shiftKey && at === all[all.length - 1]) { e.preventDefault(); all[0].focus(); }
    };
    document.addEventListener('keydown', key, true);
    return () => { document.removeEventListener('keydown', key, true); document.body.style.overflow = overflow; before?.focus?.(); };
  }, []);
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => { if (body.current) body.current.scrollTop = 0; }, [tab, title]);
  return createPortal(<><div className="drawerBackdrop rw-backdrop" onMouseDown={e => { if (e.currentTarget === e.target) onClose(); }}>
    <div className="rw-card" role="dialog" aria-modal="true" aria-label={`Fiche de ${title}`} tabIndex={-1} ref={card} onMouseDown={e => { const menu = card.current?.querySelector<HTMLDetailsElement>('.rw-more[open]'); if (menu && !menu.contains(e.target as Node)) menu.open = false; }}>
      <div className="rw-head"><span className="rw-avatar" aria-hidden="true">{avatar}</span><div className="rw-id"><h2>{title}</h2><p>{badge}{subtitle}</p></div>
        <button type="button" className="rw-x" aria-label="Fermer" onClick={onClose}><NavGlyph g="close" size={20}/></button></div>
      {actions && <div className="rw-actions">{actions}</div>}
      {tabs && tabs.length > 1 && <div className="rw-tabs" role="tablist" aria-label="Parties de la fiche">{tabs.map(t => <button type="button" role="tab" key={t.id} aria-selected={tab === t.id} onClick={() => onTab?.(t.id)}>{t.label}</button>)}</div>}
      <div className="rw-body" ref={body}>{children}</div>
    </div></div>{layer}</>, document.querySelector('.es-shell') ?? document.body);
}

export type RecordMenuItem = {label: string; hint: string; danger?: boolean; onClick: () => void};
/** Actions that change the life of the record, each explained in a few words, away from the everyday buttons. */
export function RecordMenu({label, items}: {label: string; items: RecordMenuItem[]}) {
  const box = useRef<HTMLDetailsElement>(null);
  return <details className="rw-more" ref={box}><summary>{label}<NavGlyph g="chevronDown" size={15}/></summary>
    <div>{items.map(i => <button type="button" key={i.label} className={i.danger ? 'dangerText' : ''} onClick={() => { if (box.current) box.current.open = false; i.onClick(); }}><b>{i.label}</b><small>{i.hint}</small></button>)}</div></details>;
}
