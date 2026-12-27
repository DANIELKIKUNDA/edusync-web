// The notifications of this phone, for one application. The phone is known by the session: signing out silences it on the server too.
import type {FirebaseConfig} from './fcm';

export type BellConfig = FirebaseConfig & {provider: 'fcm' | 'fake' | 'disabled'};
const WEEK = 7 * 86_400_000;
export const canRing = () => 'serviceWorker' in navigator && 'Notification' in window && 'PushManager' in window && Notification.permission !== 'denied';

/** `place` keeps, on this phone only, since when it rings; `app` is the name the settings of the phone show. */
export function phoneBell(place: string, app: string) {
  const since = () => { try { return Number(localStorage.getItem(place)) || 0; } catch { return 0; } };
  const rings = () => since() > 0 && 'Notification' in window && Notification.permission === 'granted';
  return {
    rings,
    quiet: () => { try { localStorage.removeItem(place); } catch { /* private mode */ } },
    /** The address of a phone may change: it is given again every week. */
    isOld: () => rings() && Date.now() - since() > WEEK,
    ring: async (cfg: BellConfig, keep: (token: string) => Promise<void>): Promise<void> => {
      if (Notification.permission !== 'granted' && await Notification.requestPermission() !== 'granted')
        throw new Error(`Votre téléphone refuse les notifications. Autorisez ${app} dans les réglages du téléphone.`);
      let token: string;
      try { token = cfg.provider === 'fake' ? `essai-${crypto.randomUUID()}` : await (await import('./fcm')).fcmToken(cfg); }
      catch { throw new Error('Les notifications n’ont pas pu s’ouvrir. Vérifiez Internet, puis réessayez.'); }
      await keep(token);
      try { localStorage.setItem(place, String(Date.now())); } catch { /* private mode */ }
    },
  };
}
