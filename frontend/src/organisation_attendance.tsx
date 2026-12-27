import React, {useState} from 'react';
import {Card, OpenSchool, PrintPaper, some, Tiles, useFigures, Waiting} from './organisation_figures';
import {NavGlyph} from './platform/nav_icons';
import {attendancePaper, organisationAttendance, schoolAttendance, type AttendanceSynthesis, type CallLine, type OrganisationAttendance, type SchoolAttendance} from './platform/organisations_api';

/* The calls of the schools, one month at a time. A call that nobody made is said, never taken for presences; no pupil is named. */
const n = (v: number) => new Intl.NumberFormat('fr-FR').format(v);
const percent = (v: number | null) => v === null ? '—' : `${n(v)} %`;
const monthName = (m: string) => new Date(`${m}-15T12:00:00`).toLocaleDateString('fr-FR', {month: 'long', year: 'numeric'});
const missed = (x: CallLine) => x.missing_calls > 0 ? `${some(x.missing_calls, 'appel')} pas fait${x.missing_calls > 1 ? 's' : ''} sur ${n(x.expected)}` : '';

function Line({x, onSchool}: {x: CallLine; onSchool?: OpenSchool}) {
  const [open, setOpen] = useState(false); const more = x.detail.length > 0 && !!onSchool;
  const body = <span><span className="of-top"><b>{x.label}</b>{x.calls > 0 && <strong>{percent(x.absence_rate)}</strong>}</span>
    {x.calls > 0 ? <small className={x.alarming ? 'of-bad' : ''}>{x.alarming && <NavGlyph g="alert" size={13}/>}{some(x.absent, 'absence')} · {some(x.late, 'retard')}</small> : <small>Aucun appel ce mois</small>}
    {x.unjustified > 0 && <small>{some(x.unjustified, 'jour')} d’absence sans motif</small>}{missed(x) && <small>{missed(x)}</small>}</span>;
  return <li className="of-line">
    {more ? <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{body}<NavGlyph g={open ? 'minus' : 'plus'} size={16}/></button>
      : onSchool ? <button type="button" onClick={() => onSchool(x.code)}>{body}<NavGlyph g="eye" size={16}/></button> : <div>{body}</div>}
    {more && open && <ul className="of-lines of-inner">{x.detail.map(d => <Line key={d.code} x={d} onSchool={onSchool}/>)}</ul>}
  </li>;
}

function PickMonth({d, onMonth}: {d: AttendanceSynthesis; onMonth: (m: string) => void}) {
  return d.months.length > 1 ? <label className="of-pick">Mois de <select value={d.month} onChange={e => onMonth(e.target.value)}>{d.months.map(m => <option key={m} value={m}>{monthName(m)}</option>)}</select></label>
    : <p className="sc-hint">Mois de {monthName(d.month)}</p>;
}

function Total({t}: {t: CallLine}) {
  return <Tiles items={[{icon: 'students', value: percent(t.absence_rate), label: 'Absences', note: 'sur 100 élèves appelés', bad: t.alarming}, {icon: 'clock', value: percent(t.late_rate), label: 'Retards', note: some(t.late, 'retard')},
    {icon: 'alert', value: n(t.unjustified), label: 'Sans motif', note: 'jours d’absence'}, {icon: 'check', value: n(t.calls), label: t.calls > 1 ? 'Appels faits' : 'Appel fait', note: `sur ${n(t.expected)}`}]}/>;
}

export function OrganisationAttendancePage({token, onSchool}: {token: string; onSchool: OpenSchool}) {
  const [month, setMonth] = useState('');
  const {data: d, error, again} = useFigures<OrganisationAttendance>(s => organisationAttendance(token, month, s), `calls-${month}`);
  if (!d) return <Waiting error={error} again={again}/>;
  return <div className="of-page">
    <PickMonth d={d} onMonth={setMonth}/>
    {!d.total.calls ? <p className="sc-muted">Aucun appel fait dans EduSync ce mois.</p> : <>
      <div className="of-bar"><span>Seuls les jours de classe et les appels faits sont comptés.</span><PrintPaper load={() => attendancePaper(token, d.month)} title="Présences des élèves"/></div>
      <Total t={d.total}/>
      <Card title="Par école" hint="L’école avec le plus d’absences vient en premier. Touchez-la pour voir ses classes."><ul className="of-lines">{d.by_school.map(x => <Line key={x.code} x={x} onSchool={onSchool}/>)}</ul></Card>
      <Card title="Par section" hint="Touchez une section pour voir chaque école."><ul className="of-lines">{d.by_section.map(x => <Line key={x.code} x={x} onSchool={onSchool}/>)}</ul></Card>
      {d.by_level.length > 1 && <Card title="Par niveau"><ul className="of-lines">{d.by_level.map(x => <Line key={x.code} x={x} onSchool={onSchool}/>)}</ul></Card>}</>}
    {d.missing.length > 0 && <Card title="Pas dans ces chiffres"><ul className="of-watch">{d.missing.map(m => <li key={m.id} className="is-soft"><div><NavGlyph g="info" size={18}/><span><b>{m.name}</b><small>{m.why}.</small></span></div></li>)}</ul></Card>}
  </div>;
}

/** On the home: the absences of this month, and the way in. */
export function AttendanceGlance({token, onOpen}: {token: string; onOpen: () => void}) {
  const {data: d, error, again} = useFigures<OrganisationAttendance>(s => organisationAttendance(token, '', s), 'calls-glance');
  if (!d) return <Waiting error={error} again={again}/>;
  return <Card title="Présences"><button type="button" className="of-glance" onClick={onOpen}><NavGlyph g="calendar" size={20}/><span>
    <small>{d.total.calls ? `Absences, ${monthName(d.month)}` : 'Aucun appel ce mois'}</small><b>{d.total.calls ? `${n(d.total.absence_rate ?? 0)} % des élèves appelés` : 'Voir les présences'}</b></span><NavGlyph g="eye" size={16}/></button></Card>;
}

export function SchoolAttendancePart({token, id}: {token: string; id: string}) {
  const [month, setMonth] = useState('');
  const {data: d, error, again} = useFigures<SchoolAttendance>(s => schoolAttendance(token, id, month, s), `calls-${id}-${month}`);
  if (!d) return <Waiting error={error} again={again}/>;
  return <>
    <PickMonth d={d} onMonth={setMonth}/>
    {d.missing || !d.total.calls ? <p className="of-calm is-soft"><NavGlyph g="info" size={16}/>{d.missing ?? 'Aucun appel ce mois'}.</p> : <>
      <div className="of-bar"><span>Seuls les jours de classe et les appels faits sont comptés.</span><PrintPaper load={() => attendancePaper(token, d.month, id)} title={`Présences — ${d.school.name}`}/></div>
      <Total t={d.total}/>
      <Card title="Par classe" hint="La classe avec le plus d’absences vient en premier."><ul className="of-lines">{d.classes.map(x => <Line key={x.code} x={x}/>)}</ul></Card></>}
  </>;
}
