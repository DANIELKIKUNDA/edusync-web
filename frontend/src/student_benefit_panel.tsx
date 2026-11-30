// Fiche élève : avantage de l'année (Famille nombreuse, Enfant d'agent), attribuable APRÈS l'inscription
// (propriétaire, 29/11/2026). Une seule tâche : voir l'avantage, l'accorder ou le retirer, avec un motif.
import {useEffect,useState} from 'react';
import {toast} from 'sonner';
import {endStudentBenefit,grantStudentBenefit,studentBenefits,type StudentBenefitKind,type StudentBenefitResult,type StudentBenefitsView} from './api';
import {confirmAction,promptText} from './platform/dialogs';
import {friendlyError} from './platform/errors';

const LABEL:Record<StudentBenefitKind,string>={LARGE_FAMILY:'Famille nombreuse',STAFF_CHILD:'Enfant d’agent'};

export function benefitOutcome(r:StudentBenefitResult,granted:boolean):string{
  const months=r.updated===1?'1 échéance':`${r.updated} échéances`;
  const kept=r.paid_kept?` ${r.paid_kept===1?'1 échéance déjà payée reste':`${r.paid_kept} échéances déjà payées restent`} inchangée${r.paid_kept>1?'s':''}.`:'';
  return granted?`${r.label} accordé : ${months} pas encore payée${r.updated>1?'s':''} recalculée${r.updated>1?'s':''}.${kept}`
                :`${r.label} retiré : ${months} pas encore payée${r.updated>1?'s':''} revenue${r.updated>1?'s':''} au plein tarif.${kept}`;
}

export function StudentBenefitPanel({token,studentId,active,canManage,onChanged}:{token:string;studentId:string;active:boolean;canManage:boolean;onChanged?:()=>void}){
  const [view,setView]=useState<StudentBenefitsView|null>(null);const [busy,setBusy]=useState(false);
  const load=()=>studentBenefits(token,studentId).then(setView).catch(()=>setView(null));
  useEffect(()=>{void load()},[token,studentId]);
  if(!view)return null;
  const current=view.items[0];
  // Owner 2026-11-30: « les boutons, ils se trouvent où ? » — the section is always shown to the direction, with the way forward.
  if(!current&&(!canManage||!active))return null;
  async function grant(kind:StudentBenefitKind){
    const reason=await promptText({title:`Accorder « ${LABEL[kind]} »`,label:'Motif',message:'Seuls les mois pas encore payés changent. Le motif est conservé dans l’historique.',placeholder:kind==='LARGE_FAMILY'?'Ex. famille de 5 enfants inscrits':'Ex. enfant de l’enseignant',confirmLabel:'Accorder',minLength:3});
    if(!reason)return;setBusy(true);
    try{const r=await grantStudentBenefit(token,studentId,kind,reason);toast.success(benefitOutcome(r,true));await load();onChanged?.()}catch(e){toast.error(friendlyError(e))}finally{setBusy(false)}
  }
  async function end(kind:StudentBenefitKind){
    if(!await confirmAction({title:`Retirer « ${LABEL[kind]} » ?`,message:'Les mois pas encore payés reviendront au plein tarif. Les mois déjà payés ne changent pas.',confirmLabel:'Continuer',danger:true}))return;
    const reason=await promptText({title:'Motif du retrait',label:'Motif',confirmLabel:'Retirer',minLength:3});if(!reason)return;setBusy(true);
    try{const r=await endStudentBenefit(token,studentId,kind,reason);toast.success(benefitOutcome(r,false));await load();onChanged?.()}catch(e){toast.error(friendlyError(e))}finally{setBusy(false)}
  }
  return <section className="studentBenefit" aria-label="Avantage de l’élève">
    <h4 className="drawerSubtitle">Avantage de l’année</h4>
    {current?<div className="studentBenefitNow"><div><b>{LABEL[current.kind]} — {Number(current.configured_percent)>=100?'gratuit':`${Number(current.configured_percent)} % de remise`}</b>{current.notes&&<small>{current.notes}</small>}</div>
      {canManage&&<button type="button" className="softBtn" disabled={busy} onClick={()=>end(current.kind)}>Retirer</button>}</div>
    :!view.enabled.length?<div className="studentBenefitChoices"><small>Aucun avantage n’est activé pour cette année. Activez d’abord « Famille nombreuse » ou « Enfant d’agent » dans <b>Paramètres › Avantages</b> ; les boutons apparaîtront ici.</small></div>
    :<div className="studentBenefitChoices"><small>Aucun avantage. Vous pouvez en accorder un :</small>{view.enabled.map(k=><button type="button" key={k} className="softBtn" disabled={busy} onClick={()=>grant(k)}>Accorder « {LABEL[k]} »</button>)}</div>}
  </section>
}
