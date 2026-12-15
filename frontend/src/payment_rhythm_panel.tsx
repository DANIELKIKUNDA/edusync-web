// Fiche élève : « Plan de paiement » (propriétaire, 07/12/2026). Une famille apporte un montant fixe à chaque passage
// (ex. 69 000 FC) jusqu'à un mois de fin. La direction le fixe ici ; la caisse pré-remplit ce montant, le répartit seule
// dans l'ordre des mois, et à partir du mois de fin propose tout le reste dû.
import {useEffect,useState} from 'react';
import {toast} from 'sonner';
import {endRhythm,rhythmSuggestions,setRhythm,studentRhythm,type DetectedRhythm,type RhythmPassage,type StudentRhythm} from './api';
import {confirmAction,promptText} from './platform/dialogs';
import {friendlyError} from './platform/errors';
import {schoolCurrency} from './school_currency';

const MONTHS=['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre'];
export const monthName=(ym:string|null|undefined)=>{if(!ym)return '';const [y,m]=ym.split('-').map(Number);return `${MONTHS[m-1]} ${y}`};
const money=(v:string|number,cur:string)=>`${Number(v).toLocaleString('fr-FR')} ${cur==='CDF'?'FC':cur}`;
const ymOf=(d:Date)=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`;
const nextYm=(ym:string)=>{let [y,m]=ym.split('-').map(Number);m++;if(m>12){m=1;y++}return `${y}-${String(m).padStart(2,'0')}`};
export const shortDate=(d:string)=>new Date(d+'T00:00:00').toLocaleDateString('fr-FR',{day:'numeric',month:'short'});
/** Months from the start of the school year to the current one (the « Suivi depuis » choices). */
export function monthsSince(start:string|null|undefined,today=new Date()):string[]{
  const out:string[]=[];if(!start)return out;let ym=start.slice(0,7);const now=ymOf(today);
  for(let i=0;i<24&&ym<=now;i++){out.push(ym);ym=nextYm(ym)}
  return out;
}
export type PlanSlot={ym:string;planned:number;paid:number;due:number;dates:string[];status:'paid'|'late'|'now'|'future';last:boolean};
export type PlanStatement={slots:PlanSlot[];paidTotal:number;advance:number;late:number;fits:boolean;evenAmount:number|null;balloon:number;end:string|null};
/** Plan statement (tuition payment plans, loan schedules): ONE SLOT PER MONTH from the start month — no month is ever
 *  skipped. Everything the family brought since the start (reprise, caisse, hors caisse, retenue) fills the slots in order,
 *  oldest first, ONLY BY FULL PASSAGES; a past slot not filled is late and stays to pay. Owner's rule (08/12/2026): every
 *  passage is the plan amount, only the LAST one differs — money beyond full passages is an advance that makes the last
 *  passage smaller, it never cuts a month in two. With an end month, that month takes whatever is left. */
export function planStatement(owed:number,amount:number,until:string|null|undefined,start:string|null|undefined,passages:RhythmPassage[]|undefined,
                              currency='CDF',today=new Date()):PlanStatement{
  const now=ymOf(today);const slots:PlanSlot[]=[];
  if(!(amount>0))return {slots,paidTotal:0,advance:0,late:0,fits:true,evenAmount:null,balloon:0,end:null};
  const first=start&&start<=now?start:now;
  const paidList=(start?(passages||[]):[]).filter(p=>p.currency===currency&&p.date.slice(0,7)>=first&&Number(p.amount)>0)
    .map(p=>({date:p.date,left:Number(p.amount)})).sort((a,b)=>a.date.localeCompare(b.date));
  const paidTotal=paidList.reduce((s,p)=>s+p.left,0);
  let owedLeft=Math.max(0,owed),k=0,advance=0;
  for(let ym=first,i=0;i<48;ym=nextYm(ym),i++){
    const paidLeft=paidList.slice(k).reduce((s,p)=>s+p.left,0);
    if(paidLeft<amount&&owedLeft<=0){advance=Math.max(advance,paidLeft);break}
    const endHere=!!until&&ym>=until&&ym>=now;
    const s:PlanSlot={ym,planned:amount,paid:0,due:0,dates:[],status:'future',last:false};
    while(k<paidList.length&&s.paid<amount){const take=Math.min(amount-s.paid,paidList[k].left);s.paid+=take;paidList[k].left-=take;
      if(!s.dates.includes(paidList[k].date))s.dates.push(paidList[k].date);if(paidList[k].left<=0.0001)k++}
    if(s.paid>0&&s.paid<amount){advance=s.paid;s.paid=0;s.dates=[]}   // not a full passage: an advance, not half a month
    if(s.paid<amount){ // a slot without a full passage: what is still owed fills it, a full plan amount each time
      s.due=endHere?owedLeft:Math.min(amount,owedLeft);owedLeft=Math.round((owedLeft-s.due)*100)/100}
    s.status=s.paid>=amount?'paid':ym<now?'late':ym===now?'now':'future';
    slots.push(s);if(endHere&&paidList.slice(k).every(p=>p.left<=0))break;
  }
  const open=slots.filter(s=>s.due>0);if(open.length)open[open.length-1].last=true;
  const balloon=open.length?open[open.length-1].due:0;const fits=!until||balloon<=amount;
  const step=currency==='CDF'&&owed>=1000?100:1;
  return {slots,paidTotal,advance,late:slots.filter(s=>s.due>0&&s.ym<now).reduce((t,s)=>t+s.due,0),fits,
    evenAmount:fits||!open.length?null:Math.ceil(owed/open.length/step)*step,balloon,end:open.length?open[open.length-1].ym:null};
}
/** Months from the current one to the end of the school year, as YYYY-MM. */
export function monthsUntil(end:string|null|undefined,today=new Date()):string[]{
  const out:string[]=[];if(!end)return out;const stop=end.slice(0,7);let y=today.getFullYear(),m=today.getMonth()+1;
  for(let i=0;i<24;i++){const ym=`${y}-${String(m).padStart(2,'0')}`;if(ym>stop)break;out.push(ym);m++;if(m>12){m=1;y++}}
  return out;
}

export type ScheduleLine={ym:string;amount:number;last:boolean};
export type Schedule={lines:ScheduleLine[];fits:boolean;evenAmount:number|null;balloon:number};
/** Payment-plan preview (Klarna / Zip timelines; university plans that rebalance so the last instalment clears the balance):
 *  one line per passage from the current month. With an end month, the last passage takes whatever is left ("balloon");
 *  `fits` says whether the planned amount is enough, `evenAmount` is the equal amount that finishes on time. */
export function rhythmSchedule(owed:number,amount:number,until:string|null|undefined,today=new Date(),currency='CDF',from?:string):Schedule{
  const lines:ScheduleLine[]=[];if(!(owed>0)||!(amount>0))return {lines,fits:true,evenAmount:null,balloon:0};
  let [y,m]=(from||ymOf(today)).split('-').map(Number),left=owed;
  for(let i=0;i<36&&left>0;i++){
    const ym=`${y}-${String(m).padStart(2,'0')}`;const end=!!until&&ym>=until;
    const pay=end?left:Math.min(amount,left);left=Math.round((left-pay)*100)/100;
    lines.push({ym,amount:pay,last:left<=0});if(end)break;m++;if(m>12){m=1;y++}
  }
  const n=lines.length;const balloon=n?lines[n-1].amount:0;
  const fits=!until||balloon<=amount;
  /* cash-friendly: francs rounded UP to the hundred (the last passage completes), dollars to the unit */
  const step=currency==='CDF'&&owed>=1000?100:1;
  return {lines,fits,evenAmount:fits?null:Math.ceil(owed/n/step)*step,balloon};
}

export function PaymentRhythmPanel({token,studentId,canCreate,canCancel}:{token:string;studentId:string;canCreate:boolean;canCancel:boolean}){
  const [v,setV]=useState<StudentRhythm|null>(null);const [busy,setBusy]=useState(false);const [editing,setEditing]=useState(false);
  const [amount,setAmount]=useState('');const [currency,setCurrency]=useState<string>(schoolCurrency);const [until,setUntil]=useState('');const [start,setStart]=useState('');const [reason,setReason]=useState('');
  const load=()=>studentRhythm(token,studentId).then(setV).catch(()=>setV(null));
  useEffect(()=>{void load()},[token,studentId]);
  if(!v?.enrollment_id)return null;
  const item=v.item;
  if(!item&&!canCreate)return null;
  const months=monthsUntil(v.year_end);
  const owed=Number(v.owed?.[editing?currency:(item?.currency||'CDF')]||0);
  const sug=v.suggestion;
  const since=monthsSince(v.year_start);
  function edit(){setAmount(item?String(Number(item.amount)):'');setCurrency(item?.currency||'CDF');setUntil(item?.until_month||'');setStart(item?.start_month||'');setReason(item?.reason||'');setEditing(true)}
  function useSuggestion(){if(!sug)return;setAmount(String(Number(sug.amount)));setCurrency(sug.currency);setUntil('');setStart(sug.start_month);
    setReason(`Rythme constaté depuis ${monthName(sug.start_month)}`);setEditing(true)}
  async function save(){
    if(!(Number(amount)>0)){toast.error('Indiquez le montant que la famille apporte à chaque passage.');return}
    if(reason.trim().length<3){toast.error('Indiquez le motif (ex. accord avec la famille).');return}
    setBusy(true);
    try{await setRhythm(token,studentId,{amount:String(Number(amount)),currency,until_month:until||null,start_month:start||null,reason:reason.trim()});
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
    {item&&!editing&&<div className="studentBenefitNow"><div><b>{money(item.amount,item.currency)} à chaque passage{item.start_month?` · depuis ${monthName(item.start_month)}`:''}{item.until_month?` · tout soldé en ${monthName(item.until_month)}`:''}</b>
      <small>{item.reason}{item.created_by_name?` · décidé par ${item.created_by_name}`:''}</small>
      <SchedulePreview owed={owed} amount={Number(item.amount)} until={item.until_month} currency={item.currency} start={item.start_month} passages={v.passages}/></div>
      <div className="rhythmActions">{canCreate&&<button type="button" className="softBtn" disabled={busy} onClick={edit}>Modifier</button>}
      {canCancel&&<button type="button" className="softBtn" disabled={busy} onClick={stop}>Arrêter</button>}</div></div>}
    {!item&&!editing&&sug&&canCreate&&<div className="rhythmFound" role="status"><span><b>EduSync a reconnu un rythme : {money(sug.amount,sug.currency)} à chaque passage</b>
      <small>Versé le {sug.dates.map(shortDate).join(', le ')} · suivi depuis {monthName(sug.start_month)}</small></span>
      <button type="button" className="primaryBtn" disabled={busy} onClick={useSuggestion}>Utiliser ce plan</button></div>}
    {!item&&!editing&&<div className="studentBenefitChoices"><small>La famille ne paie pas mois par mois ? Fixez le montant qu’elle apporte à chaque passage : la caisse le proposera et le répartira seule.</small>
      <button type="button" className="softBtn" disabled={busy} onClick={edit}>Fixer un plan</button></div>}
    {editing&&<form className="rhythmForm" onSubmit={e=>{e.preventDefault();void save()}}>
      <label>Montant à chaque passage<span className="rhythmAmount"><input inputMode="numeric" autoFocus value={amount} onChange={e=>setAmount(e.target.value.replace(/[^\d.]/g,''))} placeholder="Ex. 69000"/>
        <select value={currency} onChange={e=>setCurrency(e.target.value)} aria-label="Devise"><option value="CDF">FC</option><option value="USD">USD</option></select></span></label>
      <label>Suivi depuis<select value={start} onChange={e=>setStart(e.target.value)}><option value="">Ce mois-ci (nouveau plan)</option>{since.map(m=><option key={m} value={m}>{monthName(m)}</option>)}</select></label>
      <label>Tout soldé au plus tard en<select value={until} onChange={e=>setUntil(e.target.value)}><option value="">Pas de mois fixé</option>{months.map(m=><option key={m} value={m}>{monthName(m)}</option>)}</select></label>
      <label>Motif<input value={reason} onChange={e=>setReason(e.target.value)} placeholder="Ex. accord avec la famille du 07/12"/></label>
      <SchedulePreview owed={owed} amount={Number(amount)} until={until} currency={currency} start={start||null} passages={v.passages} onEven={v=>setAmount(String(v))}/>
      <small>À partir du mois de fin, la caisse proposera tout le reste dû.</small>
      <div className="rhythmActions"><button type="button" className="softBtn" disabled={busy} onClick={()=>setEditing(false)}>Annuler</button><button type="submit" className="primaryBtn" disabled={busy}>Enregistrer le plan</button></div>
    </form>}
  </section>
}

function SchedulePreview({owed,amount,until,currency,start,passages,onEven}:{owed:number;amount:number;until:string|null;currency:string;start?:string|null;passages?:RhythmPassage[];onEven?:(v:number)=>void}){
  const sc=planStatement(owed,amount,until,start,passages,currency);if(!sc.slots.length)return null;
  const open=sc.slots.filter(s=>s.due>0).length;
  return <div className={`rhythmSchedule ${sc.fits?'':'warn'}`} aria-label="Échéancier du plan">
    {sc.paidTotal>0&&<div className="rhythmHead"><b>Déjà versé depuis {monthName(start)} : {money(sc.paidTotal,currency)}</b>{sc.late>0&&<span className="rhythmLate">En retard : {money(sc.late,currency)}</span>}</div>}
    {sc.advance>0&&<small className="rhythmAdvance">Avance de {money(sc.advance,currency)} : le dernier versement sera plus petit.</small>}
    <ol>{sc.slots.map(s=><li key={s.ym} className={`${s.status}${s.last?' last':''}`}>
      <span>{s.status==='paid'?'✓ ':''}{monthName(s.ym)}</span>
      {s.status==='paid'?<b>{money(s.paid,currency)}</b>:<b>{money(s.due,currency)}</b>}
      <small>{s.status==='paid'?`payé le ${s.dates.map(shortDate).join(', ')}`:s.status==='late'?'en retard':s.status==='now'?'ce mois-ci':s.last?'dernier versement':'à venir'}</small></li>)}</ol>
    {open>0&&sc.end&&<div className="rhythmHead"><b>{money(owed,currency)} restent dus</b><span>{open} versement{open>1?'s':''} · tout soldé en {monthName(sc.end)}</span></div>}
    {!sc.fits&&sc.end&&<div className="rhythmWarn" role="status"><span>À ce rythme, le dernier versement ({monthName(sc.end)}) serait de <b>{money(sc.balloon,currency)}</b>.</span>
      {onEven&&sc.evenAmount&&<button type="button" className="softBtn" onClick={()=>onEven(sc.evenAmount!)}>Répartir également : {money(sc.evenAmount,currency)} par passage</button>}</div>}
  </div>
}

/** Finances → Contrôles → « Plans détectés » : families that already pay at their own rhythm (seen in the reprise and the
 *  cash desk) but have no plan yet. Nothing is created on its own: the direction saves each plan in one click. */
export function DetectedRhythms({token,canCreate}:{token:string;canCreate:boolean}){
  const [items,setItems]=useState<DetectedRhythm[]|null>(null);const [busy,setBusy]=useState('');
  const load=()=>rhythmSuggestions(token).then(x=>setItems(x.items)).catch(e=>{setItems([]);toast.error(friendlyError(e))});
  useEffect(()=>{void load()},[token]);
  const save=(x:DetectedRhythm)=>setRhythm(token,x.student_id,{amount:String(Number(x.amount)),currency:x.currency,until_month:null,start_month:x.start_month,reason:`Rythme constaté depuis ${monthName(x.start_month)}`});
  async function one(x:DetectedRhythm){setBusy(x.enrollment_id);try{await save(x);toast.success(`Plan enregistré : ${money(x.amount,x.currency)} à chaque passage.`);await load()}catch(e){toast.error(friendlyError(e))}finally{setBusy('')}}
  async function all(){if(!items?.length)return;
    if(!await confirmAction({title:`Enregistrer ${items.length} plan${items.length>1?'s':''} ?`,message:'Chaque famille gardera le montant qu’elle apporte déjà. La caisse le proposera à chaque passage. Vous pourrez modifier ou arrêter un plan depuis la fiche de l’élève.',confirmLabel:'Tout enregistrer'}))return;
    setBusy('*');let ok=0;for(const x of items){try{await save(x);ok++}catch(e){toast.error(`${x.student} : ${friendlyError(e)}`)}}
    toast.success(`${ok} plan${ok>1?'s':''} enregistré${ok>1?'s':''}`);setBusy('');await load()}
  if(!items)return <div className="controlHint">Recherche des rythmes de paiement…</div>;
  return <>
    <div className="reportControls dense"><span className="controlHint">Familles qui apportent déjà le même montant à chaque passage (au moins deux fois), autre qu’un mois normal, sans plan enregistré. Rien n’est créé tout seul.</span>
      {canCreate&&items.length>1&&<button type="button" className="primaryBtn" disabled={!!busy} onClick={all}>Tout enregistrer ({items.length})</button>}</div>
    <div className="cashTableWrap rhythmDetected"><table className="cashSummaryTable"><thead><tr><th>Élève</th><th>Classe</th><th>Rythme constaté</th><th>Versements</th><th></th></tr></thead><tbody>
      {items.map(x=><tr key={x.enrollment_id}><td><b>{x.student}</b></td><td>{x.class_label}</td>
        <td><b>{money(x.amount,x.currency)}</b> à chaque passage<br/><small>depuis {monthName(x.start_month)}</small></td><td>{x.dates.map(shortDate).join(' · ')}</td>
        <td>{canCreate&&<button type="button" className="softBtn" disabled={!!busy} onClick={()=>one(x)}>{busy===x.enrollment_id?'Enregistrement…':'Enregistrer le plan'}</button>}</td></tr>)}
      {items.length===0&&<tr><td colSpan={5}>Aucune famille avec un rythme particulier : toutes paient mois par mois ou ont déjà leur plan.</td></tr>}
    </tbody></table></div>
  </>
}
