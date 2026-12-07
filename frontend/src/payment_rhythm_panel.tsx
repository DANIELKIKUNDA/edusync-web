// Fiche élève : « Plan de paiement » (propriétaire, 07/12/2026). Une famille apporte un montant fixe à chaque passage
// (ex. 69 000 FC) jusqu'à un mois de fin. La direction le fixe ici ; la caisse pré-remplit ce montant, le répartit seule
// dans l'ordre des mois, et à partir du mois de fin propose tout le reste dû.
import {useEffect,useState} from 'react';
import {toast} from 'sonner';
import {endRhythm,setRhythm,studentRhythm,type StudentRhythm} from './api';
import {confirmAction,promptText} from './platform/dialogs';
import {friendlyError} from './platform/errors';

const MONTHS=['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre'];
export const monthName=(ym:string|null|undefined)=>{if(!ym)return '';const [y,m]=ym.split('-').map(Number);return `${MONTHS[m-1]} ${y}`};
const money=(v:string|number,cur:string)=>`${Number(v).toLocaleString('fr-FR')} ${cur==='CDF'?'FC':cur}`;
/** Months from the current one to the end of the school year, as YYYY-MM. */
export function monthsUntil(end:string|null|undefined,today=new Date()):string[]{
  const out:string[]=[];if(!end)return out;const stop=end.slice(0,7);let y=today.getFullYear(),m=today.getMonth()+1;
  for(let i=0;i<24;i++){const ym=`${y}-${String(m).padStart(2,'0')}`;if(ym>stop)break;out.push(ym);m++;if(m>12){m=1;y++}}
  return out;
}

export function PaymentRhythmPanel({token,studentId,canCreate,canCancel}:{token:string;studentId:string;canCreate:boolean;canCancel:boolean}){
  const [v,setV]=useState<StudentRhythm|null>(null);const [busy,setBusy]=useState(false);const [editing,setEditing]=useState(false);
  const [amount,setAmount]=useState('');const [currency,setCurrency]=useState('CDF');const [until,setUntil]=useState('');const [reason,setReason]=useState('');
  const load=()=>studentRhythm(token,studentId).then(setV).catch(()=>setV(null));
  useEffect(()=>{void load()},[token,studentId]);
  if(!v?.enrollment_id)return null;
  const item=v.item;
  if(!item&&!canCreate)return null;
  const months=monthsUntil(v.year_end);
  function edit(){setAmount(item?String(Number(item.amount)):'');setCurrency(item?.currency||'CDF');setUntil(item?.until_month||'');setReason(item?.reason||'');setEditing(true)}
  async function save(){
    if(!(Number(amount)>0)){toast.error('Indiquez le montant que la famille apporte à chaque passage.');return}
    if(reason.trim().length<3){toast.error('Indiquez le motif (ex. accord avec la famille).');return}
    setBusy(true);
    try{await setRhythm(token,studentId,{amount:String(Number(amount)),currency,until_month:until||null,reason:reason.trim()});
      toast.success(`Plan enregistré : la caisse proposera ${money(amount,currency)} à chaque passage.`);setEditing(false);await load()}
    catch(e){toast.error(friendlyError(e))}finally{setBusy(false)}
  }
  async function stop(){
    if(!item)return;
    if(!await confirmAction({title:'Arrêter ce plan de paiement ?',message:'La caisse proposera de nouveau le montant normal des mois dus.',confirmLabel:'Continuer',danger:true}))return;
    const why=await promptText({title:'Motif',label:'Motif',placeholder:'Ex. la famille paie de nouveau normalement',confirmLabel:'Arrêter le plan',minLength:3});if(!why)return;
    setBusy(true);try{await endRhythm(token,item.id,why);toast.success('Plan arrêté');await load()}catch(e){toast.error(friendlyError(e))}finally{setBusy(false)}
  }
  return <section className="studentBenefit rhythmPanel" aria-label="Plan de paiement de la famille">
    <h4 className="drawerSubtitle">Plan de paiement</h4>
    {item&&!editing&&<div className="studentBenefitNow"><div><b>{money(item.amount,item.currency)} à chaque passage{item.until_month?` · tout soldé en ${monthName(item.until_month)}`:''}</b>
      <small>{item.reason}{item.created_by_name?` · décidé par ${item.created_by_name}`:''}</small></div>
      <div className="rhythmActions">{canCreate&&<button type="button" className="softBtn" disabled={busy} onClick={edit}>Modifier</button>}
      {canCancel&&<button type="button" className="softBtn" disabled={busy} onClick={stop}>Arrêter</button>}</div></div>}
    {!item&&!editing&&<div className="studentBenefitChoices"><small>La famille ne paie pas mois par mois ? Fixez le montant qu’elle apporte à chaque passage : la caisse le proposera et le répartira seule.</small>
      <button type="button" className="softBtn" disabled={busy} onClick={edit}>Fixer un plan</button></div>}
    {editing&&<form className="rhythmForm" onSubmit={e=>{e.preventDefault();void save()}}>
      <label>Montant à chaque passage<span className="rhythmAmount"><input inputMode="numeric" autoFocus value={amount} onChange={e=>setAmount(e.target.value.replace(/[^\d.]/g,''))} placeholder="Ex. 69000"/>
        <select value={currency} onChange={e=>setCurrency(e.target.value)} aria-label="Devise"><option value="CDF">FC</option><option value="USD">USD</option></select></span></label>
      <label>Tout soldé au plus tard en<select value={until} onChange={e=>setUntil(e.target.value)}><option value="">Pas de mois fixé</option>{months.map(m=><option key={m} value={m}>{monthName(m)}</option>)}</select></label>
      <label>Motif<input value={reason} onChange={e=>setReason(e.target.value)} placeholder="Ex. accord avec la famille du 07/12"/></label>
      <small>À partir du mois de fin, la caisse proposera tout le reste dû.</small>
      <div className="rhythmActions"><button type="button" className="softBtn" disabled={busy} onClick={()=>setEditing(false)}>Annuler</button><button type="submit" className="primaryBtn" disabled={busy}>Enregistrer le plan</button></div>
    </form>}
  </section>
}
