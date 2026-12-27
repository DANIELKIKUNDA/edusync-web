import React, {useEffect, useState} from 'react';
import {toast} from 'sonner';
import {Modal} from './account';
import {friendlyError} from './errors';
import {auditActionLabel} from './labels';
import {NavGlyph} from './nav_icons';
import {PageTrail} from './navigation';
import {OnlineActionButton} from './online_action';
import {OneTimeSecret} from './school_sheet';
import {addMember, attachSchool, changeMemberRole, createOrganisation, detachSchool, freeSchools, KINDS, listOrganisations, organisationSheet, ROLES, savePolicy, switchOrganisation,
  updateOrganisation, withdrawMember, type Description, type FreeSchool, type OrganisationKind, type OrganisationMember, type OrganisationRole, type OrganisationRow, type OrganisationSchool,
  type OrganisationSheet, type Policy} from './organisations_api';
import {SubjectList} from './subject_list';
import './schools.css';
import './school_modules.css';
import './organisations.css';

/* Platform · Organisations (2026-12-26). A school is created alone; here it is attached to an organisation or detached from it.
   The server decides everything: the screen only shows and asks. */

const day = (iso: string) => new Date(iso).toLocaleDateString('fr-FR', {day: '2-digit', month: 'short', year: 'numeric'});
const count = (n: number, one: string, many: string) => `${n} ${n > 1 ? many : one}`;
const place = (s: {city: string | null; province: string | null}) => [s.city, s.province].filter(Boolean).join(', ');
const Loading = () => <div className="es-skeleton" aria-busy="true"><i/><i/><i/></div>;
const Refused = ({error}: {error: string}) => error ? <div className="es-alert es-alert-bad or-refused" role="alert"><NavGlyph g="alert" size={16}/><span>{error}</span></div> : null;

/** One action at a time: busy, then the server's words if it refuses. */
function useAct(done: () => void) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  async function act(run: () => Promise<unknown>, said?: string) {
    if (busy) return;
    setBusy(true); setError('');
    try { await run(); if (said) toast.success(said); done(); } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }
  return {busy, error, setError, act};
}

export function OrganisationsModule({token}: {token: string}) {
  const [open, setOpen] = useState('');
  return open ? <Sheet token={token} id={open} onBack={() => setOpen('')}/> : <Register token={token} onOpen={setOpen}/>;
}

function Register({token, onOpen}: {token: string; onOpen: (id: string) => void}) {
  const [q, setQ] = useState(''); const [rows, setRows] = useState<OrganisationRow[] | null>(null);
  const [canManage, setCanManage] = useState(false); const [error, setError] = useState(''); const [creating, setCreating] = useState(false);
  useEffect(() => {
    const ctl = new AbortController();
    const wait = window.setTimeout(() => listOrganisations(token, q, ctl.signal).then(r => { setRows(r.items); setCanManage(r.can_manage); setError(''); })
      .catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); }), q ? 250 : 0);
    return () => { window.clearTimeout(wait); ctl.abort(); };
  }, [token, q]);
  return <div className="sc">
    <div className="sc-head"><p>Plusieurs écoles suivies ensemble. Une école peut rester seule : ce n’est jamais obligatoire.</p>
      {canManage && <OnlineActionButton type="button" className="sc-btn sc-btn-primary" onClick={() => setCreating(true)}><NavGlyph g="plus" size={16}/>Nouvelle organisation</OnlineActionButton>}</div>
    <label className="or-search"><NavGlyph g="search" size={16}/><input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="Chercher une organisation" aria-label="Chercher une organisation"/></label>
    <Refused error={error}/>
    {!rows && !error && <Loading/>}
    {rows?.length === 0 && <div className="sc-callout"><NavGlyph g="layers" size={18}/><div><b>{q ? 'Aucune organisation ne correspond.' : 'Aucune organisation pour le moment.'}</b>
      {!q && <small>Créez-en une quand une même personne ou une coordination suit plusieurs écoles.</small>}</div></div>}
    <ul className="or-list">{rows?.map(o => <li key={o.id}><button type="button" className="or-open-row" onClick={() => onOpen(o.id)}>
      <span className="or-ico" aria-hidden="true"><NavGlyph g="layers" size={18}/></span>
      <span className="or-txt"><b>{o.name}</b><small>{o.kind_label} · {count(o.schools, 'école', 'écoles')} · {count(o.members, 'personne', 'personnes')}{o.status === 'SUSPENDED' ? ' · Suspendue' : ''}</small></span>
      <NavGlyph g="chevronRight" size={18}/></button></li>)}</ul>
    {creating && <DescriptionDialog token={token} onClose={() => setCreating(false)} onDone={id => { setCreating(false); onOpen(id); }}/>}
  </div>;
}

