// What the « Synchronisation » screen says, in plain words (owner, 31/12/2026, robot hors connexion). Pure: tested alone.
import type {SyncInstallation} from './api';

export type SyncStatus = {devices_pending?: number; devices_oldest_pending_at?: string | null; devices_refused?: number; as_of?: string;
  offline_cash_holders?: number; finance_offline_enabled_by_default?: boolean};
const FRESH_MS = 2 * 60_000;
const hour = (v: string) => new Date(v).toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'});
const when = (v: string, now: number) => now - new Date(v).getTime() < 20 * 3600_000 ? hour(v)
  : new Date(v).toLocaleString('fr-FR', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});

/** Never « Tout est synchronisé » from an old copy: offline, the screen says how old its news are. */
export function headline(s: SyncStatus | null, onDevice: {pending: number; conflicts: number}, online: boolean, now = Date.now()): {tone: 'ok' | 'warn' | 'info'; text: string} {
  if (onDevice.conflicts) return {tone: 'warn', text: `${onDevice.conflicts} opération(s) de cet appareil à vérifier`};
  if (!s?.as_of) return {tone: 'info', text: online ? 'Vérification…' : 'Hors connexion : état du serveur inconnu'};
  const stale = !online || now - new Date(s.as_of).getTime() > FRESH_MS;
  if (s.devices_refused) return {tone: 'warn', text: `${s.devices_refused} opération(s) refusée(s) à régler${stale ? ` · nouvelles de ${when(s.as_of, now)}` : ''}`};
  if (stale) return {tone: 'info', text: `Dernières nouvelles du serveur : ${when(s.as_of, now)}${onDevice.pending ? ` · ${onDevice.pending} en attente sur cet appareil` : ''}`};
  const waiting = (s.devices_pending ?? 0) + onDevice.pending;
  return waiting ? {tone: 'info', text: `${s.devices_pending ?? 0} opération(s) en attente sur les appareils de l’école`} : {tone: 'ok', text: 'Tout est synchronisé'};
}

export function installationState(i: SyncInstallation, now = Date.now()): {tone: 'bad' | 'warn' | 'ready' | ''; text: string} {
  if (i.state === 'REFUSED') return {tone: 'bad', text: `${i.open_refusals} refus à régler`};
  if (i.state === 'SILENT') return {tone: 'warn', text: `${i.pending} en attente · sans nouvelles depuis ${when(i.reported_at, now)}`};
  if (i.state === 'WAITING') return {tone: 'warn', text: `${i.pending} en attente${i.oldest_pending_at ? ` depuis ${when(i.oldest_pending_at, now)}` : ''}`};
  return {tone: 'ready', text: 'À jour'};
}

/** The real setting: who in THIS school may collect cash without network (the right « Encaisser CASH hors connexion »). */
export function offlineCash(s: SyncStatus | null): {value: string; hint: string} {
  const n = s?.offline_cash_holders;
  if (n === undefined) return {value: '—', hint: 'Réglage inconnu'};
  return n ? {value: 'Autorisée', hint: `${n} personne(s) peuvent encaisser en espèces sans internet`}
    : {value: 'Fermée', hint: 'Personne ne peut encaisser sans internet dans cette école'};
}
