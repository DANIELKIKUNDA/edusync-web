// What this copy of the app keeps without network, told to the school (owner, 31/12/2026, robot hors connexion).
// The « Synchronisation » screen read only the server, which never sees an operation still on a phone: it showed 0 while a
// cashier's phone held payments, and a payment refused on replay stayed on that phone. Each installation now sends the
// snapshot of its own queue (pending, oldest, refusals with their reason) whenever the network is there. Telemetry only:
// never queued offline, never retried in a loop; the next snapshot replaces it.
import type {OutboxRequest} from './outbox';

const INSTALLATION_KEY = 'edusync.installation';
const deviceKey = (scope: string) => `edusync.device.${scope}`;

const store = () => { try { return window.localStorage; } catch { return null; } };

/** One id per copy of the app (browser or phone), kept across sign-ins. Not an authorization. */
export function installationId(): string {
  const s = store(); const known = s?.getItem(INSTALLATION_KEY);
  if (known && /^[0-9a-f-]{36}$/i.test(known)) return known;
  const id = crypto.randomUUID(); try { s?.setItem(INSTALLATION_KEY, id); } catch { /* private mode: a new id next time */ }
  return id;
}

/** The device the school authorized on this copy, for this member (« Autoriser cet appareil »). */
export function authorizedDevice(scope: string): string | null { return store()?.getItem(deviceKey(scope)) ?? null; }
export function rememberAuthorizedDevice(scope: string, id: string | null) {
  try { if (id) store()?.setItem(deviceKey(scope), id); else store()?.removeItem(deviceKey(scope)); } catch { /* optional */ }
}

/** A short name the administrator recognizes: « Téléphone Android · Chrome », « Ordinateur Windows · Edge ». */
export function deviceLabel(ua = typeof navigator !== 'undefined' ? navigator.userAgent : ''): string {
  const phone = /Android|iPhone|iPad|Mobile/i.test(ua);
  const os = /Android/i.test(ua) ? 'Android' : /iPhone|iPad/i.test(ua) ? 'iPhone' : /Windows/i.test(ua) ? 'Windows' : /Mac OS/i.test(ua) ? 'Mac' : /Linux/i.test(ua) ? 'Linux' : '';
  const browser = /Edg\//.test(ua) ? 'Edge' : /OPR\//.test(ua) ? 'Opera' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : 'Navigateur';
  return `${phone ? 'Téléphone' : 'Ordinateur'}${os ? ' ' + os : ''} · ${browser}`;
}

export type DeviceSnapshot = {label: string; pending: number; oldest_pending_at: string | null; last_sync_at: string | null; device_id: string | null;
  refusals: {operation_key: string; label: string; reason: string; made_at: string}[]};

/** The snapshot of THIS member's queue on this copy (pure: tested without a browser). */
export function snapshot(rows: OutboxRequest[], lastSync: number | undefined, deviceId: string | null, label: string): DeviceSnapshot {
  const pending = rows.filter(r => r.status === 'PENDING').sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  return {label, pending: pending.length, oldest_pending_at: pending[0]?.createdAt ?? null,
    last_sync_at: lastSync ? new Date(lastSync).toISOString() : null, device_id: deviceId,
    refusals: rows.filter(r => r.status === 'CONFLICT').slice(0, 200).map(r => ({operation_key: r.idempotencyKey, label: r.label,
      reason: r.lastError || 'Refusée par le serveur', made_at: r.createdAt}))};
}

/** Sends the snapshot; silent when the network is not there (the next one will say the same, fresher). */
export async function sendSnapshot(token: string, body: DeviceSnapshot, scope?: string): Promise<void> {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
  try {
    const r = await fetch(`/api/v1/sync/installations/${installationId()}/report`, {method: 'POST',
      headers: {'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    // The server is the authority on the link (authorized from the school's desk, or revoked): the copy follows it.
    if (scope && r.ok) { const out = await r.json().catch(() => null); if (out && 'device_id' in out) rememberAuthorizedDevice(scope, out.device_id ?? null); }
  } catch { /* offline or server unreachable: nothing to keep */ }
}
