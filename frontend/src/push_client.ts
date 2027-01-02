// Push on this device (PUSH_FCM_INTEGRATION.md). Firebase Messaging is loaded on demand, only after an explicit
// "Activer les notifications" action: the browser permission prompt is never shown at page load. The registration
// token is obtained with the existing EduSync service worker (/sw.js) — no second service worker — and sent once to
// the server, which stores it encrypted. The token is never kept in localStorage or shown on screen.
import {pushConfig, pushRevoke, pushSubscribe} from './messaging_api';
import {fcmToken, pushSupport} from './platform/fcm';
import {UserFacingError} from './platform/errors';
export {pushSupport, type PushSupport} from './platform/fcm';

export const PUSH_ACTIVATION_MESSAGE = 'Impossible d’activer les notifications sur cet appareil. Vérifiez votre connexion ou les autorisations de notification, puis réessayez.';

/** What stopped the activation, in words that say what to do. */
const WHY: Record<string, string> = {
  support: 'Ce navigateur ne gère pas les notifications. Sur iPhone, ajoutez d’abord EduSync à l’écran d’accueil.',
  permission: 'Votre téléphone refuse les notifications d’EduSync. Autorisez-les dans les réglages du téléphone, puis réessayez.',
  'device-registration': 'EduSync n’a pas pu enregistrer cet appareil. Réessayez dans un instant.',
};

const LOCAL_KEY = 'edusync.push.subscription';     // only the server-side subscription id, never the token

function deviceLabel(): {label: string; platform: string; browser: string} {
  const ua = navigator.userAgent;
  const platform = /Android/i.test(ua) ? 'android' : /iPhone|iPad/i.test(ua) ? 'ios' : /Windows/i.test(ua) ? 'windows' : /Mac/i.test(ua) ? 'macos' : 'other';
  const browser = /Edg\//.test(ua) ? 'edge' : /Chrome\//.test(ua) ? 'chrome' : /Firefox\//.test(ua) ? 'firefox' : /Safari\//.test(ua) ? 'safari' : 'other';
  return {label: `${browser} · ${platform}`, platform, browser};
}

function remember(scope: string, id: string | null) {
  try { if (id) localStorage.setItem(`${LOCAL_KEY}:${scope}`, id); else localStorage.removeItem(`${LOCAL_KEY}:${scope}`); } catch { /* private mode */ }
}
export function rememberedSubscription(scope: string): string | null {
  try { return localStorage.getItem(`${LOCAL_KEY}:${scope}`); } catch { return null; }
}

function ringsElsewhere(): boolean {
  try { return Object.keys(localStorage).some(k => k.startsWith(`${LOCAL_KEY}:`)); } catch { return false; }
}

/** Explicit user action: permission prompt, token, registration on the server. `scope` = school id or "platform". */
export async function enablePush(token: string, scope: string, platform = false): Promise<{id: string; simulated: boolean}> {
  let stage = 'support';
  try {
  const support = pushSupport();
  if (!support.supported) throw new Error(support.reason);
  stage = 'configuration';
  const cfg = await pushConfig(token, platform);
  if (cfg.provider === 'disabled') throw new Error('Les notifications push ne sont pas activées sur la plateforme');
  stage = 'permission';
  const permission = Notification.permission === 'granted' ? 'granted' : await Notification.requestPermission();
  if (permission !== 'granted') throw new Error('Autorisation refusée : réactivez les notifications dans les réglages du navigateur');
  // Development only: the server refuses the fake provider in staging / production.
  stage = 'firebase-token';
  const deviceToken = cfg.provider === 'fake' ? `fcm-dev-${crypto.randomUUID()}${crypto.randomUUID()}` : await fcmToken(cfg);
  const d = deviceLabel();
  stage = 'device-registration';
  const sub = await pushSubscribe(token, {provider: 'FCM', endpoint: deviceToken, device_label: d.label, platform: d.platform, browser: d.browser}, platform);
  remember(scope, sub.id);
  return {id: sub.id, simulated: cfg.provider === 'fake'};
  } catch {
    // Never log Firebase errors: they may contain request URLs, keys or tokens.
    console.warn('[EduSync] PUSH_ACTIVATION_FAILED', {stage});
    throw new UserFacingError(WHY[stage] ?? PUSH_ACTIVATION_MESSAGE, 'PUSH_ACTIVATION_FAILED');
  }
}

/** Stops push on this device only (other devices of the account keep receiving). Also called at sign-out. */
export async function disablePush(token: string, scope: string, platform = false): Promise<void> {
  const id = rememberedSubscription(scope);
  // Keep the identifier until the server confirms revocation. A network error
  // must not make the UI claim that a still-active device has been removed.
  if (id) await pushRevoke(token, id, platform);
  remember(scope, null);
  if (ringsElsewhere()) return;            // the same token still serves another space of this person
  try {
    const cfg = await pushConfig(token, platform);
    if (cfg.provider === 'fcm' && cfg.web_config) {
      const [{getApps}, {getMessaging, deleteToken}] = await Promise.all([import('@firebase/app'), import('@firebase/messaging')]);
      const app = getApps()[0];
      if (app) await deleteToken(getMessaging(app)).catch(() => undefined);
    }
  } catch { /* best effort: the server-side revocation already happened */ }
}
