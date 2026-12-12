import React, {useEffect, useState} from 'react';
import {getMyClasses, getStanding, getStandingClasses, type MyClass, type Standing} from './api';
import {Modal} from './platform/account';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import './visibility_policy.css';

/* « Paiements de ma classe » (owner, 2026-12-12: « si l'école lui permet, il doit chaque jour savoir combien d'élèves sont en
   ordre dans sa classe »). Shown only when the school opened it to this person; cut by the server to the level opened
   (1 who is in order · 2 + months late · 3 + amounts). Read only, never a payment. */
type Item = {class_id: string; label: string; section_label: string; level: number};

export function ClassStandingCard({token}: {token: string}) {
  const [items, setItems] = useState<Item[] | null>(null);
  const [first, setFirst] = useState<Record<string, Standing | null>>({});
  const [open, setOpen] = useState<Item | null>(null); const [all, setAll] = useState(false);
  useEffect(() => { getStandingClasses(token).then(r => setItems(r.items)).catch(() => setItems([])); }, [token]);
  useEffect(() => { for (const it of (items ?? []).slice(0, 4)) getStanding(token, it.class_id).then(s => setFirst(x => ({...x, [it.class_id]: s}))).catch(() => undefined); }, [items, token]);
  if (!items?.length) return null;
  return <section className="cs-pay" aria-label="Paiements de mes classes">
    <h3><NavGlyph g="checkCircle" size={18}/>{items.length === 1 ? `Paiements · ${items[0].label}` : 'Paiements de mes classes'}</h3>
    <ul>{(all ? items : items.slice(0, 6)).map(it => { const d = first[it.class_id]?.data; const c = d?.counts;
      return <li key={it.class_id}><button type="button" onClick={() => setOpen(it)}>
        <span><b>{it.label}</b><small>{d ? d.title : it.section_label}</small></span>
        {c ? <span className="cs-pay-n"><b>{c.in_order}</b>/{c.students}<small>en ordre</small></span> : <span className="cs-pay-n">…</span>}
        <i className="cs-pay-bar"><em style={{width: c && c.students ? `${c.in_order / c.students * 100}%` : '0%'}}/></i>
      </button></li>; })}</ul>
    {items.length > 6 && <button type="button" className="pcd-follow" onClick={() => setAll(x => !x)}>{all ? 'Voir moins' : `Voir toutes les classes (${items.length})`}</button>}
    {open && <StandingSheet token={token} item={open} onClose={() => setOpen(null)}/>}
  </section>;
}

function StandingSheet({token, item, onClose}: {token: string; item: Item; onClose: () => void}) {
  const [s, setS] = useState<Standing | null>(null); const [error, setError] = useState(''); const [column, setColumn] = useState<string | undefined>();
  useEffect(() => { getStanding(token, item.class_id, column).then(setS).catch(e => setError(friendlyError(e))); }, [token, item.class_id, column]);
  const d = s?.data;
  return <Modal title={`Paiements · ${item.label}`} subtitle={d?.title} onClose={onClose}>
    <div className="cs-pay-sheet">
      {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
      {s && s.fees.length > 0 && <label className="cs-pay-pick"><span>Frais et mois</span>
        <select value={d?.column ?? ''} onChange={e => setColumn(e.target.value)}>
          {s.fees.map(f => <optgroup key={f.key} label={f.label}>{f.periods.map(p => <option key={p.key} value={p.key}>{f.label} — {p.label}</option>)}</optgroup>)}
        </select></label>}
      {d && <>
        <p className="cs-pay-sum"><b>{d.counts.in_order}</b> élève{d.counts.in_order > 1 ? 's' : ''} sur {d.counts.students} en ordre
          {d.remaining && d.currency ? <> · reste {Number(d.remaining).toLocaleString('fr-FR')} {d.currency === 'USD' ? '$' : 'FC'}</> : null}</p>
        <ul className="cs-pay-rows">{d.rows.map(r => <li key={r.student_id} className={r.in_order ? 'ok' : 'no'}>
          <span>{r.student_name}</span>
          <small>{r.in_order ? 'En ordre' : r.late ? `${r.late} mois de retard` : 'Pas en ordre'}{r.remaining && !r.in_order ? ` · ${Number(r.remaining).toLocaleString('fr-FR')}` : ''}</small>
        </li>)}</ul>
        {s!.level === 1 && <p className="vp-foot">Votre école montre seulement qui est en ordre.</p>}
      </>}
      {s && !d && <p className="vp-foot">Aucun frais n’est encore généré pour cette classe.</p>}
    </div>
  </Modal>;
}

/* « Ma classe » (owner, 2026-12-12: « dans ma classe j'ai 49 élèves, filles autant, garçons autant, abandons ») — the
   titular's classes, counted like « Effectifs ». Shown to every titular, whatever the school's payment policy. */
export function MyClassCard({token}: {token: string}) {
  const [items, setItems] = useState<MyClass[] | null>(null);
  useEffect(() => { getMyClasses(token).then(r => setItems(r.items)).catch(() => setItems([])); }, [token]);
  if (!items?.length) return null;
  return <section className="cs-pay my-class" aria-label="Ma classe">
    <h3><NavGlyph g="users" size={18}/>{items.length === 1 ? `Ma classe · ${items[0].label}` : 'Mes classes'}</h3>
    <ul>{items.map(c => <li key={c.class_id} className="my-class-row">
      {items.length > 1 && <b className="my-class-label">{c.label}</b>}
      <div className="my-class-figs">
        <span className="mc-all"><i><NavGlyph g="users" size={18}/></i><b>{c.active}</b><small>élèves</small></span>
        <span className="mc-f"><i><NavGlyph g="female" size={18}/></i><b>{c.active_f}</b><small>filles</small></span>
        <span className="mc-m"><i><NavGlyph g="male" size={18}/></i><b>{c.active_m}</b><small>garçons</small></span>
        <span className={`mc-out ${c.abandoned ? 'warn' : ''}`}><i><NavGlyph g="userMinus" size={18}/></i><b>{c.abandoned}</b><small>abandon{c.abandoned > 1 ? 's' : ''}</small></span>
      </div>
      {(c.transferred > 0 || c.arrived_this_month > 0) && <small className="my-class-more">
        {c.arrived_this_month > 0 ? `${c.arrived_this_month} arrivé${c.arrived_this_month > 1 ? 's' : ''} ce mois` : ''}
        {c.arrived_this_month > 0 && c.transferred > 0 ? ' · ' : ''}{c.transferred > 0 ? `${c.transferred} transféré${c.transferred > 1 ? 's' : ''}` : ''}</small>}
    </li>)}</ul>
  </section>;
}
