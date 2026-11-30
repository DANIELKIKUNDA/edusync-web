// « Installer EduSync » (propriétaire, 30/11/2026, passe mobile) : sur Android / Chrome, le navigateur propose d'installer
// l'application (icône sur l'écran d'accueil, plein écran, hors ligne). On garde l'invitation du navigateur et on l'offre
// au moment choisi par l'utilisateur, depuis son menu ; rien ne s'affiche quand l'installation n'est pas possible.
import {useEffect, useState} from 'react';

type InstallEvent = Event & {prompt: () => Promise<void>; userChoice: Promise<{outcome: 'accepted' | 'dismissed'}>};
let deferred: InstallEvent | null = null;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach(f => f());

if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); deferred = e as InstallEvent; notify(); });
  window.addEventListener('appinstalled', () => { deferred = null; notify(); });
}

export function canInstall(): boolean { return deferred !== null; }

export async function installApp(): Promise<'accepted' | 'dismissed' | 'unavailable'> {
  const e = deferred;
  if (!e) return 'unavailable';
  await e.prompt();
  const choice = await e.userChoice.catch(() => ({outcome: 'dismissed' as const}));
  deferred = null; notify();
  return choice.outcome;
}

export function useInstallPrompt(): boolean {
  const [available, setAvailable] = useState(canInstall());
  useEffect(() => { const f = () => setAvailable(canInstall()); listeners.add(f); f(); return () => { listeners.delete(f); }; }, []);
  return available;
}
