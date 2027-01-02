import React from 'react';
import type {AnswerRow} from './questions';

/* What an answer shows, the same in a school, in an organisation and on the platform. */
export function AnswerFigures({figures}: {figures: AnswerRow[]}) {
  return figures.length ? <dl className="qa-figures">{figures.map(f => <div key={f.title}><dt>{f.title}</dt><dd>{f.value}</dd>{f.detail && <dd className="qa-detail">{f.detail}</dd>}</div>)}</dl> : null;
}
export function AnswerRows({rows}: {rows: AnswerRow[]}) {
  return rows.length ? <ul className="qa-rows" tabIndex={0} aria-label="Détail de la réponse">{rows.map((r, i) => <li key={i}><span><b>{r.title}</b>{r.detail && <small>{r.detail}</small>}
    {r.share != null && <i className="qa-share" aria-hidden="true"><i style={{width: `${r.share}%`}}/></i>}</span>{r.value && <em>{r.value}</em>}</li>)}</ul> : null;
}
