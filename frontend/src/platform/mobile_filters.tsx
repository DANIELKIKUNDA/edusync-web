// Filtres de liste, un seul modèle pour toute l'application (propriétaire, 30/11/2026 : « des choses qui se font même aux
// USA… des filtres très professionnels sur mobile »). Patterns Baymard / Material 3 / Apple HIG :
// * ordinateur : les champs restent en ligne, les filtres actifs s'affichent en étiquettes qu'on retire d'un clic ;
// * téléphone : un bouton « Filtres (n) » ouvre un panneau qui monte du bas (les mêmes champs), pied « Tout effacer » /
//   « Voir N résultats », étiquettes défilantes sous la recherche — la liste n'est jamais poussée hors de l'écran.
import React, {useEffect, useState} from 'react';
import {NavGlyph} from './nav_icons';
import './mobile_filters.css';

export type FilterChip = {label: string; onClear: () => void};

function usePhone(): boolean {
  const q = '(max-width: 760px)';
  const [phone, setPhone] = useState(() => typeof window !== 'undefined' && !!window.matchMedia?.(q).matches);
  useEffect(() => {
    const m = window.matchMedia?.(q); if (!m) return;
    const f = () => setPhone(m.matches); m.addEventListener?.('change', f); return () => m.removeEventListener?.('change', f);
  }, []);
  return phone;
}

export function MobileFilters({title = 'Filtrer', chips, onClearAll, resultLabel, children, inlineClassName}: {
  title?: string; chips: FilterChip[]; onClearAll: () => void; resultLabel?: string; children: React.ReactNode; inlineClassName?: string}) {
  const phone = usePhone();
  const [open, setOpen] = useState(false);
  useEffect(() => { if (!open) return; const k = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k); }, [open]);
  const chipRow = chips.length > 0 && <div className="mf-chips" aria-label="Filtres actifs">
    {chips.map(c => <button type="button" key={c.label} onClick={c.onClear} aria-label={`Retirer le filtre ${c.label}`}>{c.label}<span aria-hidden="true">×</span></button>)}
    <button type="button" className="mf-clear" onClick={onClearAll}>Tout effacer</button></div>;
  if (!phone) return <>{inlineClassName ? <div className={inlineClassName}>{children}</div> : children}{chipRow}</>;
  return <>
    <div className="mf-bar">
      <button type="button" className={`mf-btn${chips.length ? ' on' : ''}`} onClick={() => setOpen(true)} aria-haspopup="dialog">
        <NavGlyph g="sliders" size={17}/>Filtres{chips.length ? <i>{chips.length}</i> : null}</button>
      {chipRow}
    </div>
    {open && <div className="mf-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setOpen(false); }}>
      <div className="mf-sheet" role="dialog" aria-modal="true" aria-label={title}>
        <div className="mf-handle" aria-hidden="true"/>
        <header><h4>{title}</h4><button type="button" onClick={() => setOpen(false)} aria-label="Fermer"><NavGlyph g="close" size={20}/></button></header>
        <div className="mf-body">{children}</div>
        <footer><button type="button" className="mf-ghost" onClick={onClearAll}>Tout effacer</button>
          <button type="button" className="mf-primary" onClick={() => setOpen(false)}>{resultLabel || 'Voir les résultats'}</button></footer>
      </div>
    </div>}
  </>;
}
