import React from 'react';
import {SchoolCountsPart, useFigures, Waiting} from './organisation_figures';
import {SchoolAttendancePart} from './organisation_attendance';
import {SchoolEvolutionPart} from './organisation_evolution';
import {SchoolMoneyPart} from './organisation_money';
import {PupilsPart} from './organisation_pupils';
import {SchoolResultsPart} from './organisation_results';
import {schoolFigures, type SchoolFigures} from './platform/organisations_api';

/* One school of the organisation: only the parts that the policy opens in THIS school have their button. */
export type Part = 'counts' | 'money' | 'results' | 'calls' | 'evolution' | 'pupils';

export function OrganisationSchoolPage({token, id, part, onPart, room, onRoom, onPupil}: {token: string; id: string; part: Part; onPart: (p: Part) => void; room: string; onRoom: (id: string) => void; onPupil: (id: string) => void}) {
  const {data: d, error, again} = useFigures<SchoolFigures>(s => schoolFigures(token, id, s), id);
  if (!d) return <Waiting error={error} again={again}/>;
  const names = d.school.sees.includes('PUPIL_NAMES') && d.classes.length > 0;
  const parts: [Part, string][] = [['counts', 'Effectifs'], ...(d.school.sees.includes('MONEY') ? [['money', 'Argent'] as [Part, string]] : []), ...(d.school.sees.includes('RESULTS') ? [['results', 'Résultats'] as [Part, string]] : []), ...(d.school.sees.includes('ATTENDANCE') ? [['calls', 'Présences'] as [Part, string]] : []), ['evolution', 'D’une année à l’autre'], ...(names ? [['pupils', 'Élèves'] as [Part, string]] : [])];
  const shown = parts.some(([k]) => k === part) ? part : 'counts';
  return <div className="of-page">
    <div className="or-head"><h2>{d.school.name}</h2><p className="sc-muted">{[d.school.code, d.school.place].filter(Boolean).join(' · ')}</p></div>
    {parts.length > 1 && <div className="of-tabs" role="group" aria-label="Choisir ce que je regarde">{parts.map(([k, label]) => <button key={k} type="button" aria-pressed={shown === k} onClick={() => onPart(k)}>{label}</button>)}</div>}
    {shown === 'money' ? <SchoolMoneyPart token={token} id={id}/>
      : shown === 'results' ? <SchoolResultsPart token={token} id={id}/>
      : shown === 'calls' ? <SchoolAttendancePart token={token} id={id}/>
      : shown === 'evolution' ? <SchoolEvolutionPart token={token} id={id} results={d.school.sees.includes('RESULTS')}/>
      : shown === 'pupils' ? <PupilsPart token={token} school={id} classes={d.classes} chosen={room} onClass={onRoom} onOpen={d.school.sees.includes('ENTER_SCHOOL') ? onPupil : undefined}/>
      : <SchoolCountsPart token={token} d={d} onClass={names ? c => { onRoom(c); onPart('pupils'); window.scrollTo(0, 0); } : undefined}/>}
  </div>;
}