type Ask = {kind: 'edit' | 'status' | 'attach' | 'member'} | {kind: 'detach'; school: OrganisationSchool} | {kind: 'withdraw'; member: OrganisationMember};

function Sheet({token, id, onBack}: {token: string; id: string; onBack: () => void}) {
  const [d, setD] = useState<OrganisationSheet | null>(null); const [error, setError] = useState(''); const [ask, setAsk] = useState<Ask | null>(null); const [nonce, setNonce] = useState(0);
  useEffect(() => {
    const ctl = new AbortController();
    organisationSheet(token, id, ctl.signal).then(x => { setD(x); setError(''); }).catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); });
    return () => ctl.abort();
  }, [token, id, nonce]);
  const reload = () => setNonce(n => n + 1);
  const role = useAct(reload);
  const trail = <PageTrail parents={[{label: 'Organisations', onSelect: onBack}]} current={d?.name || 'Organisation'}/>;
  if (!d) return <div className="sc-sheet-page">{trail}{error ? <><Refused error={error}/><button type="button" className="sc-btn sc-btn-ghost" onClick={reload}>Réessayer</button></> : <Loading/>}</div>;
  const can = d.can_manage; const close = () => setAsk(null); const done = () => { setAsk(null); reload(); };
  return <div className="sc-sheet-page">{trail}
    <header className="sc-card or-head"><h2>{d.name}</h2>
      <p className="sc-muted">{d.kind_label} · <span className="sc-code">{d.code}</span>{d.status === 'SUSPENDED' ? ' · Suspendue : personne n’entre dans son espace' : ''}</p>
      {(d.contact_name || d.contact_phone || d.contact_email) && <p className="sc-muted">{[d.contact_name, d.contact_phone, d.contact_email].filter(Boolean).join(' · ')}</p>}
      {can && <div className="or-head-acts"><OnlineActionButton type="button" className="sc-btn sc-btn-ghost" onClick={() => setAsk({kind: 'edit'})}><NavGlyph g="doc" size={16}/>Modifier</OnlineActionButton>
        <OnlineActionButton type="button" className={`sc-btn ${d.status === 'ACTIVE' ? 'sc-btn-danger' : 'sc-btn-primary'}`} onClick={() => setAsk({kind: 'status'})}>{d.status === 'ACTIVE' ? 'Suspendre' : 'Remettre en service'}</OnlineActionButton></div>}
    </header>

    <section className="sc-card" aria-labelledby="or-schools"><div className="sc-card-head"><h3 id="or-schools">Écoles</h3><span className="sc-muted">{d.schools.length}</span></div>
      {d.schools.length === 0 && <p className="sc-muted">Aucune école rattachée.</p>}
      <ul className="or-list">{d.schools.map(s => <li key={s.id} className="or-item"><span className="or-ico" aria-hidden="true"><NavGlyph g="school" size={18}/></span>
        <span className="or-txt"><b>{s.name}</b><small>{[s.code, place(s), `depuis le ${day(s.attached_at)}`].filter(Boolean).join(' · ')}{s.status !== 'ACTIVE' ? ' · École suspendue' : ''}</small></span>
        {can && <div className="or-acts"><OnlineActionButton type="button" className="sc-btn sc-btn-ghost sc-danger-text" onClick={() => setAsk({kind: 'detach', school: s})}>Détacher</OnlineActionButton></div>}</li>)}</ul>
      {can && d.status === 'ACTIVE' && <div className="or-save"><OnlineActionButton type="button" className="sc-btn sc-btn-primary" onClick={() => setAsk({kind: 'attach'})}><NavGlyph g="plus" size={16}/>Rattacher une école</OnlineActionButton></div>}
    </section>

    <PolicyCard key={d.policy.version} token={token} id={id} policy={d.policy} canManage={can} onDone={reload}/>

    <section className="sc-card" aria-labelledby="or-members"><div className="sc-card-head"><h3 id="or-members">Personnes</h3><span className="sc-muted">{d.members.length}</span></div>
      <Refused error={role.error}/>
      {d.members.length === 0 && <p className="sc-muted">Personne n’entre encore dans l’espace de cette organisation.</p>}
      <ul className="or-list">{d.members.map(m => { const other: OrganisationRole = m.role === 'RESPONSIBLE' ? 'OBSERVER' : 'RESPONSIBLE';
        return <li key={m.id} className="or-item"><span className="or-ico" aria-hidden="true"><NavGlyph g="user" size={18}/></span>
          <span className="or-txt"><b>{m.full_name}</b><small>{m.role_label} · {m.email}</small>
            <small>{!m.active ? 'Compte désactivé' : m.waiting ? 'Doit encore choisir son mot de passe' : m.last_seen_at ? `Dernière visite le ${day(m.last_seen_at)}` : 'Jamais venu dans cet espace'}</small></span>
          {can && <div className="or-acts">
            <OnlineActionButton type="button" className="sc-btn sc-btn-ghost" disabled={role.busy} onClick={() => void role.act(() => changeMemberRole(token, id, m.id, other), 'Rôle changé')}>{other === 'OBSERVER' ? 'Rendre observateur' : 'Rendre responsable'}</OnlineActionButton>
            <OnlineActionButton type="button" className="sc-btn sc-btn-ghost sc-danger-text" onClick={() => setAsk({kind: 'withdraw', member: m})}>Retirer</OnlineActionButton></div>}</li>; })}</ul>
      {can && <div className="or-save"><OnlineActionButton type="button" className="sc-btn sc-btn-primary" onClick={() => setAsk({kind: 'member'})}><NavGlyph g="plus" size={16}/>Ajouter une personne</OnlineActionButton></div>}
    </section>

    <section className="sc-card" aria-labelledby="or-history"><div className="sc-card-head"><h3 id="or-history">Historique</h3></div>
      <ul className="or-history">{d.history.map((h, i) => <li key={i}>{auditActionLabel(h.action)}{h.school ? ` · ${h.school}` : ''}<small>{day(h.occurred_at)}{h.actor ? ` · ${h.actor}` : ''}{h.reason ? ` · Motif : ${h.reason}` : ''}</small></li>)}</ul>
    </section>

    {ask?.kind === 'edit' && <DescriptionDialog token={token} initial={d} onClose={close} onDone={done}/>}
    {ask?.kind === 'attach' && <AttachDialog token={token} id={id} name={d.name} onClose={close} onDone={done}/>}
    {ask?.kind === 'member' && <MemberDialog token={token} id={id} name={d.name} onClose={close} onDone={done}/>}
    {ask?.kind === 'status' && (d.status === 'ACTIVE'
      ? <ReasonDialog title="Suspendre l’organisation" explain="Ses responsables et observateurs ne pourront plus entrer dans son espace. Ses écoles continuent de travailler normalement." action="Suspendre" danger onClose={close} onDone={done} run={r => switchOrganisation(token, id, 'suspend', r)}/>
      : <ReasonDialog title="Remettre en service" explain="Les personnes de l’organisation pourront de nouveau entrer dans son espace." action="Remettre en service" onClose={close} onDone={done} run={r => switchOrganisation(token, id, 'reopen', r)}/>)}
    {ask?.kind === 'detach' && <ReasonDialog title="Détacher l’école" explain={`${ask.school.name} garde toutes ses données et continue de travailler. L’organisation ne la voit plus. La direction de l’école est prévenue.`} action="Détacher" danger
      onClose={close} onDone={done} run={r => detachSchool(token, id, ask.school.id, r)}/>}
    {ask?.kind === 'withdraw' && <ReasonDialog title="Retirer cette personne" explain={`${ask.member.full_name} n’entrera plus dans l’espace de l’organisation. Ses accès dans une école ne changent pas.`} action="Retirer" danger
      onClose={close} onDone={done} run={r => withdrawMember(token, id, ask.member.id, r)}/>}
  </div>;
}

