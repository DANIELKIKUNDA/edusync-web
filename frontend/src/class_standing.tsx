import React, {useEffect, useState} from 'react';
import {getConductWeek, getMyClasses, getMyGradesTodo, getStanding, type ConductWeek, type GradesTodo, getStandingClasses, type MyClass, type Standing} from './api';
import {Modal} from './platform/account';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {EmptyState, PageHeader, Skeleton} from './platform/ui';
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
  const shown = items ? (all ? items : items.slice(0, 6)) : [];
  // each class shown is read once (also those revealed by « Voir toutes »); a class without fees says so instead of « … »
  useEffect(() => { for (const it of shown) if (!(it.class_id in first)) getStanding(token, it.class_id).then(s => setFirst(x => ({...x, [it.class_id]: s}))).catch(() => setFirst(x => ({...x, [it.class_id]: null}))); }, [shown.length, token]);
  if (!items?.length) return null;
  return <section className="cs-pay" aria-label="Paiements de mes classes">
    <h3><NavGlyph g="checkCircle" size={18}/>{items.length === 1 ? `Paiements · ${items[0].label}` : 'Paiements de mes classes'}</h3>
    <ul>{shown.map(it => { const loaded = it.class_id in first; const d = first[it.class_id]?.data; const c = d?.counts;
      return <li key={it.class_id}><button type="button" onClick={() => setOpen(it)}>
        <span><b>{it.label}</b><small>{d ? d.title : loaded ? 'Aucun frais pour le moment' : it.section_label}</small></span>
        {c ? <span className="cs-pay-n"><b>{c.in_order}</b>/{c.students}<small>en ordre</small></span> : loaded ? <span className="cs-pay-n"><small>—</small></span> : <span className="cs-pay-n">…</span>}
        <i className="cs-pay-bar"><em style={{width: c && c.students ? `${c.in_order / c.students * 100}%` : '0%'}}/></i>
      </button></li>; })}</ul>
    {items.length > 6 && <button type="button" className="pcd-follow" onClick={() => setAll(x => !x)}>{all ? 'Voir moins' : `Voir toutes les classes (${items.length})`}</button>}
    {open && <StandingSheet token={token} item={open} onClose={() => setOpen(null)}/>}
  </section>;
}

/* « Paiements » (owner, 2026-12-25: « l'enseignant fera ses contrôles régulièrement, chaque fois qu'il faut renvoyer ») — one touch
   in the bottom bar: his class, the pupils not in order first. Only what the school opened to him. */
