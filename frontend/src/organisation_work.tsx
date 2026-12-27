import React, {useState} from 'react';
import {Card, OpenSchool, PrintPaper, some, Tiles, useFigures, Waiting} from './organisation_figures';
import {NavGlyph} from './platform/nav_icons';
import {organisationWork, reportPaper, workPaper, type OrganisationWork, type WorkLine, type WorkTask} from './platform/organisations_api';

/* What each school still has to finish in EduSync, and how many of its pupils are in danger. Counted, never named here. */
const n = (v: number) => new Intl.NumberFormat('fr-FR').format(v);
const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('fr-FR', {day: 'numeric', month: 'long'});
const used = (iso: string | null) => iso ? `Dernière utilisation : le ${day(iso)}` : 'Personne n’a encore ouvert EduSync ici';

function Task({t}: {t: WorkTask}) {
  return <li><span className="of-top"><b>{t.label}</b><strong>{t.left ? `${n(t.done)} sur ${n(t.total)}` : 'Fini'}</strong></span><span className="of-one" aria-hidden="true"><i style={{width: `${t.share}%`}}/></span></li>;
}

function School({x, onSchool}: {x: WorkLine; onSchool: OpenSchool}) {
  const [open, setOpen] = useState(false);
  return <li className="of-line"><button type="button" aria-expanded={open} onClick={() => setOpen(!open)}><span><span className="of-top"><b>{x.name}</b><strong>{x.to_finish ? n(x.to_finish) : ''}</strong></span>
    <small className={x.to_finish ? '' : 'ow-done'}>{x.to_finish ? `${x.to_finish > 1 ? 'travaux' : 'travail'} à finir` : 'Tout est fini'}</small><small>{used(x.last_use)}</small></span><NavGlyph g={open ? 'minus' : 'plus'} size={16}/></button>
    {open && <div className="ow-open"><ul className="ow-tasks">{x.tasks.map(t => <Task key={t.code} t={t}/>)}</ul><button type="button" className="sc-btn of-wide" onClick={() => onSchool(x.id)}><NavGlyph g="eye" size={16}/>Ouvrir l’école</button></div>}</li>;
}

export function OrganisationWorkPage({token, onSchool}: {token: string; onSchool: OpenSchool}) {
  const {data: d, error, again} = useFigures<OrganisationWork>(s => organisationWork(token, s), 'work');
  if (!d) return <Waiting error={error} again={again}/>;
  const inDanger = d.by_school.filter(x => x.danger).sort((a, b) => b.danger!.both - a.danger!.both || a.name.localeCompare(b.name));
  return <div className="of-page">
    <div className="of-bar"><span>Au {day(d.on)}</span><PrintPaper load={() => workPaper(token)} title="Suivi des écoles"/></div>
    <Tiles items={[{icon: 'check', value: n(d.up_to_date), label: d.up_to_date > 1 ? 'Écoles à jour' : 'École à jour', note: `sur ${n(d.schools)}`},
      ...(d.danger ? [{icon: 'alert', value: n(d.danger.both), label: d.danger.both > 1 ? 'Élèves en danger' : 'Élève en danger', note: 'absences et échec', bad: d.danger.both > 0}] : [])]}/>
    <Card title="Rapport du mois" hint="Une feuille pour votre réunion : élèves, absences, travail des écoles et alertes."><ReportButton token={token}/></Card>
    {d.by_school.length > 0 && <Card title="Travail des écoles" hint="Touchez une école pour voir ce qui lui reste à finir."><ul className="of-lines">{d.by_school.map(x => <School key={x.id} x={x} onSchool={onSchool}/>)}</ul></Card>}
    {d.danger && <Card title="Élèves en danger" hint="Beaucoup d’absences et un échec à la dernière proclamation. Les jours renvoyés pour les frais ne comptent pas."><ul className="of-lines">{inDanger.map(x => <li key={x.id} className="of-line">
      <button type="button" onClick={() => onSchool(x.id)}><span><span className="of-top"><b>{x.name}</b><strong>{n(x.danger!.both)}</strong></span><small>{some(x.danger!.absent, 'élève')} avec des absences seulement · {some(x.danger!.failing, 'élève')} avec un échec seulement</small></span><NavGlyph g="eye" size={16}/></button></li>)}</ul></Card>}
    {d.missing.length > 0 && <Card title="Pas dans ce suivi"><ul className="of-watch">{d.missing.map(m => <li key={m.id} className="is-soft"><div><NavGlyph g="info" size={18}/><span><b>{m.name}</b><small>{m.why}.</small></span></div></li>)}</ul></Card>}
  </div>;
}
const ReportButton = ({token}: {token: string}) => <PrintPaper load={() => reportPaper(token)} title="Rapport du mois" label="Préparer le rapport"/>;

/** On the home: how many schools still have work, and the way in. */
export function WorkGlance({token, onOpen}: {token: string; onOpen: () => void}) {
  const {data: d} = useFigures<OrganisationWork>(s => organisationWork(token, s), 'work-glance');
  if (!d?.by_school.length) return null;
  const late = d.by_school.filter(x => x.to_finish).length;
  return <Card title="Suivi des écoles"><button type="button" className="of-glance" onClick={onOpen}><NavGlyph g="checkCircle" size={20}/><span><small>Travail dans EduSync</small>
    <b>{late ? `${some(late, 'école')} ${late > 1 ? 'ont' : 'a'} du travail à finir` : 'Toutes les écoles sont à jour'}</b></span><NavGlyph g="eye" size={16}/></button></Card>;
}
