import React, {useEffect, useState} from 'react';
import {getModelChange, listModelChanges, type ModelChange, type ModelChangeItem} from './api';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';

/* 13/12/2026 (propriétaire) — « Changements de bulletin » : ce que la direction a fait cette année quand le nouveau
   bulletin de l'État est arrivé (appliqué, annulé, en cours), et, d'un toucher, ce qui a changé cours par cours. */
const STATUS: Record<ModelChangeItem['status'], [string, string]> = {APPLIED: ['Appliqué', 'pc-ok'], CANCELLED: ['Annulé', 'pc-muted'], DRAFT: ['En cours', 'pc-warn']};
const day = (iso: string) => new Date(iso).toLocaleDateString('fr-FR', {day: 'numeric', month: 'long', year: 'numeric'});

export function ModelChangeHistory({token, nonce = 0}: {token: string; nonce?: number}) {
  const [items, setItems] = useState<ModelChangeItem[] | null>(null); const [error, setError] = useState('');
  const [open, setOpen] = useState<string | null>(null); const [detail, setDetail] = useState<Record<string, ModelChange | string>>({});
  useEffect(() => { listModelChanges(token).then(r => setItems(r.items)).catch(e => setError(friendlyError(e))); }, [token, nonce]);
  if (error) return <p className="pgb-warn">{error}</p>;
  if (!items || items.length === 0) return null;          // nothing changed this year: nothing to show
  const toggle = (id: string) => {
    setOpen(o => o === id ? null : id);
    if (!detail[id]) getModelChange(token, id).then(v => setDetail(d => ({...d, [id]: v}))).catch(e => setDetail(d => ({...d, [id]: friendlyError(e)})));
  };
  return <section className="pg-section pmh" aria-label="Changements de bulletin"><h3>Changements de bulletin ({items.length})</h3>
    <p className="pc-intro">Chaque fois que l’école a appliqué le nouveau bulletin de l’État à une classe, cette année.</p>
    <ul className="pmh-list">{items.map(it => { const [label, tone] = STATUS[it.status]; const d = detail[it.id];
      const n = Object.values(it.summary?.differences ?? {}).reduce((a, b) => a + b, 0);
      return <li key={it.id}>
        <button type="button" aria-expanded={open === it.id} onClick={() => toggle(it.id)}>
          <span><b>{it.label}</b><small>{day(it.decided_at ?? it.opened_at)}{it.status === 'APPLIED' ? ` · ${n} changement${n > 1 ? 's' : ''}${it.summary?.converted_marks ? ` · ${it.summary.converted_marks} cotes converties` : ''}` : ''}</small></span>
          <span className={`pc-chip ${tone}`}>{label}</span><NavGlyph g="chevronRight" size={16}/>
        </button>
        {open === it.id && (typeof d === 'string' ? <p className="pgb-warn">{d}</p>
          : !d ? <p className="pc-intro">Chargement…</p>
          : d.differences.length === 0 ? <p className="pc-intro">Aucune différence avec l’ancien bulletin.</p>
          : <ul className="pmc-diffs">{d.differences.map((x, k) => <li key={k}><em>{x.kind}</em> <b>{x.label}</b></li>)}</ul>)}
      </li>; })}</ul>
  </section>;
}
