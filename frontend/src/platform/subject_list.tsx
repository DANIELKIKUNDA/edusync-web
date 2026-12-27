import React from 'react';
import {NavGlyph} from './nav_icons';
import type {Subject} from './organisations_api';
import './organisations.css';

const WHY: Record<Subject['state'], string> = {OPEN: 'Visible', CLOSED: 'Non visible', FORBIDDEN: 'Jamais visible', NO_MODULE: 'Module absent dans l’école'};

/** « Ce que l'organisation voit », in words and with a mark — never by the colour alone. */
export function SubjectList({subjects}: {subjects: Subject[]}) {
  return <ul className="or-subjects">{subjects.map(s => <li key={s.code} className={s.state === 'OPEN' ? 'or-open' : ''}>
    <NavGlyph g={s.state === 'OPEN' ? 'eye' : 'eyeOff'} size={18}/><span>{s.label}</span><em>{WHY[s.state]}</em></li>)}</ul>;
}