function PolicyCard({token, id, policy, canManage, onDone}: {token: string; id: string; policy: Policy; canManage: boolean; onDone: () => void}) {
  const start = policy.subjects.filter(s => s.state === 'OPEN').map(s => s.code);
  const [chosen, setChosen] = useState<string[]>(start); const [dropout, setDropout] = useState(String(policy.dropout_alert)); const [payment, setPayment] = useState(String(policy.payment_alert));
  const {busy, error, act} = useAct(onDone);
  const money = policy.subjects.find(s => s.code === 'MONEY')?.state !== 'FORBIDDEN';
  // The server keeps the rule; the screen only saves a refusal by ticking what goes together.
  const toggle = (code: string, on: boolean) => setChosen(now => on ? [...new Set([...now, code, ...policy.subjects.filter(s => s.code === code && s.needs).map(s => s.needs!)])]
    : now.filter(c => c !== code && policy.subjects.find(s => s.code === c)?.needs !== code));
  const changed = [...chosen].sort().join() !== [...start].sort().join() || dropout !== String(policy.dropout_alert) || payment !== String(policy.payment_alert);
  return <section className="sc-card" aria-labelledby="or-policy"><div className="sc-card-head"><h3 id="or-policy">Ce que l’organisation voit</h3></div>
    {!canManage ? <SubjectList subjects={policy.subjects}/> : <form onSubmit={e => { e.preventDefault(); void act(() => savePolicy(token, id, {subjects: chosen, dropout_alert: Number(dropout), payment_alert: Number(payment), version: policy.version}), 'Réglages enregistrés'); }}>
      <ul className="or-choices">{policy.subjects.map(s => <li key={s.code}><label><input type="checkbox" checked={chosen.includes(s.code)} disabled={s.fixed || s.state === 'FORBIDDEN'} onChange={e => toggle(s.code, e.target.checked)}/>
        <span>{s.label}{s.fixed && <small>Toujours visible</small>}{s.state === 'FORBIDDEN' && <small>Jamais visible pour ce type d’organisation</small>}</span></label></li>)}</ul>
      <div className="or-alerts">
        <label><span>Signaler une école quand les abandons dépassent (%)</span><input type="number" inputMode="numeric" min={1} max={100} required value={dropout} onChange={e => setDropout(e.target.value)}/></label>
        {money && <label><span>Signaler une école quand les paiements reçus sont sous (%)</span><input type="number" inputMode="numeric" min={1} max={100} required value={payment} onChange={e => setPayment(e.target.value)}/></label>}
      </div>
      <Refused error={error}/>
      {changed && <div className="or-save"><OnlineActionButton className="sc-btn sc-btn-primary" disabled={busy}>{busy ? 'Enregistrement…' : 'Enregistrer'}</OnlineActionButton>
        <button type="button" className="sc-btn sc-btn-ghost" onClick={() => { setChosen(start); setDropout(String(policy.dropout_alert)); setPayment(String(policy.payment_alert)); }}>Annuler</button></div>}
      <p className="sc-hint">La direction de chaque école est prévenue quand ce qui est visible change. L’organisation regarde, elle ne modifie jamais rien.</p>
    </form>}
  </section>;
}

