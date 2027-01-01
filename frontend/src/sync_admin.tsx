import {DeviceOutbox} from './offline/device_outbox';
// Synchronisation & appareils (administrator finishing pass 2026-10-24) — same data and capabilities as before
// (sync.status.read, sync.device.register / revoke, sync.conflicts.read / resolve), explained in plain French:
// what waits to be sent, which devices are trusted, which cases need a decision. Every count card opens its section.
import React, {useEffect, useRef, useState} from 'react';
import {toast} from 'sonner';
import {auditActionLabel} from './platform/labels';
import {confirmAction} from './platform/dialogs';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {syncConflicts, syncDeviceRegister, syncDeviceRevoke, syncDevices, syncAskAuthorization, syncAuthorizeInstallation, syncInstallations, syncPendingOutbox, syncRefusals, syncResolveConflict, syncReviewConflicts, syncStatus, type SyncCursor, type SyncInstallation, type SyncRefusal} from './api';
import {authorizedDevice, deviceLabel, installationId, rememberAuthorizedDevice} from './offline/device_report';
import {subscribeOutbox, type OutboxState} from './offline/outbox';
import {knownContext} from './platform/offline_session';
import {headline, installationState, offlineCash} from './sync_view';
import './sync_admin.css';

type Props = {token: string; permissions: string[]};
const has = (p: string[], c: string) => p.includes(c);

export function ago(v?: string | null): string {
  if (!v) return 'jamais';
  const s = Math.round((Date.now() - new Date(v).getTime()) / 1000);
  if (Number.isNaN(s)) return '—';
  if (s < 60) return 'à l’instant';
  if (s < 3600) return `il y a ${Math.round(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.round(s / 3600)} h`;
  if (s < 86400 * 30) return `il y a ${Math.round(s / 86400)} j`;
  return new Date(v).toLocaleDateString('fr-FR', {day: 'numeric', month: 'short', year: 'numeric'});
}
const platformLabel = (p?: string) => ({WEB: 'Navigateur', ANDROID: 'Android', IOS: 'iPhone / iPad', WINDOWS: 'Windows', DESKTOP: 'Ordinateur'} as Record<string, string>)[p ?? ''] ?? (p || 'Appareil');
const ref = (type: string, id: string) => `${auditActionLabel(type)} · ${String(id).slice(0, 8)}`;

