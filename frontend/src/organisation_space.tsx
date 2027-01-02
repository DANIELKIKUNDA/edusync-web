import React, {useEffect, useState} from 'react';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {AppShell, StatusChip, type ShellAccount, type ShellNavItem} from './platform/shell';
import {PreferencesDialog, ProfileDialog, SecurityDialog} from './platform/account';
import {spaceMe, spaceSchools, type OrganisationSchool, type SpaceMe} from './platform/organisations_api';
import {OrganisationHome, OrganisationSyntheses, type View} from './organisation_figures';
import {AlertsBell, AlertsGlance, AlertsPage, useAlerts, wantsAlerts} from './organisation_alerts';
import {MoneyGlance, OrganisationMoneyPage} from './organisation_money';
import {PupilPage} from './organisation_pupils';
import {AttendanceGlance, OrganisationAttendancePage} from './organisation_attendance';
import {EvolutionGlance, OrganisationEvolutionPage} from './organisation_evolution';
import {OrganisationWorkPage, WorkGlance} from './organisation_work';
import {OrganisationResultsPage, ResultsGlance} from './organisation_results';
import {OrganisationSchoolPage, type Part} from './organisation_school';
import {useOrganisationCopies} from './offline/organisation_sync';
import {OfflineAdminBanner} from './platform/spaces';
import SeveralQuestionsButton from './several_questions';
import {SubjectList} from './platform/subject_list';
import {useReducedMotion} from './platform/personal_preferences';
import './platform/schools.css';
import './platform/organisations.css';

/* The space of an organisation: its dashboards, its schools and what it may see. Read only; its copy on the device opens it without network. */
export type OrganisationSession = {token: string; organisation: {id: string; code: string; name: string; role_label: string}; user: {id: string; email: string; full_name: string}};