function Foot({busy, action, danger, onClose}: {busy: boolean; action: string; danger?: boolean; onClose: () => void}) {
  return <div className="es-modal-foot"><button type="button" className="es-btn es-btn-ghost" onClick={onClose}>Annuler</button>
    <OnlineActionButton className={`es-btn ${danger ? 'es-btn-danger' : 'es-btn-primary'}`} disabled={busy}>{busy ? 'Un instant…' : action}</OnlineActionButton></div>;
}

function Choices<T extends string>({legend, name, options, value, onChange}: {legend: string; name: string; options: [T, string, string][]; value: T | ''; onChange: (v: T) => void}) {
  return <fieldset><legend>{legend}</legend><ul className="or-choices">{options.map(([code, label, hint]) => <li key={code}><label>
    <input type="radio" name={name} checked={value === code} onChange={() => onChange(code)}/><span>{label}<small>{hint}</small></span></label></li>)}</ul></fieldset>;
}

function DescriptionDialog({token, initial, onClose, onDone}: {token: string; initial?: OrganisationSheet; onClose: () => void; onDone: (id: string) => void}) {
  const [v, setV] = useState<Description>({name: initial?.name ?? '', kind: initial?.kind ?? ('' as OrganisationKind), contact_name: initial?.contact_name ?? '', contact_phone: initial?.contact_phone ?? '', contact_email: initial?.contact_email ?? ''});
  const [key] = useState(() => crypto.randomUUID()); const [id, setId] = useState('');
  const {busy, error, setError, act} = useAct(() => undefined);
  useEffect(() => { if (id) onDone(id); }, [id]);
  const text = (k: 'name' | 'contact_name' | 'contact_phone' | 'contact_email', label: string, more: React.InputHTMLAttributes<HTMLInputElement> = {}) => <div className="sc-field"><label htmlFor={`or-${k}`}>{label}</label>
    <input id={`or-${k}`} value={v[k]} onChange={e => setV({...v, [k]: e.target.value})} {...more}/></div>;
  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (v.name.trim().length < 2) { setError('Écrivez le nom de l’organisation.'); return; }
    if (!v.kind) { setError('Choisissez le type de l’organisation.'); return; }
    void act(async () => { if (initial) { await updateOrganisation(token, initial.id, initial.version, v); setId(initial.id); } else setId((await createOrganisation(token, key, v)).id); }, initial ? 'Organisation mise à jour' : 'Organisation créée');
  }
  return <Modal title={initial ? 'Modifier l’organisation' : 'Nouvelle organisation'} subtitle={initial ? initial.code : 'Vous rattacherez ses écoles ensuite.'} onClose={onClose} wide>
    <form className="sc-form" onSubmit={submit} onChange={() => setError('')} noValidate>
      <fieldset><legend>Organisation</legend>{text('name', 'Nom *', {maxLength: 160, placeholder: 'Ex. : Groupe scolaire Espoir'})}</fieldset>
      <Choices legend="Type *" name="or-kind" options={KINDS} value={v.kind} onChange={kind => setV({...v, kind})}/>
      {initial && v.kind !== initial.kind && <p className="sc-hint">Changer le type ferme aussitôt ce que ce type ne peut pas voir. Rien ne s’ouvre tout seul.</p>}
      <fieldset><legend>Contact (facultatif)</legend>{text('contact_name', 'Nom', {maxLength: 180})}
        <div className="sc-form-row">{text('contact_phone', 'Téléphone', {inputMode: 'tel', maxLength: 24, placeholder: '081 234 5678'})}{text('contact_email', 'E-mail', {type: 'email', maxLength: 320})}</div></fieldset>
      <Refused error={error}/><Foot busy={busy} action={initial ? 'Enregistrer' : 'Créer l’organisation'} onClose={onClose}/>
    </form></Modal>;
}

