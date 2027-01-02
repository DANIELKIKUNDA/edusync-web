import React, {useCallback, useEffect, useId, useRef, useState} from 'react';
import {toast} from 'sonner';
import {Modal} from './account';
import {friendlyError} from './errors';
import {NavGlyph} from './nav_icons';
import {OnlineActionButton} from './online_action';
import {setAside, teachLesson, trainingPage, tryLesson, withdrawLesson, type HeardQuestion, type QuestionLesson, type TrainingPage, type Tried} from './question_training_api';
import './question_training.css';

/* Platform · the team trains the question engine (owner, 2026-12-31). Three steps, for somebody who has never done it: choose what stopped
   the engine, say what it means, see what it will understand. Nothing is kept before the last one. */
const SAME = ['Combien d’élèves avons-nous ?', 'Combien d’élèves n’ont pas payé ?', 'Qui n’a pas payé ?', 'Combien reste-t-il à payer ?', 'Combien avons-nous encaissé aujourd’hui ?',
  'Combien avons-nous dépensé ce mois ?', 'Qui est absent aujourd’hui ?', 'Quel est le taux de recouvrement ?', 'Quels élèves ont plus de 15 ans ?', 'Quelles options avons-nous ?', 'Fais le point'];
const WORDS = ['élèves', 'enseignants', 'classe', 'payé', 'dette', 'encaissé', 'dépensé', 'absents', 'combien', 'aujourd’hui', 'taux', 'recouvrement', 'filles', 'option'];
const times = (n: number) => n > 1 ? `Demandée ${n} fois` : 'Demandée 1 fois';
const day = (iso: string) => new Date(iso).toLocaleDateString('fr-FR', {day: 'numeric', month: 'long'});

export function QuestionTraining({token}: {token: string}) {
  const [page, setPage] = useState<TrainingPage | null>(null), [error, setError] = useState(''), [tab, setTab] = useState<'waiting' | 'taught'>('waiting');
  const [teaching, setTeaching] = useState<HeardQuestion | null>(null);
  const load = useCallback(() => trainingPage(token).then(p => { setPage(p); setError(''); }).catch(e => setError(friendlyError(e))), [token]);
  useEffect(() => { void load(); }, [load]);
  async function act(run: () => Promise<unknown>, said: string) {
    try { await run(); toast.success(said); await load(); } catch (e) { setError(friendlyError(e)); }
  }
  return <section className="qt" aria-label="Moteur de questions">
    <p className="qt-lead">Les questions que le moteur n’a pas comprises arrivent ici, sans le nom de l’école, de la personne ni des élèves. Dites-lui ce qu’elles veulent dire : toutes les écoles en profitent aussitôt.</p>
    {error && <div className="es-alert es-alert-bad" role="alert"><NavGlyph g="alert" size={16}/><span>{error}</span></div>}
    {!page && !error && <div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}
    {page && <>
      <div className="qt-tabs" role="group" aria-label="Que voulez-vous voir ?">
        <button type="button" className="es-btn" aria-pressed={tab === 'waiting'} onClick={() => setTab('waiting')}>À apprendre ({page.waiting.length})</button>
        <button type="button" className="es-btn" aria-pressed={tab === 'taught'} onClick={() => setTab('taught')}>Déjà appris ({page.taught.length})</button></div>
      {tab === 'waiting' ? page.waiting.length ? <ul className="qt-list">{page.waiting.map(h => <li key={h.id}>
        <div><b>« {h.words} »</b><small>{times(h.times)}, la dernière le {day(h.last_on)}</small>
          {h.kind === 'WRONG' ? <em className="qt-wrong">Une école dit que la réponse n’était pas juste</em>
            : h.unknown.length > 0 && <em>Mot inconnu : {h.unknown.map(w => `« ${w} »`).join(', ')}</em>}</div>
        <div className="qt-acts">{h.kind === 'UNCLEAR' && <button type="button" className="es-btn es-btn-primary" onClick={() => setTeaching(h)}><NavGlyph g="sparkles" size={16}/>Lui apprendre</button>}
          <OnlineActionButton className="es-btn" onClick={() => void act(() => setAside(token, h.id), 'Question mise de côté')}>{h.kind === 'WRONG' ? 'C’est réglé' : 'Mettre de côté'}</OnlineActionButton></div>
      </li>)}</ul> : <p className="qt-empty">Rien n’attend. Le moteur a compris toutes les questions récentes.</p>
      : page.taught.length ? <ul className="qt-list">{page.taught.map(t => <li key={t.id}>
        <div><b>« {t.said} »</b><span>{t.means ? <>veut dire « {t.means} »</> : 'ne change rien à la question'}</span><small>{t.whole ? 'Phrase entière' : 'Mot'}{t.taught_by && `, appris par ${t.taught_by}`} le {day(t.taught_at)}</small></div>
        <div className="qt-acts"><OnlineActionButton className="es-btn" onClick={() => void act(() => withdrawLesson(token, t.id), 'Leçon retirée')}>Retirer</OnlineActionButton></div>
      </li>)}</ul> : <p className="qt-empty">Le moteur n’a encore rien appris de votre équipe.</p>}
    </>}
    {teaching && <Teach token={token} heard={teaching} onClose={() => setTeaching(null)} onDone={() => { setTeaching(null); toast.success('Appris : toutes les écoles en profitent'); void load(); }}/>}
  </section>;
}

