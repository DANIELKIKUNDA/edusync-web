// The registration token of this device, for the staff's application and for the parents' one: each with its own service worker.
// Firebase is loaded on demand, only after an explicit action.
export type FirebaseConfig = {web_config: Record<string, string> | null; vapid_public_key: string | null};

export type PushSupport = {supported: boolean; permission: NotificationPermission | 'unsupported'; reason?: string};

export function pushSupport(): PushSupport {
  if (!('serviceWorker' in navigator) || !('Notification' in window) || !('PushManager' in window)) {
    return {supported: false, permission: 'unsupported', reason: 'Ce navigateur ne gère pas les notifications web (sur iPhone : ajoutez d’abord EduSync à l’écran d’accueil).'};
  }
  return {supported: true, permission: Notification.permission};
}

export async function fcmToken(cfg: FirebaseConfig): Promise<string> {
  if (!cfg.web_config || !cfg.vapid_public_key) throw new Error('Notifications : configuration Firebase incomplète sur la plateforme');
  const [{initializeApp, getApps}, {getMessaging, getToken, isSupported}] = await Promise.all([import('@firebase/app'), import('@firebase/messaging')]);
  if (!(await isSupported())) throw new Error('Ce navigateur ne permet pas les notifications Firebase');
  const app = getApps()[0] ?? initializeApp(cfg.web_config);
  const registration = await navigator.serviceWorker.ready;           // the existing EduSync service worker
  const token = await getToken(getMessaging(app), {vapidKey: cfg.vapid_public_key, serviceWorkerRegistration: registration});
  if (!token) throw new Error('Jeton de notification indisponible');
  return token;
}