function AttachDialog({token, id, name, onClose, onDone}: {token: string; id: string; name: string; onClose: () => void; onDone: () => void}) {
  const [q, setQ] = useState(''); const [rows, setRows] = useState<FreeSchool[] | null>(null); const [picked, setPicked] = useState<FreeSchool | null>(null);
  const {busy, error, setError, act} = useAct(onDone);
  useEffect(() => {
    const ctl = new AbortController();
    const wait = window.setTimeout(() => freeSchools(token, q, ctl.signal).then(r => setRows(r.items)).catch(e => { if (!ctl.signal.aborted) setError(friendlyError(e)); }), q ? 250 : 0);
    return () => { window.clearTimeout(wait); ctl.abort(); };
  }, [token, q]);
  if (picked) return <Modal title="Rattacher cette école ?" subtitle={`${picked.name} · ${picked.code}`} onClose={onClose}>
    <form className="sc-form" onSubmit={e => { e.preventDefault(); void act(() => attachSchool(token, id, picked.id), 'École rattachée'); }}>
      <p className="sc-hint">{name} verra de cette école ce que ses réglages permettent. L’école garde sa gestion et ses données. Sa direction est prévenue.</p>
      <Refused error={error}/><Foot busy={busy} action="Rattacher" onClose={() => setPicked(null)}/></form></Modal>;
  return <Modal title="Rattacher une école" subtitle="Seules les écoles sans organisation sont proposées." onClose={onClose}>
    <label className="or-search"><NavGlyph g="search" size={16}/><input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="Nom, code ou ville" aria-label="Chercher une école"/></label>
    <Refused error={error}/>{!rows && !error && <Loading/>}
    {rows?.length === 0 && <p className="sc-muted">Aucune école libre ne correspond.</p>}
    <ul className="or-list or-pick">{rows?.map(s => <li key={s.id}><button type="button" className="or-open-row" onClick={() => setPicked(s)}><span className="or-ico" aria-hidden="true"><NavGlyph g="school" size={18}/></span>
      <span className="or-txt"><b>{s.name}</b><small>{[s.code, place(s)].filter(Boolean).join(' · ')}</small></span><NavGlyph g="chevronRight" size={18}/></button></li>)}</ul>
  </Modal>;
}

