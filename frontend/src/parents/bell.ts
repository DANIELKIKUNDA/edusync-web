// The notifications of this phone. The phone is known by the session: signing out silences it on the server too.
import type {FirebaseConfig} from '../platform/fcm';

export type BellConfig = FirebaseConfig & {provider: 'fcm' | 'fake' | 'disabled'};
const SINCE = 'edusync.parents.bell', WEEK = 7 * 86_400_000;

const since = () => { try { return Number(localStorage.getItem(SINCE)) || 0; } catch { return 0; } };
export const rings = () => since() > 0 && 'Notification' in window && Notification.permission === 'granted';
export const quiet = () => { try { localStorage.removeItem(SINCE); } catch { /* private mode */ } };
export const canRing = () => 'serviceWorker' in navigator && 'Notification' in window && 'PushManager' in window && Notification.permission !== 'denied';
/** The address of a phone may change: it is given again every week. */
export const isOld = () => rings() && Date.now() - since() > WEEK;

export async function ring(cfg: BellConfig, keep: (token: string) => Promise<void>): Promise<void> {
  if (Notification.permission !== 'granted' && await Notification.requestPermission() !== 'granted')
    throw new Error('Votre téléphone refuse les notifications. Autorisez EduSync Parents dans les réglages du téléphone.');
  let token: string;
  try { token = cfg.provider === 'fake' ? `essai-${crypto.randomUUID()}` : await (await import('../platform/fcm')).fcmToken(cfg); }
  catch { throw new Error('Les notifications n’ont pas pu s’ouvrir. Vérifiez Internet, puis réessayez.'); }
  await keep(token);
  try { localStorage.setItem(SINCE, String(Date.now())); } catch { /* private mode */ }
}
