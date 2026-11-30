// Fiche élève : « Reporter juin » (propriétaire, 29/11/2026). Juin se paie à l'inscription ; tant qu'il n'est pas payé,
// aucun autre mois ne s'encaisse. La direction peut le reporter : il reste dû, avec un motif et une date limite.
import {useEffect,useState} from 'react';
import {toast} from 'sonner';
import {createDeferral,endDeferral,studentDeferrals,type StudentDeferrals} from './api';
import {confirmAction,promptDate,promptText} from './platform/dialogs';
import {friendlyError} from './platform/errors';

const fr=(iso:string)=>iso?iso.slice(0,10).split('-').reverse().join('/'):'';
const money=(v:string,cur:string)=>`${Number(v).toLocaleString('fr-FR')} ${cur==='CDF'?'FC':cur}`;
const inDays=(n:number)=>{const d=new Date();d.setDate(d.getDate()+n);return d.toISOString().slice(0,10)};

export function EnrollmentDeferralPanel({token,studentId,canCreate,canCancel,onChanged}:{token:string;studentId:string;canCreate:boolean;canCancel:boolean;onChanged?:()=>void}){
  const [v,setV]=useState<StudentDeferrals|null>(null);const [busy,setBusy]=useState(false);
  const load=()=>studentDeferrals(token,studentId).then(setV).catch(()=>setV(null));
  useEffect(()=>{void load()},[token,studentId]);
  if(!v?.enrollment_id)return null;
  const open=v.items.filter(d=>d.active);const deferrable=v.deferrable.filter(i=>!open.some(d=>d.charge_id===i.charge_id));
  if(!open.length&&!(canCreate&&deferrable.length))return null;
  async function defer(item:StudentDeferrals['deferrable'][number]){
    const until=await promptDate({title:`Reporter ${item.label}`,label:'Payer au plus tard le',message:`${money(item.balance,item.currency)} restent dus. Pendant le report, les autres mois peuvent être encaissés.`,value:inDays(60),min:inDays(0),confirmLabel:'Continuer'});
    if(!until)return;
    const reason=await promptText({title:'Motif du report',label:'Motif',placeholder:'Ex. la famille paiera juin en février',confirmLabel:'Reporter',minLength:3});
    if(!reason)return;setBusy(true);
    try{await createDeferral(token,v!.enrollment_id!,{charge_id:item.charge_id,until_date:until,reason});toast.success(`${item.label} reporté jusqu’au ${fr(until)} : les autres mois peuvent être encaissés.`);await load();onChanged?.()}
    catch(e){toast.error(friendlyError(e))}finally{setBusy(false)}
  }
  async function stop(id:string,label:string){
    if(!await confirmAction({title:`Arrêter le report de ${label} ?`,message:`${label} devra de nouveau être payé avant les autres mois.`,confirmLabel:'Continuer',danger:true}))return;
    const reason=await promptText({title:'Motif',label:'Motif',placeholder:'Ex. la famille a apporté l’argent',confirmLabel:'Arrêter le report',minLength:3});if(!reason)return;setBusy(true);
    try{await endDeferral(token,id,reason);toast.success('Report arrêté');await load();onChanged?.()}catch(e){toast.error(friendlyError(e))}finally{setBusy(false)}
  }
  return <section className="studentBenefit" aria-label="Report d’un frais d’inscription">
    <h4 className="drawerSubtitle">Frais d’inscription reporté</h4>
    {open.map(d=><div className="studentBenefitNow" key={d.id}><div><b>{d.label} reporté jusqu’au {fr(d.until_date)} — {money(d.balance,d.currency)} encore dus</b><small>{d.reason}{d.created_by_name?` · décidé par ${d.created_by_name}`:''}</small></div>
      {canCancel&&<button type="button" className="softBtn" disabled={busy} onClick={()=>stop(d.id,d.label)}>Arrêter le report</button>}</div>)}
    {canCreate&&deferrable.map(i=><div className="studentBenefitChoices" key={i.charge_id}><small>{i.label} n’est pas payé ({money(i.balance,i.currency)}) : tant qu’il ne l’est pas, aucun autre mois ne peut être encaissé.</small>
      <button type="button" className="softBtn" disabled={busy} onClick={()=>defer(i)}>Reporter {i.label}</button></div>)}
  </section>
}