function MemberDialog({token, id, name, onClose, onDone}: {token: string; id: string; name: string; onClose: () => void; onDone: () => void}) {
  const [v, setV] = useState({full_name: '', email: '', role: 'RESPONSIBLE' as OrganisationRole}); const [key] = useState(() => crypto.randomUUID());
  const [added, setAdded] = useState<{full_name: string; temporary_password: string | null} | null>(null);
  const {busy, error, setError, act} = useAct(() => undefined);
  if (added) return <Modal title="Personne ajoutée" onClose={onDone}>
    {added.temporary_password ? <OneTimeSecret value={added.temporary_password} who={added.full_name}/>
      : <p className="sc-hint">{added.full_name} a déjà un compte EduSync : même adresse, même mot de passe. L’organisation apparaît dans « Changer d’espace ».</p>}
    <div className="es-modal-foot"><button type="button" className="es-btn es-btn-primary" onClick={onDone}>Terminé</button></div></Modal>;
  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (v.full_name.trim().length < 2 || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email.trim())) { setError('Écrivez le nom et une adresse e-mail complète.'); return; }
    void act(async () => setAdded(await addMember(token, id, key, {...v, full_name: v.full_name.trim(), email: v.email.trim()})));
  }
  return <Modal title="Ajouter une personne" subtitle={name} onClose={onClose}>
    <form className="sc-form" onSubmit={submit} onChange={() => setError('')} noValidate>
      <div className="sc-field"><label htmlFor="or-m-name">Nom complet *</label><input id="or-m-name" value={v.full_name} maxLength={180} onChange={e => setV({...v, full_name: e.target.value})}/></div>
      <div className="sc-field"><label htmlFor="or-m-mail">Adresse e-mail *</label><input id="or-m-mail" type="email" value={v.email} maxLength={320} onChange={e => setV({...v, email: e.target.value})}/>
        <small className="sc-hint">Si cette personne travaille déjà dans une école, mettez la même adresse : elle garde un seul compte.</small></div>
      <Choices legend="Rôle *" name="or-role" options={ROLES} value={v.role} onChange={role => setV({...v, role})}/>
      <Refused error={error}/><Foot busy={busy} action="Ajouter" onClose={onClose}/>
    </form></Modal>;
}

function ReasonDialog({title, explain, action, danger, run, onClose, onDone}: {title: string; explain: string; action: string; danger?: boolean; run: (reason: string) => Promise<unknown>; onClose: () => void; onDone: () => void}) {
  const [reason, setReason] = useState(''); const {busy, error, setError, act} = useAct(onDone);
  return <Modal title={title} onClose={onClose}>
    <form className="sc-form" noValidate onChange={() => setError('')} onSubmit={e => { e.preventDefault(); if (reason.trim().length < 5) { setError('Écrivez le motif en quelques mots.'); return; } void act(() => run(reason.trim()), 'C’est fait'); }}>
      <p className="sc-hint">{explain}</p>
      <div className="sc-field"><label htmlFor="or-reason">Motif *</label><textarea id="or-reason" rows={3} maxLength={500} value={reason} onChange={e => setReason(e.target.value)}/></div>
      <Refused error={error}/><Foot busy={busy} action={action} danger={danger} onClose={onClose}/>
    </form></Modal>;
}