function Teach({token, heard, onClose, onDone}: {token: string; heard: HeardQuestion; onClose: () => void; onDone: () => void}) {
  const hasName = heard.words.includes('•••'), field = useId(), key = useRef(crypto.randomUUID());
  const [said, setSaid] = useState(heard.unknown[0] ?? heard.words), [means, setMeans] = useState(''), [nothing, setNothing] = useState(false);
  const [tried, setTried] = useState<Tried | null>(null), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const check = useRef<HTMLDivElement>(null);
  useEffect(() => { if (tried) check.current?.scrollIntoView?.({block: 'start', behavior: 'smooth'}); }, [tried]);
  const whole = said === heard.words;
  const lesson: QuestionLesson = {said, means: nothing ? '' : means, whole};
  const change = (run: () => void) => { run(); setTried(null); setError(''); };
  async function go(run: () => Promise<void>) { setBusy(true); setError(''); try { await run(); } catch (e) { setTried(null); setError(friendlyError(e)); } finally { setBusy(false); } }
  return <Modal title="Lui apprendre" subtitle={`« ${heard.words} »`} onClose={onClose} wide>
    <form className="qt-teach" onSubmit={e => { e.preventDefault(); void go(async () => setTried(await tryLesson(token, heard.words, lesson))); }}>
      <fieldset><legend>1. Que faut-il expliquer ?</legend><div className="qt-choice">
        {heard.unknown.map(w => <button type="button" key={w} className="es-btn" aria-pressed={said === w} onClick={() => change(() => { setSaid(w); setMeans(''); })}>Le mot « {w} »</button>)}
        {!hasName && <button type="button" className="es-btn" aria-pressed={whole} onClick={() => change(() => { setSaid(heard.words); setMeans(''); setNothing(false); })}>La phrase entière</button>}</div></fieldset>
      <fieldset><legend>2. Qu’est-ce que cela veut dire ?</legend>
        <label htmlFor={field}>{whole ? 'C’est la même question que' : `« ${said} » veut dire la même chose que`}</label>
        <input id={field} type="text" autoComplete="off" maxLength={200} disabled={nothing} value={means} placeholder={whole ? 'Ex. : Qui n’a pas payé ?' : 'Ex. : élèves'} onChange={e => change(() => setMeans(e.target.value))}/>
        <div className="qt-choice">{(whole ? SAME : WORDS).map(w => <button type="button" key={w} className="es-btn es-btn-sm" disabled={nothing} aria-pressed={!nothing && means === w} onClick={() => change(() => setMeans(w))}>{w}</button>)}</div>
        {!whole && <label className="qt-nothing"><input type="checkbox" checked={nothing} onChange={e => change(() => setNothing(e.target.checked))}/>
          <span>Ce mot ne change rien à la question<small>Comme « bonjour » ou « svp ». Jamais pour un mot qui choisit certains élèves : « malades », « nouveaux ».</small></span></label>}</fieldset>
      {error && <div className="es-alert es-alert-bad" role="alert"><NavGlyph g="alert" size={16}/><span>{error}</span></div>}
      {tried && <div ref={check} className={`qt-tried${tried.understood ? '' : ' qt-not-yet'}`} role="status"><b>3. Vérifiez avant de garder</b>
        {tried.understood ? <p>Le moteur comprendra : <strong>« {tried.question} »</strong>. Est-ce bien ce que la personne voulait savoir ?</p>
          : <p>Le moteur ne comprendra pas encore toute la phrase{tried.unknown.length ? <> : il reste {tried.unknown.map(w => `« ${w} »`).join(', ')}</> : ''}. Vous pouvez quand même garder cette leçon.</p>}</div>}
      <div className="qt-acts">{tried ? <OnlineActionButton type="button" className="es-btn es-btn-primary" disabled={busy} onClick={() => void go(async () => { await teachLesson(token, key.current, lesson, heard.id); onDone(); })}>{busy ? 'J’enregistre…' : 'Oui, garder pour toutes les écoles'}</OnlineActionButton>
        : <button type="submit" className="es-btn es-btn-primary" disabled={busy || (!nothing && !means.trim())}>{busy ? 'J’essaie…' : 'Essayer'}</button>}
        <button type="button" className="es-btn" onClick={onClose}>Annuler</button></div>
    </form></Modal>;
}