export default function OrganisationApp({session, onLogout, onSwitchSpace}: {session: OrganisationSession; onLogout: () => void; onSwitchSpace?: () => void}) {
  const {token, organisation, user} = session;
  const [page, setPage] = useState<'home' | 'money' | 'results' | 'calls' | 'evolution' | 'work' | 'figures' | 'schools' | 'policy' | 'alerts'>(() => wantsAlerts() ? 'alerts' : 'home'); const [school, setSchool] = useState(''); const [view, setView] = useState<View>('section');
  const [part, setPart] = useState<Part>('counts'); const [room, setRoom] = useState(''); const [pupil, setPupil] = useState('');
  const [dialog, setDialog] = useState<'' | 'profile' | 'security' | 'preferences'>('');
  const [reducedMotion, setReducedMotion] = useReducedMotion(user.email, `organisation:${organisation.id}`);
  const [me, setMe] = useState<SpaceMe | null>(null); const [error, setError] = useState('');
  useEffect(() => { const ctl = new AbortController(); spaceMe(token, ctl.signal).then(m => { setMe(m); setError(''); }).catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); }); return () => ctl.abort(); }, [token]);
  useOrganisationCopies(token, me?.sees);
  const alerts = useAlerts(token);
  const top = () => window.scrollTo(0, 0);
  const go = (to: typeof page) => { setPage(to); setSchool(''); setPupil(''); top(); };
  const openSchool = (id: string, first: Part = 'counts') => { setSchool(id); setPart(first); setRoom(''); setPupil(''); top(); };
  useEffect(() => {        // the notification of the phone, touched while EduSync is open
    const rung = (e: Event) => { if (String((e as CustomEvent).detail?.path).includes('page=alertes')) { wantsAlerts(); alerts.again(); go('alerts'); } };
    window.addEventListener('edusync:navigate', rung); return () => window.removeEventListener('edusync:navigate', rung);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const openMoney = (id: string) => openSchool(id, 'money');
  const back = pupil ? () => { setPupil(''); top(); } : school ? () => { setSchool(''); top(); } : page !== 'home' ? () => go('home') : undefined;
  const money = !!me?.sees.includes('MONEY'); const results = !!me?.sees.includes('RESULTS'); const calls = !!me?.sees.includes('ATTENDANCE');
  const openView = (v: View) => { setView(v); go('figures'); };
  const entry = (key: typeof page, label: string, icon: string, shortLabel = label): ShellNavItem => ({key, label, icon, active: page === key, onSelect: () => go(key), primary: true, shortLabel});
  const nav = [entry('home', 'Accueil', 'home'), ...(money ? [entry('money', 'Argent', 'finance')] : []), entry('figures', 'Synthèses', 'chart'), entry('schools', 'Mes écoles', 'school'), {...entry('work', 'Suivi des écoles', 'checkCircle'), primary: false}, {...entry('evolution', 'D’une année à l’autre', 'trend'), primary: false}, ...(results ? [{...entry('results', 'Résultats', 'star'), primary: false}] : []), ...(calls ? [{...entry('calls', 'Présences', 'calendar'), primary: false}] : []), entry('policy', 'Ce que je vois', 'eye', 'Mon accès')];
  const account: ShellAccount = {name: user.full_name, email: user.email, context: organisation.name, role: organisation.role_label, items: [
    ...(onSwitchSpace ? [{key: 'space', label: 'Changer d’espace', icon: 'layers', onSelect: onSwitchSpace}] : []),
    {key: 'profile', label: 'Mon profil', icon: 'user', onSelect: () => setDialog('profile')}, {key: 'security', label: 'Sécurité et appareils', icon: 'shield', onSelect: () => setDialog('security')},
    {key: 'preferences', label: 'Préférences', icon: 'sliders', onSelect: () => setDialog('preferences')}, {key: 'logout', label: 'Se déconnecter', icon: 'logout', onSelect: onLogout, danger: true}]};
  return <AppShell accountDock orgLabel={organisation.name} orgCode={me?.organisation.kind_label ?? organisation.code} nav={nav} title={pupil ? 'Élève' : school ? 'École' : page === 'alerts' ? 'Alertes' : nav.find(x => x.active)!.label} context={organisation.name}
    onBack={back} tools={<><StatusChip compact={false}/><AlertsBell count={alerts.data?.unseen ?? 0} onOpen={() => go('alerts')}/><SeveralQuestionsButton token={token} space="organisation"/></>} account={account}>
    <OfflineAdminBanner space="ORGANISATION"/>
    {error && <div className="es-alert es-alert-bad" role="alert"><NavGlyph g="alert" size={16}/><span>{error}</span></div>}
    {pupil ? <PupilPage token={token} school={school} id={pupil}/> : school ? <OrganisationSchoolPage token={token} id={school} part={part} onPart={setPart} room={room} onRoom={setRoom} onPupil={id => { setPupil(id); top(); }}/>
      : page === 'alerts' ? <AlertsPage token={token} alerts={alerts} onSchool={openSchool}/>
      : page === 'home' ? <OrganisationHome token={token} onSchool={openSchool} onView={openView} onSchools={() => go('schools')} alerts={<AlertsGlance alerts={alerts.data} onOpen={() => go('alerts')}/>} money={<>{money && <MoneyGlance token={token} onMoney={() => go('money')} onSchool={openMoney}/>}<WorkGlance token={token} onOpen={() => go('work')}/><EvolutionGlance token={token} onOpen={() => go('evolution')}/>{results && <ResultsGlance token={token} onOpen={() => go('results')}/>}{calls && <AttendanceGlance token={token} onOpen={() => go('calls')}/>}</>}/>
      : page === 'calls' ? <OrganisationAttendancePage token={token} onSchool={id => openSchool(id, 'calls')}/>
      : page === 'work' ? <OrganisationWorkPage token={token} onSchool={id => openSchool(id)}/>
      : page === 'evolution' ? <OrganisationEvolutionPage token={token} results={results} onSchool={id => openSchool(id, 'evolution')}/>
      : page === 'results' ? <OrganisationResultsPage token={token} onSchool={id => openSchool(id, 'results')}/>
      : page === 'money' ? <OrganisationMoneyPage token={token} onSchool={openMoney}/>
      : page === 'figures' ? <OrganisationSyntheses token={token} view={view} onView={setView} onSchool={openSchool}/> : page === 'schools' ? <Schools token={token} onOpen={openSchool}/> : <section className="sc-card"><div className="sc-card-head"><h3>Ce que votre organisation voit</h3></div>
      {me && <SubjectList subjects={me.policy.subjects.map(s => s.state === 'OPEN' && !me.sees.includes(s.code) ? {...s, state: 'CLOSED' as const} : s)}/>}
      <p className="sc-hint">Vous regardez, vous ne modifiez rien dans les écoles. Pour changer ces réglages, écrivez à l’équipe EduSync.</p></section>}
    {dialog === 'profile' && <ProfileDialog name={user.full_name} email={user.email} context={organisation.name} onClose={() => setDialog('')}/>}
    {dialog === 'security' && <SecurityDialog space="organisation" token={token} onClose={() => setDialog('')} onPasswordChanged={onLogout}/>}
    {dialog === 'preferences' && <PreferencesDialog reducedMotion={reducedMotion} onReducedMotion={setReducedMotion} token={token} pushScope={organisation.id} platform={false} canPush={false} onClose={() => setDialog('')}/>}
  </AppShell>;
}

function Schools({token, onOpen}: {token: string; onOpen: (id: string) => void}) {
  const [q, setQ] = useState(''); const [rows, setRows] = useState<OrganisationSchool[] | null>(null); const [total, setTotal] = useState(0); const [error, setError] = useState('');
  useEffect(() => {
    const ctl = new AbortController();
    const wait = window.setTimeout(() => spaceSchools(token, q, ctl.signal).then(r => { setRows(r.items); if (!q) setTotal(r.items.length); setError(''); })
      .catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); }), q ? 250 : 0);
    return () => { window.clearTimeout(wait); ctl.abort(); };
  }, [token, q]);
  return <div className="or-space">
    {total > 6 && <label className="or-search"><NavGlyph g="search" size={16}/><input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="Nom, code ou ville" aria-label="Chercher une école"/></label>}
    {error && <div className="es-alert es-alert-bad" role="alert">{error}</div>}
    {!rows && !error && <div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>}
    {rows?.length === 0 && <p className="sc-muted">{q ? 'Aucune école ne correspond.' : 'Aucune école n’est encore rattachée à votre organisation.'}</p>}
    <ul className="or-list">{rows?.map(s => <li key={s.id}><button type="button" className="or-open-row" onClick={() => onOpen(s.id)}><span className="or-ico" aria-hidden="true"><NavGlyph g="school" size={18}/></span>
      <span className="or-txt"><b>{s.name}</b><small>{[s.code, s.city, s.province].filter(Boolean).join(' · ')}</small>{s.status !== 'ACTIVE' && <small>École suspendue</small>}</span><NavGlyph g="eye" size={16}/></button></li>)}</ul>
  </div>;
}
