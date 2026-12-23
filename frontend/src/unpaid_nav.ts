// « Qui n'a pas payé ? » en un clic (propriétaire, 29/11/2026) : depuis une carte ou une barre du graphique, la page
// Recouvrement s'ouvre directement sur la liste des élèves non en ordre, déjà filtrée (le mois cliqué, ou toutes les périodes échues).
import {setFinanceTarget} from './finance_nav';
export const UNPAID_KEY='edusync.recovery.unpaid';
export type UnpaidRequest={periodOrder?:number|null;currency?:'CDF'|'USD';view?:'families'|'disputes'};
/** How long the request stays valid. Measured offline on a phone (2026-12-02): the recovery page is mounted twice in a row
 *  (device copy, then offline state); the first mount consumed the request and the second fell back on « Suivi mensuel ».
 *  The request is now read by every mount during a few seconds, then forgotten. */
export const UNPAID_TTL_MS=5_000;
export function openUnpaid(req:UnpaidRequest={}){
  try{sessionStorage.setItem(UNPAID_KEY,JSON.stringify({...req,at:Date.now()}))}catch{/* optional browser storage */}
  if(typeof window!=='undefined')window.dispatchEvent(new CustomEvent('edusync:unpaid',{detail:req}));
  setFinanceTarget('recovery');
}
export function takeUnpaid(now=Date.now()):UnpaidRequest|null{
  try{const v=sessionStorage.getItem(UNPAID_KEY);if(!v)return null;
    const {at,...req}=JSON.parse(v);
    if(typeof at!=='number'||now-at>UNPAID_TTL_MS){sessionStorage.removeItem(UNPAID_KEY);return null}
    return req}catch{return null}
}