export default function SyncAdminPage({token, permissions}: Props) {
  const [data, setData] = useState<any>({}); const [error, setError] = useState(''); const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(true);
  const [confCursor, setConfCursor] = useState<SyncCursor | undefined>(); const [outCursor, setOutCursor] = useState<SyncCursor | undefined>();
  const [arb, setArb] = useState<{id: string; decision: 'RESOLVED' | 'DISMISSED'; label: string} | null>(null); const [note, setNote] = useState('');
  const ctx = knownContext(); const scope = ctx?.kind === 'SCHOOL' ? `${ctx.session.school.id}:${ctx.session.user.id}` : '';
  const [onDevice, setOnDevice] = useState<OutboxState>({pending: 0, conflicts: 0, syncing: false});
  const [online, setOnline] = useState(typeof navigator === 'undefined' || navigator.onLine !== false);
  useEffect(() => { const off = subscribeOutbox(setOnDevice); const up = () => setOnline(true), down = () => setOnline(false);
    window.addEventListener('online', up); window.addEventListener('offline', down); return () => { off(); window.removeEventListener('online', up); window.removeEventListener('offline', down); }; }, []);
  const sections = {installations: useRef<HTMLElement>(null), devices: useRef<HTMLElement>(null), outbox: useRef<HTMLElement>(null), review: useRef<HTMLElement>(null), rejected: useRef<HTMLElement>(null)};
  const go = (k: keyof typeof sections) => sections[k].current?.scrollIntoView({behavior: 'smooth', block: 'start'});
  async function load() {
    try {
      setError('');
      const d: any = {status: await syncStatus(token)};
      if (has(permissions, 'sync.status.read')) { [d.devices, d.outbox, d.installations] = await Promise.all([syncDevices(token), syncPendingOutbox(token), syncInstallations(token)]); }
      if (has(permissions, 'sync.conflicts.read')) { [d.conflicts, d.review, d.refusals] = await Promise.all([syncConflicts(token), syncReviewConflicts(token), syncRefusals(token)]); }
      setConfCursor(d.conflicts?.next_cursor ? {at: d.conflicts.next_cursor.received_at, id: d.conflicts.next_cursor.id} : undefined);
      setOutCursor(d.outbox?.next_cursor ? {at: d.outbox.next_cursor.created_at, id: d.outbox.next_cursor.id} : undefined);
      setData(d);
    } catch (e) { setError(friendlyError(e)); } finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, [token]);
  async function moreConf() { if (!confCursor) return; try { setBusy(true); const n = await syncConflicts(token, confCursor); setData((d: any) => ({...d, conflicts: {...n, items: [...(d.conflicts?.items ?? []), ...(n.items ?? [])]}})); setConfCursor(n.next_cursor ? {at: n.next_cursor.received_at, id: n.next_cursor.id} : undefined); } catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); } }
  async function moreOut() { if (!outCursor) return; try { setBusy(true); const n = await syncPendingOutbox(token, outCursor); setData((d: any) => ({...d, outbox: {...n, items: [...(d.outbox?.items ?? []), ...(n.items ?? [])]}})); setOutCursor(n.next_cursor ? {at: n.next_cursor.created_at, id: n.next_cursor.id} : undefined); } catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); } }
  // One authorization per copy of the app (robot hors connexion, 31/12/2026: each click added another « appareil »).
  async function add() { try { setBusy(true); const out = await syncDeviceRegister(token, {label: `Navigateur EduSync · ${new Date().toLocaleDateString('fr-FR')}`, platform: 'WEB'}); if (scope && out?.id) rememberAuthorizedDevice(scope, out.id); toast.success('Cet appareil est maintenant autorisé'); await load(); } catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); } }
  async function authorize(x: SyncInstallation) {
    if (!await confirmAction({title: `Autoriser « ${x.label} » ?`, message: `${x.member ?? 'Ce membre'} pourra travailler sur cet appareil comme appareil de confiance de l’école. Vous pourrez le révoquer à tout moment ; l’autorisation est inscrite au journal.`, confirmLabel: 'Autoriser l’appareil'})) return;
    try { setBusy(true); await syncAuthorizeInstallation(token, x.installation_id, x.user_id); toast.success('Appareil autorisé'); await load(); } catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  async function revoke(id: string, label: string) {
    if (!await confirmAction({title: `Révoquer « ${label} » ?`, message: 'Il ne sera plus compté parmi les appareils de confiance de l’école. Les opérations déjà reçues restent enregistrées. À faire en cas de perte, de vol ou de départ d’un agent.', confirmLabel: 'Révoquer l’appareil', danger: true})) return;
    try { setBusy(true); await syncDeviceRevoke(token, id); if (scope && authorizedDevice(scope) === id) rememberAuthorizedDevice(scope, null); toast.success('Appareil révoqué'); await load(); } catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  async function resolve() {
    if (!arb) return; if (note.trim().length < 5) { toast.error('Justification obligatoire (5 caractères minimum)'); return; }
    try { setBusy(true); await syncResolveConflict(token, arb.id, {decision: arb.decision, note: note.trim()}); toast.success('Décision enregistrée dans le journal'); setArb(null); setNote(''); await load(); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  const devices: any[] = data.devices?.items ?? []; const activeDevices = devices.filter(x => !x.revoked_at);
  const outbox: any[] = data.outbox?.items ?? []; const review: any[] = data.review?.items ?? []; const rejected: any[] = data.conflicts?.items ?? [];
  const installations: SyncInstallation[] = data.installations?.items ?? []; const refusals: SyncRefusal[] = data.refusals?.items ?? [];
  const head = loading ? {tone: 'info' as const, text: 'Vérification…'} : headline(data.status ?? null, onDevice, online);
  const cash = offlineCash(data.status ?? null);
  const mine = scope ? authorizedDevice(scope) : null; const thisAuthorized = !!mine && activeDevices.some(x => x.id === mine);
  return <div className="syncAdmin syncPremium">
    <DeviceOutbox/>
    <header className="syncHero">
      <span className="syncHeroIcon" aria-hidden="true"><NavGlyph g="sync" size={26}/></span>
      <div><small>Fonctionnement hors connexion</small><h2>Synchronisation &amp; appareils</h2>
        <p>Sans Internet, EduSync garde les opérations sur l’appareil et les envoie au serveur dès le retour du réseau. Ici, vous voyez ce qui attend d’être envoyé, les appareils autorisés de l’école et les rares cas qui demandent votre décision.</p></div>
      <div className={`syncHealth ${head.tone === 'ok' ? 'ok' : head.tone === 'warn' ? 'warn' : ''}`} role="status">
        <NavGlyph g={head.tone === 'warn' ? 'alert' : head.tone === 'ok' ? 'checkCircle' : 'sync'} size={18}/>
        <span>{head.text}</span>
      </div>
    </header>
    {permissions.includes('finance.checkout.offline_cash') && !mine && <AskAuthorization token={token} online={online} onAuthorized={() => void load()}/>}
    {error && <div className="error" role="alert">{error}</div>}
    <div className="syncKpis">
      <Kpi icon="cloudUp" value={data.status?.devices_pending ?? '—'} label="En attente d’envoi sur les appareils" hint={data.status?.devices_oldest_pending_at ? `La plus ancienne : ${ago(data.status.devices_oldest_pending_at)}` : 'Opérations gardées sans réseau'} onClick={has(permissions, 'sync.status.read') ? () => go('installations') : undefined}/>
      <Kpi icon="device" value={data.status?.active_devices ?? activeDevices.length} label="Appareils autorisés" hint="Ordinateurs et téléphones de l’école" onClick={has(permissions, 'sync.status.read') ? () => go('devices') : undefined}/>
      <Kpi icon="alert" value={data.status?.devices_refused ?? refusals.length} label="Refus à régler" hint="Refusées par le serveur au retour du réseau" tone={(data.status?.devices_refused ?? refusals.length) ? 'warn' : undefined} onClick={has(permissions, 'sync.conflicts.read') ? () => go('rejected') : undefined}/>
      <Kpi icon="shield" value={cash.value} label="Caisse hors connexion" hint={cash.hint}/>
    </div>

    {has(permissions, 'sync.status.read') && <section className="syncCard" ref={sections.installations}>
      <div className="syncCardHead"><span className="syncCardIcon"><NavGlyph g="device" size={18}/></span><div><h3>Ce que gardent les appareils</h3><p>Chaque téléphone ou ordinateur dit, dès qu’il a du réseau, combien d’opérations il garde encore et lesquelles le serveur a refusées.</p></div></div>
      {installations.length === 0 ? <Empty icon="checkCircle" ok title="Aucun appareil n’a encore donné de nouvelles" text="Ils apparaissent ici après leur première synchronisation."/>
        : <ul className="syncList">{installations.map(x => { const st = installationState(x); return <li key={`${x.installation_id}-${x.user_id}`}><span><b>{x.label}{x.member ? ` · ${x.member}` : ''}</b><small>{x.device_id ? 'Appareil autorisé · ' : ''}nouvelles {ago(x.reported_at)}{x.last_sync_at ? ` · dernière synchronisation ${ago(x.last_sync_at)}` : ''}</small></span><em className={`pill ${st.tone}`}>{st.text}</em>{!x.device_id && has(permissions, 'sync.device.register') && <button type="button" className="softBtn" disabled={busy} onClick={() => void authorize(x)}>Autoriser</button>}</li>; })}</ul>}
    </section>}

    {has(permissions, 'sync.status.read') && <section className="syncCard" ref={sections.devices}>
      <div className="syncCardHead"><span className="syncCardIcon"><NavGlyph g="device" size={18}/></span><div><h3>Appareils autorisés</h3><p>Les ordinateurs et téléphones de confiance de l’école. Révoquez un appareil perdu, volé ou rendu par un agent.</p></div>
        {has(permissions, 'sync.device.register') && (thisAuthorized ? <em className="pill ready">Cet appareil est autorisé</em> : <button className="primaryBtn" disabled={busy} onClick={() => void add()}><NavGlyph g="plus" size={15}/> Autoriser cet appareil</button>)}</div>
      {devices.length === 0 ? <Empty icon="device" title="Aucun appareil enregistré" text="Autorisez les ordinateurs de la caisse et du secrétariat pour qu’ils puissent travailler sans Internet."/>
        : <div className="deviceGrid">{devices.map(x => <article key={x.id} className={`deviceCard ${x.revoked_at ? 'revoked' : ''}`}>
          <span className="deviceIcon" aria-hidden="true"><NavGlyph g={x.platform === 'ANDROID' || x.platform === 'IOS' ? 'phone' : 'monitor'} size={20}/></span>
          <div><b>{x.label || 'Appareil'}</b><small>{platformLabel(x.platform)} · actif {ago(x.last_seen_at)}</small></div>
          <em className={`pill ${x.revoked_at ? '' : 'ready'}`}>{x.revoked_at ? 'Révoqué' : 'Autorisé'}</em>
          {!x.revoked_at && has(permissions, 'sync.device.revoke') && <button className="linkBtn danger" disabled={busy} onClick={() => void revoke(x.id, x.label || 'Appareil')}>Révoquer</button>}
        </article>)}</div>}
    </section>}

    {has(permissions, 'sync.status.read') && <section className="syncCard" ref={sections.outbox}>
      <div className="syncCardHead"><span className="syncCardIcon"><NavGlyph g="cloudUp" size={18}/></span><div><h3>Envois du serveur en attente</h3><p>Messages et notifications que le serveur doit encore transmettre. Elles partent automatiquement ; les opérations des appareils sont plus haut.</p></div></div>
      {outbox.length === 0 ? <Empty icon="checkCircle" ok title="Rien en attente" text="Toutes les opérations ont été transmises."/>
        : <ul className="syncList">{outbox.map(x => <li key={x.id}><span><b>{auditActionLabel(x.event_type)}</b><small>{ref(x.aggregate_type, x.aggregate_id)} · {ago(x.created_at)}</small></span><em className="pill">{x.attempts ? `${x.attempts} tentative(s)` : 'En file'}</em></li>)}</ul>}
      {outCursor && <button className="softBtn" disabled={busy} onClick={() => void moreOut()}>Afficher plus</button>}
    </section>}

    {has(permissions, 'sync.conflicts.read') && <>
      <section className="syncCard" ref={sections.review}>
        <div className="syncCardHead"><span className="syncCardIcon warn"><NavGlyph g="alert" size={18}/></span><div><h3>Cas à arbitrer</h3><p>Une même donnée a été modifiée sur deux appareils pendant une coupure. Choisissez de valider la version reçue ou de classer le cas ; votre décision est inscrite au journal.</p></div></div>
        {review.length === 0 ? <Empty icon="checkCircle" ok title="Aucun cas à arbitrer" text="Les synchronisations se sont faites sans conflit."/>
          : <ul className="syncList">{review.map(x => <li key={x.id}><span><b>{ref(x.aggregate_type, x.aggregate_id)}</b><small>Version attendue {x.expected_version ?? '—'} · version trouvée {x.actual_version ?? '—'} · {ago(x.created_at)}</small></span>
            {has(permissions, 'sync.conflicts.resolve') ? <span className="syncActions"><button className="primaryBtn" disabled={busy} onClick={() => { setArb({id: x.id, decision: 'RESOLVED', label: ref(x.aggregate_type, x.aggregate_id)}); setNote(''); }}>Valider</button>
              <button className="softBtn" disabled={busy} onClick={() => { setArb({id: x.id, decision: 'DISMISSED', label: ref(x.aggregate_type, x.aggregate_id)}); setNote(''); }}>Classer</button></span> : <em className="pill">Lecture seule</em>}</li>)}</ul>}
      </section>
      <section className="syncCard" ref={sections.rejected}>
        <div className="syncCardHead"><span className="syncCardIcon"><NavGlyph g="info" size={18}/></span><div><h3>Opérations refusées</h3><p>Opérations hors connexion que le serveur a refusées (règle non respectée, donnée déjà changée). Elles n’ont rien modifié ; l’agent concerné doit refaire l’opération en ligne.</p></div></div>
        {refusals.length === 0 && rejected.length === 0 ? <Empty icon="checkCircle" ok title="Aucune opération refusée" text="Le serveur a accepté toutes les opérations reçues."/> : null}
        {refusals.length > 0 && <ul className="syncList">{refusals.map(x => <li key={`${x.installation_id}-${x.operation_key}`} className="bad"><span><b>{x.label}</b><small>{x.member ?? 'Membre'} · {x.device} · {x.made_at ? `faite ${ago(x.made_at)}` : ''} · refusée : {x.reason}</small></span><em className="pill bad">À régler sur l’appareil</em></li>)}</ul>}
        {rejected.length > 0 && <ul className="syncList">{rejected.map(x => <li key={x.id}><span><b>{auditActionLabel(x.operation_type)}</b><small>{ref(x.aggregate_type, x.aggregate_id)} · {ago(x.received_at)}</small></span><em className="pill">{x.status}</em></li>)}</ul>}
        {confCursor && <button className="softBtn" disabled={busy} onClick={() => void moreConf()}>Afficher plus</button>}
      </section>
    </>}

    {arb && <div className="wizardBackdrop"><div className="accountSecurityDialog" role="dialog" aria-modal="true" aria-label="Arbitrer le cas">
      <div className="modalHead"><div><h3>{arb.decision === 'RESOLVED' ? 'Valider la version reçue' : 'Classer le cas'}</h3><p>{arb.label} — décision définitive, inscrite au journal.</p></div><button type="button" aria-label="Fermer" onClick={() => setArb(null)}>×</button></div>
      <label>Justification *<textarea value={note} onChange={e => setNote(e.target.value)} rows={4} autoFocus placeholder="Ex. vérifié avec le caissier, la version reçue est la bonne."/></label>
      <div className="modalActions"><button className="ghost" onClick={() => setArb(null)}>Annuler</button><button disabled={busy || note.trim().length < 5} onClick={() => void resolve()}>{arb.decision === 'RESOLVED' ? 'Confirmer' : 'Classer le cas'}</button></div>
    </div></div>}
  </div>;
}

function Kpi({icon, value, label, hint, tone, onClick}: {icon: string; value: React.ReactNode; label: string; hint: string; tone?: 'warn'; onClick?: () => void}) {
  const body = <><span className="syncKpiIcon" aria-hidden="true"><NavGlyph g={icon} size={20}/></span><b>{value}</b><span className="syncKpiLabel">{label}</span><small>{hint}</small></>;
  return onClick ? <button type="button" className={`syncKpi ${tone ?? ''}`} onClick={onClick}>{body}</button> : <div className={`syncKpi ${tone ?? ''}`}>{body}</div>;
}
function Empty({icon, title, text, ok}: {icon: string; title: string; text: string; ok?: boolean}) {
  return <div className={`syncEmpty ${ok ? 'ok' : ''}`}><NavGlyph g={icon} size={22}/><b>{title}</b><small>{text}</small></div>;
}

/* « Cet appareil n’est pas encore autorisé » — with the action to ask for it (owner, 01/01/2027: « il n’y a pas une action
   qu’on peut effectuer pour demander »). The request alerts whoever may authorize devices (administrator, manager), at most
   once a day; the answer of the server is said as it is. */
function AskAuthorization({token, online, onAuthorized}: {token: string; online: boolean; onAuthorized: () => void}) {
  const key = 'edusync.sync.asked-at';
  const [askedAt, setAskedAt] = useState<string | null>(() => { try { return localStorage.getItem(key); } catch { return null; } });
  const [busy, setBusy] = useState(false);
  const today = new Date().toDateString();
  const askedToday = !!askedAt && new Date(askedAt).toDateString() === today;
  async function ask() {
    setBusy(true);
    try {
      const r = await syncAskAuthorization(token, installationId(), deviceLabel());
      if (r.authorized) { toast.success('Cet appareil est déjà autorisé par l’école.'); onAuthorized(); return; }
      const at = new Date().toISOString(); try { localStorage.setItem(key, at); } catch { /* private mode */ } setAskedAt(at);
      toast.success(r.told > 0 ? `Demande envoyée à ${r.told} personne${r.told > 1 ? 's' : ''} qui peu${r.told > 1 ? 'vent' : 't'} autoriser les appareils.` : 'Déjà demandé aujourd’hui : la demande attend dans leurs alertes.');
    } catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  }
  const time = askedAt ? new Date(askedAt).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'}) : '';
  return <div className="syncNotice syncAsk" role="note">
    <NavGlyph g="shield" size={16}/>
    <span>{askedToday ? `Demande envoyée aujourd’hui à ${time}. L’administrateur ou le gestionnaire l’autorise dans Synchronisation ; vos encaissements continuent en attendant.`
      : 'Cet appareil n’est pas encore autorisé par l’école. Vos encaissements continuent ; demandez à l’administrateur ou au gestionnaire de l’autoriser.'}</span>
    {/* once a day: the server keeps one request per device and day, a second tap would tell nobody */}
    {!askedToday && <button type="button" className="es-btn es-btn-primary" disabled={busy || !online} onClick={() => void ask()} title={online ? undefined : 'La demande part avec le réseau'}>
      {busy ? 'Envoi…' : online ? 'Demander l’autorisation' : 'Demander (avec le réseau)'}</button>}
  </div>;
}