export function StandingPage({token}: {token: string}) {
  const [items, setItems] = useState<Item[] | null>(null); const [error, setError] = useState(''); const [picked, setPicked] = useState('');
  useEffect(() => { getStandingClasses(token).then(r => { setItems(r.items); setPicked(p => p || r.items[0]?.class_id || ''); }).catch(e => setError(friendlyError(e))); }, [token]);
  const item = items?.find(i => i.class_id === picked);
  return <div className="ui-page cs-page">
    <PageHeader title="Suivi des paiements" subtitle="Dans vos classes : qui a payé, qui n’a pas encore payé."/>
    {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
    {!items && !error && <Skeleton lines={6}/>}
    {items && !items.length && <EmptyState icon="checkCircle" title="Aucune classe ouverte pour vous" text="Votre école choisit qui voit les paiements (Paramètres › Qui voit quoi)."/>}
    {items && items.length > 1 && <label className="cs-pay-pick"><span>Classe</span><select aria-label="Classe" value={picked} onChange={e => setPicked(e.target.value)}>
      {items.map(i => <option key={i.class_id} value={i.class_id}>{i.label}</option>)}</select></label>}
    {item && <StandingBody key={item.class_id} token={token} item={item} filter/>}
  </div>;
}

function StandingSheet({token, item, onClose}: {token: string; item: Item; onClose: () => void}) {
  const [title, setTitle] = useState<string | undefined>();
  return <Modal title={`Paiements · ${item.label}`} subtitle={title} onClose={onClose}><StandingBody token={token} item={item} onTitle={setTitle}/></Modal>;
}

function StandingBody({token, item, filter = false, onTitle}: {token: string; item: Item; filter?: boolean; onTitle?: (t: string | undefined) => void}) {
  const [only, setOnly] = useState<'no' | 'ok' | 'all'>(filter ? 'no' : 'all');
  const [s, setS] = useState<Standing | null>(null); const [error, setError] = useState(''); const [column, setColumn] = useState<string | undefined>();
  useEffect(() => { getStanding(token, item.class_id, column).then(setS).catch(e => setError(friendlyError(e))); }, [token, item.class_id, column]);
  const d = s?.data;
  useEffect(() => onTitle?.(d?.title), [d?.title]);
  const rows = (d?.rows ?? []).filter(r => only === 'all' || r.in_order === (only === 'ok'));
  return <div className="cs-pay-sheet">
      {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
      {!s && !error && <Skeleton lines={6}/>}
      {s && s.fees.length > 0 && <label className="cs-pay-pick"><span>Frais et mois</span>
        <select value={d?.column ?? ''} onChange={e => setColumn(e.target.value)}>
          {s.fees.map(f => <optgroup key={f.key} label={f.label}>{f.periods.map(p => <option key={p.key} value={p.key}>{p.label === f.label || p.label.startsWith(f.label) ? p.label : `${f.label} · ${p.label}`}</option>)}</optgroup>)}
        </select></label>}
      {d && <>
        <p className="cs-pay-sum"><b>{d.counts.in_order}</b> élève{d.counts.in_order > 1 ? 's' : ''} sur {d.counts.students} en ordre
          {d.remaining && d.currency ? <> · reste {Number(d.remaining).toLocaleString('fr-FR')} {d.currency === 'USD' ? '$' : 'FC'}</> : null}</p>
        {filter && <div className="pg-chips" role="group" aria-label="Qui montrer">{([['no', `Pas en ordre (${d.counts.not_in_order})`], ['ok', `En ordre (${d.counts.in_order})`], ['all', 'Tous']] as const).map(([k, l]) =>
          <button key={k} type="button" aria-pressed={only === k} onClick={() => setOnly(k)}>{l}</button>)}</div>}
        {!rows.length && <p className="vp-foot">{only === 'no' ? 'Tous les élèves sont en ordre.' : 'Aucun élève en ordre pour ce frais.'}</p>}
        <ul className="cs-pay-rows">{rows.map(r => <li key={r.student_id} className={r.in_order ? 'ok' : 'no'}>
          <span>{r.student_name}</span>
          <small>{r.in_order ? 'En ordre' : r.late ? `${r.late} mois de retard` : 'Pas en ordre'}{r.remaining && !r.in_order ? ` · ${Number(r.remaining).toLocaleString('fr-FR')}` : ''}</small>
        </li>)}</ul>
        {s!.level === 1 && <p className="vp-foot">Votre école montre seulement qui est en ordre.</p>}
      </>}
      {s && !d && <p className="vp-foot">Aucun frais n’est encore généré pour cette classe.</p>}
    </div>;
}

/* « Ma classe » (owner, 2026-12-12: « dans ma classe j'ai 49 élèves, filles autant, garçons autant, abandons ») — the
   titular's classes, counted like « Effectifs ». Shown to every titular, whatever the school's payment policy. */
export function MyClassCard({token}: {token: string}) {
  const [items, setItems] = useState<MyClass[] | null>(null); const [all, setAll] = useState(false);
  useEffect(() => { getMyClasses(token).then(r => setItems(r.items)).catch(() => setItems([])); }, [token]);
  if (!items?.length) return null;
  return <section className="cs-pay my-class" aria-label="Ma classe">
    <h3><NavGlyph g="users" size={18}/>{items.length === 1 ? `Ma classe · ${items[0].label}` : 'Mes classes'}</h3>
    <ul>{(all ? items : items.slice(0, 3)).map(c => <li key={c.class_id} className="my-class-row">
      {items.length > 1 && <b className="my-class-label">{c.label}</b>}
      <div className="my-class-figs">
        <span className="mc-all"><i><NavGlyph g="users" size={18}/></i><b>{c.active}</b><small>élèves</small></span>
        <span className="mc-f"><i><NavGlyph g="female" size={18}/></i><b>{c.active_f}</b><small>filles</small></span>
        <span className="mc-m"><i><NavGlyph g="male" size={18}/></i><b>{c.active_m}</b><small>garçons</small></span>
        <span className={`mc-out ${c.abandoned ? 'warn' : ''}`}><i><NavGlyph g="userMinus" size={18}/></i><b>{c.abandoned}</b><small>abandon{c.abandoned > 1 ? 's' : ''}</small></span>
      </div>
      {(c.transferred > 0 || c.arrived_this_month > 0 || !!c.deceased) && <small className="my-class-more">
        {[c.arrived_this_month > 0 && `${c.arrived_this_month} arrivé${c.arrived_this_month > 1 ? 's' : ''} ce mois`, c.transferred > 0 && `${c.transferred} transféré${c.transferred > 1 ? 's' : ''}`,
          !!c.deceased && `${c.deceased} décès`].filter(Boolean).join(' · ')}</small>}
    </li>)}</ul>
    {items.length > 3 && <button type="button" className="pcd-follow" onClick={() => setAll(x => !x)}>{all ? 'Voir moins' : `Voir toutes mes classes (${items.length})`}</button>}
  </section>;
}

/* « Mes cours » (owner, 2026-12-12: « un enseignant qui n'est pas titulaire, son tableau est totalement différent » ; a préfet
   or a director who also teaches sees it too) — what is still to type in HIS courses for the period now open. */
export function MyCoursesCard({token, onOpen}: {token: string; onOpen: () => void}) {
  const [d, setD] = useState<GradesTodo | null>(null);
  useEffect(() => { getMyGradesTodo(token).then(setD).catch(() => setD(null)); }, [token]);
  if (!d?.teaches) return null;
  const total = d.items.reduce((n, i) => n + i.missing, 0);
  return <section className="cs-pay my-courses" aria-label="Mes cours">
    <h3><i className="mc-ico mc-all"><NavGlyph g="doc" size={18}/></i>Mes cours</h3>
    {total === 0 ? <p className="mc-done"><NavGlyph g="checkCircle" size={18}/>Toutes vos cotes de la période sont saisies.</p> : <>
      <p className="mc-sum"><b>{total}</b> cote{total > 1 ? 's' : ''} à saisir</p>
      <ul>{d.items.slice(0, 5).map(i => <li key={`${i.class_id}${i.course_code}${i.period}`}><button type="button" onClick={onOpen}>
        <span><b>{i.course_label}</b><small>{i.class_label} · {i.period}</small></span>
        <span className="cs-pay-n"><b>{i.missing}</b><small>à saisir</small></span></button></li>)}</ul>
      <button type="button" className="es-btn es-btn-primary mc-go" onClick={onOpen}>Saisir mes cotes</button></>}
  </section>;
}

/* The discipline director's week (owner, 2026-12-12) — facts of the last 7 days in his sections, the serious ones first. */
export function ConductWeekCard({token, onOpen}: {token: string; onOpen: () => void}) {
  const [d, setD] = useState<ConductWeek | null>(null);
  useEffect(() => { getConductWeek(token).then(setD).catch(() => setD(null)); }, [token]);
  if (!d?.manages) return null;
  return <section className="cs-pay conduct-week" aria-label="Conduite de la semaine">
    <h3><i className="mc-ico mc-out"><NavGlyph g="shield" size={18}/></i>Conduite · 7 derniers jours</h3>
    <div className="my-class-figs">
      <span className="mc-all"><i><NavGlyph g="alert" size={18}/></i><b>{d.facts ?? 0}</b><small>faits</small></span>
      <span className={`mc-out ${d.grave ? 'warn' : ''}`}><i><NavGlyph g="shield" size={18}/></i><b>{d.grave ?? 0}</b><small>graves</small></span>
      <span className="mc-m"><i><NavGlyph g="users" size={18}/></i><b>{d.pupils ?? 0}</b><small>élèves</small></span>
    </div>
    {(d.classes ?? []).length > 0 && <ul>{d.classes!.map(c => <li key={c.class_id}><button type="button" onClick={onOpen}>
      <span><b>{c.label}</b><small>{c.grave ? `${c.grave} grave${c.grave > 1 ? 's' : ''}` : 'aucun fait grave'}</small></span>
      <span className="cs-pay-n"><b>{c.facts}</b><small>faits</small></span></button></li>)}</ul>}
  </section>;
}
