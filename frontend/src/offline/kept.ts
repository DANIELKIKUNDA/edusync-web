/* Étape 3, partie 2 (11/12/2026): an action of the Pédagogie made without network is kept on the device (outbox) and sent
   back later; the server checks every rule again then and refuses a double (« déjà proclamée », « déjà validée »). The
   screen says so plainly instead of acting as if it were already done. */
import {toast} from 'sonner';

export const wasKept = (out: unknown) => !!(out && typeof out === 'object' && (out as {offline_queued?: boolean}).offline_queued);
export function keptToast(what: string) {
  toast.message(`${what} : gardé sur l’appareil`, {description: 'Il sera envoyé dès le retour du réseau ; EduSync revérifie tout à ce moment-là.'});
}
