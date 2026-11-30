// « Qui n'a pas payé ? » en un clic (propriétaire, 29/11/2026) : depuis une carte ou une barre du graphique, la page
// Recouvrement s'ouvre directement sur la liste des élèves non en ordre, déjà filtrée (le mois cliqué, ou toutes les périodes échues).
import {setFinanceTarget} from './finance_nav';
export const UNPAID_KEY='edusync.recovery.unpaid';
export type UnpaidRequest={periodOrder?:number|null;currency?:'CDF'|'USD'};
export function openUnpaid(req:UnpaidRequest={}){
  try{sessionStorage.setItem(UNPAID_KEY,JSON.stringify(req))}catch{/* optional browser storage */}
  if(typeof window!=='undefined')window.dispatchEvent(new CustomEvent('edusync:unpaid',{detail:req}));
  setFinanceTarget('recovery');
}
export function takeUnpaid():UnpaidRequest|null{
  try{const v=sessionStorage.getItem(UNPAID_KEY);sessionStorage.removeItem(UNPAID_KEY);return v?JSON.parse(v):null}catch{return null}
}
