/* When does EduSync send somebody back to the sign-in? (owner, 2026-12-28: « EduSync doit toujours s'ouvrir »)
   Only when the server CONFIRMED that the access was withdrawn. A network, a delay, an update or a lost cookie never does:
   the app stays open on what the device knows and discreetly proposes to reconnect. This is the only place that decides. */
export type RefusalCode='COOKIE_MISSING'|'SESSION_NOT_FOUND'|'SESSION_REVOKED'|'PASSWORD_CHANGED'|'ACCOUNT_DISABLED'|'ACCESS_CHANGED'|'SCHOOL_SUSPENDED'|'MFA_REQUIRED';

const WITHDRAWN:Partial<Record<string,string>>={
  SESSION_REVOKED:'Cet appareil a été déconnecté. Reconnectez-vous pour retrouver votre espace.',
  PASSWORD_CHANGED:'Votre mot de passe a été changé. Reconnectez-vous avec le nouveau.',
  ACCOUNT_DISABLED:'Votre compte a été désactivé. Contactez l’administrateur de votre école.',
  ACCESS_CHANGED:'Votre accès a été modifié par l’administrateur. Reconnectez-vous.',
  SCHOOL_SUSPENDED:'L’accès de votre école est suspendu pour le moment. Contactez la direction de votre école.',
  MFA_REQUIRED:'Pour protéger votre compte, reconnectez-vous avec votre code de sécurité.',
};

/** Code of a refused renewal. An answer without a known code proves nothing: it is treated as an unknown session. */
export function refusalCode(body:unknown):RefusalCode{
  const code=String((body as {detail?:{code?:unknown}}|null)?.detail?.code??'');
  return Object.hasOwn(WITHDRAWN,code)||code==='COOKIE_MISSING'?code as RefusalCode:'SESSION_NOT_FOUND';
}
export const isWithdrawn=(code:RefusalCode)=>Object.hasOwn(WITHDRAWN,code);
export const refusalSentence=(code:RefusalCode)=>WITHDRAWN[code]??'';
export async function readRefusal(response:Response):Promise<RefusalCode>{
  return refusalCode(await response.clone().json().catch(()=>null));
}
