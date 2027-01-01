import {GroupExemption} from './group_decision_ui';
import {nextUnlocked,spreadAmount,rhythmAmount,type Rhythm} from './checkout_spread';
import {DetectedRhythms,monthName} from './payment_rhythm_panel';
import {MobileFilters} from './platform/mobile_filters';
import {openProvisionalReceipt, type ProvisionalReceipt} from './platform/provisional_receipt';
import {printReceiptOnWorkstation,receiptWorkstationFormat} from './platform/receipt_print';
import {PaymentConfirmSheet} from './checkout_confirm';
import {shareOrPreviewPdf} from './unpaid_actions';
import {ImportHistory} from './import_history';
import './checkout.css';
import {NavGlyph} from './platform/nav_icons';
import Recovery from './recovery';
import React,{useEffect,useMemo,useRef,useState} from 'react';
import {CheckoutCharge,CheckoutPerson,OldDebt,SaleProduct,CashSession,checkoutBalance,checkoutCollect,checkoutFamily,checkoutOldDebts,checkoutProducts,checkoutSearch,checkoutSellProduct,cashCurrent,cashOpen,cashClose,cashHistory,cashJournal,cashDaySummary,financeReportTemplates,financeReportPreview,FinanceReportTemplate,financeDecisions,financeResponsibilities,financeCredits,FinanceDecision,FinanceResponsibility,FinanceCredit,feeTrackingTaxonomy,feeTrackingOverview,feeTrackingStudents,FeeTrackingRow,financeHistoryImportTemplate,analyzeFinanceHistoryImport,executeFinanceHistoryImport,paymentOptions,checkoutCollectWithFund,advanceFundReceipt,checkoutRegistrationBundle,listClassSelector,type SchoolClass,type RegistrationBundleDue,type PaymentOptions} from './api';
const PAY_MODE_LABEL:Record<string,string>={CASH:'Espèces',MOBILE_MONEY:'Mobile Money',BANQUE:'Banque',AUTRE:'Autre'};
import {checkoutPlans,checkoutPlanMembership,checkoutPlanPreview,checkoutCollectPlan,type ApplicablePlan,type PlanPreview,familyCollect,getPrintSettings,printBasketReceipts,printReceipt,receiptQueueBatchStatus,type BasketResult,type PrintSettings,type ReceiptFormat} from './api';
import {toast} from 'sonner';
import {CashExpenseForm,SchoolDayPanel,useReversal} from './cash_controls';
import {CashDeskPro} from './cash_desk';
import FinanceFollowup from './finance_followup';
import {ReportsHubPro} from './reports_hub';
import {StudentFinancePanel,KIND_LABEL} from './decisions_ui';
import {AdvanceFundsPanel,useFundClosure,FUND_STATUS,FUND_ORIGIN} from './funds_ui';
import {PeriodicReports,FinanceAnalyses} from './reports_ui';
import {cancelDecision,checkoutRecommended,checkoutFeeBundle} from './api';
import {promptText} from './platform/dialogs';
import {friendlyError} from './platform/errors';
import {formatMoney,formatDate} from './platform/format';
import ReceiptQueue from './receipt_queue';
import {loadCashierBasket,saveCashierBasket,loadCashierBasketRequest,saveCashierBasketRequest,type CashierBasketLine} from './platform/cashier_basket';
import {clearFinanceTarget,peekFinanceTarget} from './finance_nav';
import {useLive} from './platform/live';
import {DateInput} from './platform/date_input';
import {schoolCurrency} from './school_currency';
const revealOnMount=(el:HTMLElement|null)=>{el?.scrollIntoView({block:'nearest',behavior:'smooth'})};
const money=(v:string|number,c:string)=>formatMoney(v,c);const frDate=(v?:string|null)=>{if(!v)return '—';const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(v);return m?`${m[3]}/${m[2]}/${m[1]}`:v};
export default function FinancePage({token,permissions,schoolName,yearId}:{yearId?:string;token:string;permissions:string[];schoolName?:string}){const can=(p:string)=>permissions.includes(p);
 const canCheckout=can('finance.checkout.collect')||can('finance.checkout.family.collect')||can('finance.products.sale')||can('finance.old_debt.collect');
 const canRecovery=can('finance.recovery.monthly.read');
 const canFollowup=canRecovery&&can('finance.recovery.tab.followup');   // 2026-12-15: one right per tab of the Recouvrement
 const canCash=can('finance.cash.read');
 const canReports=can('finance.reports.history.read')||can('finance.reports.daily.generate')||can('finance.reports.periodic.generate')||can('finance.products.sales_report.read');
 const canFees=can('finance.analysis.by_fee.read');
 const canImport=can('migration.finance_history.analyze');
 const canControls=can('finance.decisions.read')||can('finance.responsibility.read')||can('finance.credits.read');
 // Deep link: Gestionnaire finance_nav (edusync.finance.open) or the home cash card of main (edusync.finance.tab).
 const requested=peekFinanceTarget();   // read only: cleared once the page is really shown (a discarded render must not consume it)
 const canProducts=canCheckout&&(can('finance.products.read')||can('finance.products.sale'));
 // A request for 'products' opens the cash desk on « Autres encaissements » (articles), not on the quick checkout.
 const allowedTab=(x:string)=>x==='products'?canProducts:x==='checkout'?canCheckout:x==='recovery'?canRecovery:x==='followup'?canFollowup:x==='cash'?canCash:x==='reports'?canReports:x==='fees'?canFees:x==='controls'?canControls:x==='import'?canImport:false;
 const fallbackTab=canCheckout?'checkout':canRecovery?'recovery':canCash?'cash':canReports?'reports':canFees?'fees':canControls?'controls':canImport?'import':'recovery';
 const initialTab=allowedTab(requested)?(requested==='products'?'checkout':requested):fallbackTab;
 const [tab,setTab]=useState(initialTab);
 const [checkoutMode,setCheckoutMode]=useState<'quick'|'other'>(requested==='products'&&canProducts?'other':'quick');
 useEffect(()=>{clearFinanceTarget()},[]);
 useEffect(()=>{const go=(e:Event)=>{const t=String((e as CustomEvent).detail||'');if(allowedTab(t)){clearFinanceTarget();setCheckoutMode(t==='products'?'other':'quick');setTab(t==='products'?'checkout':t)}};window.addEventListener('edusync:finance-target',go);return()=>window.removeEventListener('edusync:finance-target',go)},[permissions.join('|')]);
 const operational=canCheckout;
 return <div className={`financePage${tab==='checkout'&&operational?' deskMode':''}`}><div className="financeHero"><div><span className="eyebrow">Centre financier</span><h2>Centre financier</h2><p>{operational?'Encaissement terrain rapide, sécurisé et sans mélange de devises.':'Supervision financière, rapports et contrôle — sans opérations de caisse.'}</p></div><div className="cashLive"><i/>{operational?'Caisse personnelle':'Vue de supervision'}</div>{can('finance.receipts.read')&&<ReceiptQueue token={token} canPrint={can('finance.receipts.print')} canReassign={can('finance.payments.reassign')}/>} </div><div className="financeTabs">{canCheckout&&<button className={tab==='checkout'?'active':''} onClick={()=>setTab('checkout')}>Encaissement</button>}{canRecovery&&<button className={tab==='recovery'?'active':''} onClick={()=>setTab('recovery')}>Recouvrement</button>}{canCash&&<button className={tab==='cash'?'active':''} onClick={()=>setTab('cash')}>Caisse</button>}{canFollowup&&<button className={tab==='followup'?'active':''} onClick={()=>setTab('followup')}>Suivi financier</button>}{canReports&&<button className={tab==='reports'?'active':''} onClick={()=>setTab('reports')}>Rapports</button>}{canFees&&<button className={tab==='fees'?'active':''} onClick={()=>setTab('fees')}>Suivi des frais</button>}{canImport&&<button className={tab==='import'?'active':''} onClick={()=>setTab('import')}>Import historique</button>}{canControls&&<button className={tab==='controls'?'active':''} onClick={()=>setTab('controls')}>Décisions financières</button>}</div>{tab==='checkout'&&canCheckout&&<Checkout key={checkoutMode} initialMode={checkoutMode} token={token} can={can} onOpenCash={()=>setTab('cash')} schoolName={schoolName}/>} {tab==='recovery'&&canRecovery&&<Recovery token={token} can={can} schoolName={schoolName}/>} {tab==='cash'&&canCash&&<CashDesk token={token} can={can}/>} {tab==='followup'&&canFollowup&&<FinanceFollowup token={token} can={can} yearId={yearId} schoolName={schoolName}/>} {tab==='reports'&&canReports&&<ReportsHub token={token} can={can}/>} {tab==='fees'&&canFees&&<FeeTracking token={token}/>} {tab==='import'&&canImport&&<FinanceHistoryImport token={token} can={can}/>} {tab==='controls'&&canControls&&<FinanceControls token={token} can={can}/>}</div>}
function Checkout({token,can,onOpenCash,schoolName,initialMode='quick'}:{token:string;can:(p:string)=>boolean;onOpenCash:()=>void;schoolName?:string;initialMode?:'quick'|'other'}){const [mode,setMode]=useState<'quick'|'other'|'debts'>(initialMode);if(mode==='other')return <><CheckoutNav mode={mode} setMode={setMode} can={can}/><OtherCollections token={token} can={can}/></>;if(mode==='debts')return <><CheckoutNav mode={mode} setMode={setMode} can={can}/><DebtDesk token={token} can={can}/></>;return <><CheckoutNav mode={mode} setMode={setMode} can={can}/><QuickCheckout token={token} can={can} onOpenCash={onOpenCash} schoolName={schoolName}/></>}
function CheckoutNav({mode,setMode,can}:{mode:string;setMode:(x:any)=>void;can:(p:string)=>boolean}){return <div className="checkoutSubtabs"><button className={mode==='quick'?'active':''} onClick={()=>setMode('quick')}>Encaissement rapide</button>{can('finance.products.read')&&<button className={mode==='other'?'active':''} onClick={()=>setMode('other')}>Autres encaissements</button>}{can('finance.old_debt.read')&&<button className={mode==='debts'?'active':''} onClick={()=>setMode('debts')}>Dettes antérieures</button>}</div>}
type BasketLine=CashierBasketLine;
/* Receipt preview inside EduSync: the payment is already committed; printing stays the cashier's choice. */
function ReceiptPreview({url,title,onClose,onPrinted}:{url:string;title:string;onClose:()=>void;onPrinted?:()=>void}){const frame=useRef<HTMLIFrameElement>(null);useEffect(()=>{const k=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};window.addEventListener('keydown',k);return()=>window.removeEventListener('keydown',k)},[onClose]);
 return <div className="es-modal-backdrop" onMouseDown={e=>e.currentTarget===e.target&&onClose()}><div className="es-modal es-modal-wide receiptModal" role="dialog" aria-modal="true" aria-label={title}><div className="es-modal-head"><div><h2>{title}</h2><p>Vérifiez l’aperçu puis imprimez. L’opération est déjà enregistrée.</p></div><button className="es-icon-btn" aria-label="Fermer" onClick={onClose}><NavGlyph g="close" size={18}/></button></div>
 <iframe ref={frame} className="receiptFrame" src={url} title={title}/>
 <div className="es-modal-foot"><a className="es-btn es-btn-ghost" href={url} target="_blank" rel="noopener">Ouvrir dans un onglet</a><button className="es-btn es-btn-primary" onClick={()=>{try{frame.current?.contentWindow?.focus();frame.current?.contentWindow?.print()}catch{window.open(url,'_blank','noopener')}onPrinted?.()}}><NavGlyph g="print" size={16}/>Imprimer</button></div></div></div>}
// Arriving from « Encaisser maintenant » after an enrollment: the pupil is searched at once (read once).
const takeCheckoutQuery=()=>{try{const v=sessionStorage.getItem('edusync.checkout.query')||'';sessionStorage.removeItem('edusync.checkout.query');return v}catch{return ''}};
/** Computer layout of the desk (side panel visible): same breakpoint as checkout.css. */
const isDesk=()=>typeof window!=='undefined'&&!!window.matchMedia?.('(min-width:900px)').matches;
async function registerReceiptSubmission(token:string, ids:string[], notice:string):Promise<string>{
  try {
    await receiptQueueBatchStatus(token,ids,'SUBMITTED');
    window.dispatchEvent(new Event('edusync:receipt-created'));
    return notice;
  } catch {
    return `${notice} La file n’a pas été mise à jour. Vérifiez la sortie papier avant toute réimpression.`;
  }
}

function QuickCheckout({token,can,onOpenCash,schoolName=''}:{token:string;can:(p:string)=>boolean;onOpenCash:()=>void;schoolName?:string}){const collectAttempt=useRef<{sig:string;key:string}|null>(null);const [advOpen,setAdvOpen]=useState(false);const [planFollowed,setPlanFollowed]=useState(false);/* 07/12/2026: the school plan's part for the month being paid (« mois étalé »), sent up by PlanPayment */const [schoolPart,setSchoolPart]=useState<SchoolPart|null>(null);const [planTick,setPlanTick]=useState(0);const [q,setQ]=useState(takeCheckoutQuery);const [hits,setHits]=useState<CheckoutPerson[]>([]);const [cart,setCart]=useState<CheckoutPerson[]>([]);const [active,setActive]=useState<CheckoutPerson|null>(null);useEffect(()=>{setPlanFollowed(false);setAdvOpen(false);setSchoolPart(null)},[active?.enrollment_id]);const [charges,setCharges]=useState<CheckoutCharge[]>([]);const [selected,setSelected]=useState<string[]>([]);const [busy,setBusy]=useState(false);const [msg,setMsg]=useState('');const [amount,setAmount]=useState('');const [oldDebts,setOldDebts]=useState<OldDebt[]>([]);const [requiredByEnrollment,setRequiredByEnrollment]=useState<Record<string,RegistrationBundleDue>>({});const timer=useRef<number | undefined>(undefined);const searchRef=useRef<HTMLInputElement>(null);const [hitIndex,setHitIndex]=useState(0);const [transactionOpen,setTransactionOpen]=useState(false);
 const [basket,setBasket]=useState<BasketLine[]>(()=>loadCashierBasket(token));const [basketNeedsReview,setBasketNeedsReview]=useState(()=>loadCashierBasket(token).length>0);const [basketBusy,setBasketBusy]=useState(false);const [basketActionError,setBasketActionError]=useState('');const [initialBasketRequest]=useState(()=>loadCashierBasketRequest(token));const basketRequest=useRef<{signature:string;key:string}|null>(initialBasketRequest);const [basketDone,setBasketDone]=useState<BasketResult|null>(null);const [lastPay,setLastPay]=useState<{id:string;receipt:string}|null>(null);const [lastFund,setLastFund]=useState<{id:string;receipt:string}|null>(null);const [printCfg,setPrintCfg]=useState<PrintSettings|null>(null);const [preview,setPreview]=useState<{url:string;title:string;ids?:string[]}|null>(null);
 useEffect(()=>{if(can('finance.receipts.read'))getPrintSettings(token).then(setPrintCfg).catch(()=>setPrintCfg(null))},[token]);
 useEffect(()=>()=>{if(preview)URL.revokeObjectURL(preview.url)},[preview]);
 useEffect(()=>{saveCashierBasket(token,basket);if(!basket.length){basketRequest.current=null;saveCashierBasketRequest(token,null)}},[token,basket]);
 const [provisional, setProvisional] = useState<ProvisionalReceipt | null>(null);
 function showProvisional(print: boolean) {
   if (provisional && !openProvisionalReceipt(provisional, schoolName, print))
     toast.error('Autorisez l’ouverture de la fenêtre du reçu pour afficher ou imprimer le document.');
 }
 async function showReceipt(paymentId:string,label:string){try{const b=await printReceipt(token,paymentId,receiptWorkstationFormat()??printCfg?.receipt_format);setPreview({url:URL.createObjectURL(b),title:`Reçu ${label}`,ids:[paymentId]})}catch(e){setMsg(friendlyError(e))}}
 async function showBasketReceipts(r:BasketResult){try{const b=await printBasketReceipts(token,r.basket_id,receiptWorkstationFormat()??printCfg?.receipt_format);setPreview({url:URL.createObjectURL(b),title:'Reçus du panier familial',ids:r.lines.map(l=>l.payment_id)})}catch(e){setMsg(friendlyError(e))}}
 async function printNow(loadPdf:(format?:ReceiptFormat)=>Promise<Blob>,browserError:string,ids?:string[]){
   try{
     // Owner 2026-12-01: printed through the browser too, the receipt leaves « À imprimer » (the queue count goes down).
     const notice=await printReceiptOnWorkstation(loadPdf,()=>setMsg(browserError),ids?()=>{void registerReceiptSubmission(token,ids,'')}:undefined);
     if(notice)setMsg(ids ? await registerReceiptSubmission(token,ids,notice) : notice);
   }catch(e){setMsg(friendlyError(e))}
 }
 // Share the receipt (WhatsApp to the parent…) through the phone's share sheet, else the usual PDF preview (owner, 2026-11-30).
 async function shareReceipt(paymentId:string,label:string){try{await shareOrPreviewPdf(await printReceipt(token,paymentId,printCfg?.receipt_format),`recu_${label}.pdf`,`Reçu ${label}`)}catch(e){toast.error(friendlyError(e))}}
 async function printReceiptNow(paymentId:string,label:string){
   await printNow(format=>printReceipt(token,paymentId,format??printCfg?.receipt_format),`Impossible d’ouvrir le dialogue d’impression pour ${label}. Ouvrez le reçu pour réessayer.`,[paymentId]);
 }
 async function printFundNow(id:string){
   await printNow(()=>advanceFundReceipt(token,id),'Impossible d’ouvrir le dialogue d’impression du reçu du fonds.');
 }
 async function printBasketNow(r:BasketResult){
   await printNow(format=>printBasketReceipts(token,r.basket_id,format??printCfg?.receipt_format),'Impossible d’ouvrir le dialogue d’impression. Ouvrez les reçus pour réessayer.',r.lines.map(line=>line.payment_id));
 }

 const canBasket=can('finance.checkout.family.collect')&&can('finance.checkout.collect');
 useEffect(()=>{window.clearTimeout(timer.current);if(q.trim().length<1){setHits([]);return}timer.current=window.setTimeout(()=>checkoutSearch(token,q).then(x=>{setHits(x.items);setHitIndex(0)}).catch(e=>setMsg(friendlyError(e))),180);return()=>window.clearTimeout(timer.current)},[q,token]);
 // live: another cashier paying the same pupil removes the settled charges here at once — no double collection (2026-11-01)
 useLive(['finance'],()=>{if(active)void checkoutBalance(token,active.enrollment_id).then(x=>setCharges(x.items)).catch(()=>{})});
 // Smart default (owner, 2026-11-01: « nom de l’élève, octobre, OK, reçu »): as soon as the pupil is chosen, the next charge
 // the server recommends (oldest payable month, admission priorities first) is already selected, so the usual payment is
 // « choose the pupil → Encaisser ». The cashier can still change it; nothing is paid without the explicit tap.
 const chooseSeq=useRef(0);
 // Computer desk (owner, 2026-11-01: the desk is used mostly on a computer): the checkout fills exactly the window — the
 // list scrolls inside its column, the payment panel and « Encaisser » never leave the screen (retail POS layout).
 const gridRef=useRef<HTMLDivElement>(null);
 useEffect(()=>{const fit=()=>{const g=gridRef.current;if(!g)return;g.style.height='';if(!isDesk()||innerHeight<520)return;
   const top=g.getBoundingClientRect().top+scrollY;
   // Space the page keeps under the grid: bottom paddings, borders and margins of the grid and its containers.
   let below=0;for(let el:HTMLElement|null=g;el&&el!==document.body;el=el.parentElement){const cs=getComputedStyle(el);below+=(el===g?0:parseFloat(cs.paddingBottom)+parseFloat(cs.borderBottomWidth))+parseFloat(cs.marginBottom)}
   g.style.height=`${Math.max(300,Math.floor(innerHeight-top-below))}px`};
   fit();const ro=typeof ResizeObserver==='undefined'?null:new ResizeObserver(()=>requestAnimationFrame(fit));const g=gridRef.current;if(ro&&g?.parentElement)ro.observe(g.parentElement.parentElement||g.parentElement);
   addEventListener('resize',fit);return()=>{removeEventListener('resize',fit);ro?.disconnect()}},[]);
 // Keyboard (computer): F9 pays the selection, Échap clears the pupil. The latest handlers are read from a ref.
 const keys=useRef({pay:()=>{},clear:()=>{},family:()=>{}});
 useEffect(()=>{const onKey=(e:KeyboardEvent)=>{if(document.querySelector('[role=dialog],[role=alertdialog]'))return;
   if(e.key==='F9'){e.preventDefault();keys.current.pay()}else if(e.key==='F4'){e.preventDefault();keys.current.family()}else if(e.key==='Escape'&&isDesk()){keys.current.clear()}};
   addEventListener('keydown',onKey);return()=>removeEventListener('keydown',onKey)},[]);
 async function preselectRecommended(p:CheckoutPerson,seq:number,bal?:{items:CheckoutCharge[];rhythm?:Rhythm|null}){try{const r=await checkoutRecommended(token,p.enrollment_id);if(seq!==chooseSeq.current||!r?.ready||!r.allocations?.length)return;
   const ids=r.allocations.map(a=>a.charge_id);const plan=bal?rhythmAmount(bal.items,ids,bal.rhythm):null;
   setSelected(prev=>prev.length?prev:ids);setAmount(prev=>prev||String(plan?plan.amount:r.total));
   // Computer: the amount is ready to be typed over, Entrée pays (search → Entrée → Entrée).
   if(isDesk())requestAnimationFrame(()=>{const el=document.getElementById('checkoutAmount') as HTMLInputElement|null;el?.focus();el?.select()})}catch{/* no recommendation: the cashier picks */}}
 async function choose(p:CheckoutPerson){const seq=++chooseSeq.current;setActive(p);setQ('');setHits([]);setSelected([]);setAmount('');setMsg('');setLastPay(null);setBasketDone(null);setRhythmState(null);try{const bal=await checkoutBalance(token,p.enrollment_id);setCharges(bal.items);setRhythmState(bal.rhythm??null);void preselectRecommended(p,seq,bal);const required=await checkoutRegistrationBundle(token,p.enrollment_id).catch(()=>null);if(required)setRequiredByEnrollment(rows=>({...rows,[p.enrollment_id]:required}));if(can('finance.old_debt.read'))setOldDebts((await checkoutOldDebts(token,p.student_id)).items)}catch(e){setMsg(friendlyError(e))}}
 async function addFamily(){if(!active)return;try{const x=await checkoutFamily(token,active.family_id);setCart(old=>[...old,...x.items.filter(n=>!old.some(o=>o.student_id===n.student_id))]);const pairs=await Promise.all(x.items.map(async child=>[child.enrollment_id,await checkoutRegistrationBundle(token,child.enrollment_id).catch(()=>null)] as const));setRequiredByEnrollment(rows=>({...rows,...Object.fromEntries(pairs.filter((pair):pair is readonly [string,RegistrationBundleDue]=>pair[1]!==null))}))}catch(e){setMsg(friendlyError(e))}}
 const [payOptions,setPayOptions]=useState<PaymentOptions|null>(null);const [payMode,setPayMode]=useState('CASH');const [payRef,setPayRef]=useState('');
 // Owner 2026-11-30 (« excellents patterns »): nothing is recorded before the cashier confirms in the summary sheet.
 const [confirmReq,setConfirmReq]=useState<null|'single'|'basket'>(null);
 /* 07/12/2026: the family's payment plan (fiche élève) — its amount is proposed, then spread by checkout_spread */
 const [rhythm,setRhythmState]=useState<Rhythm|null>(null);
 const chosen=charges.filter(c=>selected.includes(c.id));const currencies=[...new Set(chosen.map(c=>c.currency))];const total=chosen.reduce((a,c)=>a+Number(c.remaining),0);/* 08/12/2026 (propriétaire) : with a family plan, the PLAN amount is the default — an empty field never falls back to the ticked months */const plan=rhythmAmount(charges,selected,rhythm);const planDefault=plan&&plan.amount>0?plan.amount:total;const entered=Number(amount||planDefault);/* the school plan's part joins the month it belongs to (paid through the plan) */const partHere=schoolPart&&schoolPart.part>0&&can('finance.anticipation.collect')&&currencies.length===1&&currencies[0]===schoolPart.currency&&schoolPart.currentDue>0&&Math.abs(total-schoolPart.currentDue)<0.005?schoolPart:null;const planMode=!!partHere&&entered>total+0.004&&entered<=total+partHere.part+0.004;/* 07/12/2026: money beyond the ticked months pays the next ones (checkout_spread) */const spread=entered>total&&currencies.length===1&&!planMode?spreadAmount(charges,selected,entered):null;const payIds=spread?spread.ids:selected;const excess=spread?spread.excess:0;const nextCharge=nextUnlocked(charges,selected);const fundAllowed=can('finance.advance_funds.receive')&&payOptions?.advance_payments_enabled===true;const valid=selected.length>0&&currencies.length===1&&entered>0&&(excess===0||fundAllowed);
 /* mandatory plan or parent already joined: the month's part is proposed with the month, nothing to type (07/12/2026) */
 useEffect(()=>{if(partHere&&(amount===''||Math.abs(Number(amount)-total)<0.005))setAmount(String(total+partHere.part))},[partHere?.planId,partHere?.month,partHere?.part,total]);
 /* whatever way the month was ticked (recommendation late, ticked by hand), the field shows the plan amount */
 useEffect(()=>{if(plan&&!partHere&&amount==='')setAmount(String(plan.amount))},[plan?.amount,selected.join(',')]);
 const selectable=(c:CheckoutCharge,sel:string[]=selected)=>c.eligible||((c.requires?.length??0)>0&&(c.requires??[]).every(r=>sel.includes(r)));function toggle(c:CheckoutCharge){if(!selectable(c)&&!selected.includes(c.id))return;setSelected(prev=>{const month=[c.id,...(c.together??[])];let next=prev.includes(c.id)?prev.filter(x=>!month.includes(x)):[...prev,...month.filter(x=>!prev.includes(x))];if(prev.includes(c.id))next=next.filter(id=>!(charges.find(x=>x.id===id)?.requires??[]).some(r=>month.includes(r)));const due=charges.filter(x=>next.includes(x.id)).reduce((a,x)=>a+Number(x.remaining),0);/* 08/12/2026: a family plan stays the default when a month is ticked by hand */const fam=rhythmAmount(charges,next,rhythm);setAmount(String((fam&&fam.amount>0?fam.amount:due)||''));return next})}
 async function nextMonth(){if(!active)return;try{const r=await checkoutRecommended(token,active.enrollment_id);if(!r.ready){setMsg(r.reason||'Aucune action conseillée');return}const ids=r.allocations.map(a=>a.charge_id);setSelected(ids);setAmount(r.total);setMsg(`Action conseillée : ${r.label} · ${money(r.total,r.currency||schoolCurrency())}`)}catch(e){setMsg(friendlyError(e))}}const [bundle,setBundle]=useState<{ready:boolean;items:{id:string}[];totals:Record<string,string>}|null>(null);useEffect(()=>{setBundle(null);if(active)checkoutFeeBundle(token,active.enrollment_id).then(setBundle).catch(()=>setBundle(null))},[active?.enrollment_id,charges.length]);function selectBundle(){if(!bundle)return;const ids=bundle.items.map(i=>i.id);setSelected(ids);setAmount(String(charges.filter(c=>ids.includes(c.id)).reduce((a,c)=>a+Number(c.remaining),0)))}

 useEffect(()=>{paymentOptions(token).then(o=>{setPayOptions(o);if(o&&!o.accepted_modes.includes('CASH'))setPayMode(o.accepted_modes[0])}).catch(()=>setPayOptions(null))},[token]);
 function requestPay(){if(!active||!valid||busy||!can('finance.checkout.collect'))return;setConfirmReq('single')}
 function requestBasket(){if(basketBusy||!basket.length||!canBasket||basketNeedsReview||basketMissing.length||Object.keys(basketTotals).length!==1){void collectBasket();return}setConfirmReq('basket')}
 async function pay(o?:{mode:string;ref:string}){
  if(!active||!valid||!can('finance.checkout.collect'))return;
  const useMode=o?.mode??payMode,useRef=o?.ref??payRef;
  setBusy(true);setMsg('');setProvisional(null);
  try{
   const body={enrollment_id:active.enrollment_id,charge_ids:payIds,amount:String(entered),currency:currencies[0],mode:useMode,reference:useMode==='CASH'?null:useRef.trim()||null};
   // Same attempt (same pupil, obligations, amount, mode) = same key: a retry after a lost answer is never paid twice.
   if(planMode&&partHere){
    const pb={enrollment_id:active.enrollment_id,plan_id:partHere.planId,contribution_month:partHere.month,amount:String(entered),currency:currencies[0],mode:useMode,reference:body.reference};
    const psig=JSON.stringify(pb);if(collectAttempt.current?.sig!==psig)collectAttempt.current={sig:psig,key:crypto.randomUUID()};
    const r=await checkoutCollectPlan(token,pb,collectAttempt.current.key);collectAttempt.current=null;
    setMsg(`Paiement enregistré · reçu ${r.receipt_number} · ${r.allocations.map(x=>`${x.label} ${money(x.amount,r.currency)}`).join(' · ')}. Reçu en attente d’impression.`);
    toast.success(`Paiement enregistré avec la part du plan · reçu ${r.receipt_number}`);setLastPay({id:r.id,receipt:r.receipt_number});setLastFund(null);
    if(printCfg?.receipt_policy==='AUTO_PREVIEW'&&can('finance.receipts.print'))void showReceipt(r.id,r.receipt_number);
    window.dispatchEvent(new Event('edusync:receipt-created'));setPlanTick(t=>t+1);
    setBasketDone(null);setSelected([]);setAmount('');setPayRef('');if(isDesk())searchRef.current?.focus();
    void checkoutBalance(token,active.enrollment_id).then(x=>setCharges(x.items)).catch(()=>{});
    return;
   }
   const sig=JSON.stringify(body);if(collectAttempt.current?.sig!==sig)collectAttempt.current={sig,key:crypto.randomUUID()};const attemptKey=collectAttempt.current.key;
   if(excess>0){
    const r=await checkoutCollectWithFund(token,body,attemptKey);
    // robot des deux caissiers (01/01/2027): without network the payment AND its surplus are kept on the device (one queued
    // operation) — the answer has no receipt yet. Reading r.payment crashed and the cashier read « Connexion interrompue :
    // l’opération n’a pas pu être confirmée. Réessayez », with the same selection still on the screen.
    const kept=r as typeof r & {offline_queued?: boolean; operation_id: string; queued_at: string};
    if(kept.offline_queued){
     setProvisional({operationId:kept.operation_id, queuedAt:kept.queued_at, lines:[{
       child:[active.last_name,active.middle_name,active.first_name].filter(Boolean).join(' '),
       classLabel:active.class_label, labels:charges.filter(c=>payIds.includes(c.id)).map(c=>c.label),
       amount:body.amount, currency:body.currency,
     }]});
     setMsg(`Hors connexion : paiement de ${money(entered,currencies[0])} enregistré sur cet appareil, dont ${money(excess,currencies[0])} d’excédent gardé comme fonds anticipé. Tout sera envoyé automatiquement au retour de la connexion ; les reçus définitifs (paiement et fonds anticipé) seront alors disponibles.`);
     toast.success('Paiement et excédent gardés sur cet appareil : synchronisation automatique');
     collectAttempt.current=null;setLastPay(null);setLastFund(null);setSelected([]);setAmount('');setPayRef('');if(isDesk())searchRef.current?.focus();
     void checkoutBalance(token,active.enrollment_id).then(x=>setCharges(x.items)).catch(()=>{});
     return;
    }
    setMsg(`Paiement enregistré · reçu ${r.payment.receipt_number}. Excédent ${money(r.fund_amount,currencies[0])} reçu comme fonds anticipé · reçu ${r.fund.receipt_number}. Reçus en attente d’impression. L’impression reste séparée.`);
    toast.success('Paiement et fonds anticipé enregistrés');
    setLastPay({id:r.payment.id,receipt:r.payment.receipt_number});
    setLastFund({id:r.fund.id,receipt:r.fund.receipt_number});
   }else{
    const r=await checkoutCollect(token,body,attemptKey);
    const queued = r as typeof r & {offline_queued?: boolean; operation_id: string; queued_at: string};
    if(queued.offline_queued){
     setProvisional({operationId:queued.operation_id, queuedAt:queued.queued_at, lines:[{
       child:[active.last_name,active.middle_name,active.first_name].filter(Boolean).join(' '),
       classLabel:active.class_label, labels:charges.filter(c=>payIds.includes(c.id)).map(c=>c.label),
       amount:body.amount, currency:body.currency,
     }]});
     setMsg(`Hors connexion : paiement de ${money(entered,currencies[0])} enregistré sur cet appareil. Il sera envoyé automatiquement au retour de la connexion ; le reçu définitif sera alors disponible.`);
     toast.success('Paiement gardé sur cet appareil : synchronisation automatique');
     collectAttempt.current=null;setLastPay(null);setLastFund(null);setSelected([]);setAmount('');setPayRef('');if(isDesk())searchRef.current?.focus();
     void checkoutBalance(token,active.enrollment_id).then(x=>setCharges(x.items)).catch(()=>{});
     return;
    }
    setMsg(`Paiement enregistré · reçu ${r.receipt_number}. Reçu en attente d’impression. L’impression reste un choix séparé.`);
    toast.success(`Paiement enregistré · reçu ${r.receipt_number}`);
    setLastPay({id:r.id,receipt:r.receipt_number});setLastFund(null);
    if(printCfg?.receipt_policy==='AUTO_PREVIEW'&&can('finance.receipts.print'))void showReceipt(r.id,r.receipt_number);
   }
   collectAttempt.current=null;   // paid: the next payment is a new attempt
   window.dispatchEvent(new Event('edusync:receipt-created'));
   setBasketDone(null);setSelected([]);setAmount('');setPayRef('');if(isDesk())searchRef.current?.focus();
   void checkoutBalance(token,active.enrollment_id).then(x=>setCharges(x.items)).catch(()=>setMsg(m=>m+' Actualisez les obligations avant le prochain paiement.'));
  }catch(e){setMsg(friendlyError(e))}finally{setBusy(false)}
 }

 const sameFamily=!basket.length||basket[0].family_id===active?.family_id;
 function addToBasket():boolean{if(!active||!valid||entered>total||!sameFamily)return false;const cur=currencies[0] as 'CDF'|'USD';const line:BasketLine={enrollment_id:active.enrollment_id,family_id:active.family_id,child:`${active.first_name} ${active.last_name} · ${active.class_label}`,charge_ids:[...selected],labels:chosen.map(c=>c.period_label||c.label),amount:String(entered),currency:cur};
  setBasket(prev=>[...prev.filter(l=>!(l.enrollment_id===line.enrollment_id&&l.currency===line.currency)),line]);setSelected([]);setAmount('');setBasketDone(null);setLastPay(null);setBasketActionError('');toast.success('Ajouté au panier familial');return true}
 // Family flow (owner, 2026-11-01): once a child is in the basket, the next child of the family not yet in it opens by
 // itself with its recommended charge, so a family is « Entrée » per child, then « Encaisser le panier ».
 function addAndNext(){if(!active)return;const added=active.enrollment_id;if(!addToBasket())return;
  const inBasket=new Set([...basket.map(l=>l.enrollment_id),added]);const next=cart.find(p=>!inBasket.has(p.enrollment_id));
  if(next){void choose(next);return}
  setTransactionOpen(false);if(isDesk())requestAnimationFrame(()=>document.getElementById('basketCollectBtn')?.focus())}
 /** Family mode: « + Ajouter un enfant » was used or a basket is open — Entrée then fills the basket instead of paying one child. */
 const familyMode=canBasket&&(basket.length>0||cart.length>1);
 keys.current={pay:()=>{if(familyMode&&basket.length>0&&!selected.length){requestBasket();return}requestPay()},clear:()=>{setActive(null);setCharges([]);setSelected([]);searchRef.current?.focus()},family:()=>{void addFamily()}};
 async function collectBasket(o?:{mode:string;ref:string}){
  if(basketBusy)return;
  const useMode=o?.mode??payMode,useRef=o?.ref??payRef;
  if(!basket.length){setBasketActionError('Ajoutez au moins un enfant avant d’encaisser.');return}
  if(!canBasket){setBasketActionError('Ce compte n’est pas autorisé à encaisser un panier familial.');return}
  if(basketNeedsReview){setBasketActionError('Le panier retrouvé doit être vérifié avant l’encaissement.');void reviewRestoredBasket();return}
  if(basketMissing.length){setBasketActionError(`${basketMissing.length} obligation(s) d’inscription doivent être réglées d’abord. Utilisez « Régler d’abord ces obligations ».`);return}
  setBasketBusy(true);setBasketActionError('');setMsg('');setProvisional(null);
  try{
   const body={family_id:basket[0].family_id,lines:basket.map(({enrollment_id,charge_ids,amount,currency})=>({enrollment_id,charge_ids,amount,currency})),mode:useMode,reference:useMode==='CASH'?null:useRef.trim()||null};
   const signature=JSON.stringify(body);
   if(basketRequest.current?.signature!==signature){basketRequest.current={signature,key:crypto.randomUUID()};saveCashierBasketRequest(token,basketRequest.current)}
   const r=await familyCollect(token,body,basketRequest.current.key);
   const queued = r as typeof r & {offline_queued?: boolean; operation_id: string; queued_at: string};
   if(queued.offline_queued){
    setProvisional({operationId:queued.operation_id, queuedAt:queued.queued_at, lines:basket.map(l=>({
      child:l.child, labels:l.labels, amount:l.amount, currency:l.currency,
    }))});
    basketRequest.current=null;saveCashierBasketRequest(token,null);setBasket([]);setLastPay(null);setMsg('Hors connexion : encaissement familial enregistré sur cet appareil. Il sera envoyé automatiquement ; les reçus définitifs arriveront à la synchronisation.');
    toast.success('Encaissement familial gardé sur cet appareil');
    if(active)void checkoutBalance(token,active.enrollment_id).then(x=>setCharges(x.items)).catch(()=>setMsg(m=>m+' Actualisez les obligations avant le prochain paiement.'));
    return;
   }
   basketRequest.current=null;saveCashierBasketRequest(token,null);setBasketDone(r);setBasket([]);setLastPay(null);setPayRef('');toast.dismiss();toast.success(`Panier enregistré · ${r.lines.length} reçu(s)`);
   window.dispatchEvent(new Event('edusync:receipt-created'));
   if(active)void checkoutBalance(token,active.enrollment_id).then(x=>setCharges(x.items)).catch(()=>setMsg(m=>m+' Paiement enregistré ; actualisez les obligations avant le prochain paiement.'));
   if(printCfg?.receipt_policy==='AUTO_PREVIEW'&&can('documents.receipts.bundle.print'))void showBasketReceipts(r);
  }catch(e){setBasketActionError(friendlyError(e))}
  finally{setBasketBusy(false)}
 }
 const basketTotals=basket.reduce((a,l)=>({...a,[l.currency]:(a[l.currency]||0)+Number(l.amount)}),{} as Record<string,number>);
 async function reviewRestoredBasket(){
  if(!basket.length){setBasketNeedsReview(false);return}
  try{setBasketBusy(true);const family=basket[0].family_id;
   if(basket.some(line=>line.family_id!==family))throw new Error('Le brouillon contient plusieurs familles. Videz-le et recommencez.');
   const results=await Promise.all(basket.map(async line=>({line,balance:await checkoutBalance(token,line.enrollment_id),
     priorities:await checkoutRegistrationBundle(token,line.enrollment_id)})));
   setRequiredByEnrollment(old=>({...old,...Object.fromEntries(results.map(({line,priorities})=>[line.enrollment_id,priorities]))}));
   const people=await checkoutFamily(token,family);if(!people.items.length)throw new Error('La famille du panier n’est plus disponible.');setCart(people.items);
   if(!active||active.family_id!==family)await choose(people.items[0]);
   setTransactionOpen(true);
   for(const {line,balance} of results){const selected=balance.items.filter(c=>line.charge_ids.includes(c.id));
    if(selected.length!==line.charge_ids.length||selected.some(c=>c.currency!==line.currency)||Number(line.amount)>selected.reduce((n,c)=>n+Number(c.remaining),0))
     throw new Error(`Le montant ou les frais de ${line.child} ont changé. Modifiez cette ligne avant l’encaissement.`);
    const chosen=new Set(line.charge_ids);
    for(const charge of selected){const missing=(charge.requires??[]).find(id=>!chosen.has(id));
     if(missing){const earlier=balance.items.find(c=>c.id===missing);
      throw new Error(`${line.child} : ${charge.period_label||charge.label} exige d’abord ${earlier?.period_label||earlier?.label||'une période antérieure'}. Modifiez cette ligne du panier avant d’encaisser.`)}
    }
   }
   setBasketNeedsReview(false);setBasketActionError('');
   setMsg('Panier retrouvé et obligations vérifiées. Confirmez le montant avant d’encaisser.');
  }catch(e){const detail=friendlyError(e);setBasketActionError(detail);setMsg(detail);setTransactionOpen(true)}finally{setBasketBusy(false)}
 }

  useEffect(()=>{const focus=(e:KeyboardEvent)=>{if(e.key==='F2'){e.preventDefault();searchRef.current?.focus();searchRef.current?.select()}};window.addEventListener('keydown',focus);return()=>window.removeEventListener('keydown',focus)},[]);
  function searchKeys(e:React.KeyboardEvent<HTMLInputElement>){if(e.key==='ArrowDown'&&hits.length){e.preventDefault();setHitIndex(i=>(i+1)%hits.length)}else if(e.key==='ArrowUp'&&hits.length){e.preventDefault();setHitIndex(i=>(i-1+hits.length)%hits.length)}else if(e.key==='Enter'&&hits.length){e.preventDefault();void choose(hits[hitIndex]??hits[0])}else if(e.key==='Escape'){setHits([]);setHitIndex(0)}}
  function choosePrerequisites(c:CheckoutCharge){const needed=(c.requires??[]).filter(id=>charges.some(row=>row.id===id&&Number(row.remaining)>0));if(!needed.length){setMsg(c.lock_reason||'Ce frais ne peut pas encore être encaissé.');return}setSelected(needed);setAmount(String(charges.filter(row=>needed.includes(row.id)).reduce((sum,row)=>sum+Number(row.remaining),0)));setMsg(`Réglez d’abord ${needed.length} obligation(s) prioritaire(s) pour ${active?.first_name??'cet élève'}. Votre famille reste sélectionnée.`);setTransactionOpen(true)}
  async function editBasketLine(l:BasketLine){const person=cart.find(p=>p.enrollment_id===l.enrollment_id)||active;if(!person)return;await choose(person);setSelected(l.charge_ids);setAmount(l.amount);setBasket(rows=>rows.filter(x=>x!==l));setTransactionOpen(false)}
  const requiredHere=requiredByEnrollment[active?.enrollment_id||''];
  const dueHere=requiredHere?.ready?requiredHere.items.filter(item=>Number(item.balance)>0):[];
  const selectedOther=selected.some(id=>!dueHere.some(item=>item.charge_id===id));
  const missingHere=selectedOther?dueHere.filter(item=>!selected.includes(item.charge_id)):[];
  function fixCurrentPriorities(){
   const currency=currencies[0]||dueHere[0]?.currency;
   const required=dueHere.filter(item=>item.currency===currency);
   if(required.length!==dueHere.length){setMsg('Les obligations prioritaires en FC et USD doivent être encaissées séparément.');return}
   const ids=[...new Set([...selected,...required.map(item=>item.charge_id)])];
   setSelected(ids);setAmount(String(charges.filter(c=>ids.includes(c.id)).reduce((sum,c)=>sum+Number(c.remaining),0)));
   setMsg(`${required.length} obligation(s) d’inscription ajoutée(s). Vérifiez le total avant d’encaisser.`);
   setTransactionOpen(true);
  }
  const basketMissing=basket.flatMap(line=>(requiredByEnrollment[line.enrollment_id]?.ready?requiredByEnrollment[line.enrollment_id].items:[])
   .filter(item=>Number(item.balance)>0&&item.currency===line.currency&&!line.charge_ids.includes(item.charge_id))
   .map(item=>({line,item})));
  async function fixBasketPriorities(){
   try{
    const refreshed=await Promise.all([...new Set(basket.map(line=>line.enrollment_id))].map(async id=>[id,(await checkoutBalance(token,id)).items] as const));
    const balances=Object.fromEntries(refreshed);
    setBasket(rows=>rows.map(line=>{
     const required=(requiredByEnrollment[line.enrollment_id]?.items||[]).filter(item=>Number(item.balance)>0&&item.currency===line.currency);
     const ids=[...new Set([...line.charge_ids,...required.map(item=>item.charge_id)])];
     const relevant=(balances[line.enrollment_id]||[]).filter(c=>ids.includes(c.id));
     return {...line,charge_ids:ids,labels:relevant.map(c=>c.period_label||c.label),amount:String(relevant.reduce((sum,c)=>sum+Number(c.remaining),0))};
    }));
    setMsg('Obligations d’inscription ajoutées au panier. Vérifiez le nouveau total avant d’encaisser.');
   }catch(e){setMsg(friendlyError(e))}
  }
  // 07/12/2026: ticking November brings December up here at once (no need to open « À venir »); 1re tranche → 2e tranche.
  const upNext=nextCharge?[nextCharge.id,...(nextCharge.together??[])]:[];
  const payable=charges.filter(c=>Number(c.remaining)>0&&(c.eligible||upNext.includes(c.id)||(selected.includes(c.id)&&selectable(c))));
  const conditional=charges.filter(c=>Number(c.remaining)>0&&!payable.includes(c));
  const renderCharge=(c:CheckoutCharge)=><button type="button" key={c.id} className={`chargeRow ${selected.includes(c.id)?'selected':''} ${!selectable(c)&&!selected.includes(c.id)?'locked':''} ${upNext.includes(c.id)?'upNext':''}`} onClick={()=>selected.includes(c.id)||selectable(c)?toggle(c):choosePrerequisites(c)}><span className="check">{selected.includes(c.id)?<NavGlyph g="check" size={15}/>:selectable(c)?'':<NavGlyph g="lock" size={14}/>}</span><span><b>{c.label}</b><small>{upNext.includes(c.id)?'Ensuite · ':''}{c.period_label||'Frais ponctuel'}{c.lock_reason&&!upNext.includes(c.id)?` · ${c.lock_reason}`:''}</small></span><span><small>Payé</small>{money(c.paid_amount,c.currency)}</span><span><small>Reste</small><b>{money(c.remaining,c.currency)}</b></span></button>;

 return <section className="checkoutWorkspace posWorkspace">
  <div className="posGrid" ref={gridRef}>{basketNeedsReview&&basket.length>0&&!active&&<div className="posResumeDraft" role="status"><b>Panier familial retrouvé</b><span>{basket.length} enfant(s) · vérifiez les montants actuels avant d’encaisser.</span>{basketActionError&&<p className="basketActionError" role="alert">{basketActionError}</p>}<button type="button" disabled={basketBusy} onClick={()=>void reviewRestoredBasket()}>Reprendre et vérifier</button></div>}
    <div className="posLeft"><div className="checkoutSearch"><label>Recherche globale</label><div className="checkoutSearchBox"><span aria-hidden="true"><NavGlyph g="search" size={17}/></span><input ref={searchRef} autoFocus value={q} onKeyDown={searchKeys} onChange={e=>{setQ(e.target.value);setHitIndex(0)}} aria-label="Rechercher un élève ou une famille" placeholder="Nom, matricule, famille ou téléphone…"/><kbd>F2</kbd></div>{hits.length>0&&<div className="checkoutHits">{hits.map(p=><button key={p.student_id} className={hitIndex===hits.indexOf(p)?'active':''} onClick={()=>void choose(p)}><b>{p.last_name} {p.middle_name} {p.first_name}</b><span>{p.matricule} · {p.class_label}</span><small>{p.family_name}{p.phone?` · ${p.phone}`:''}</small></button>)}</div>}<p className="speedHint">Les résultats s’affichent dès les premières lettres.</p></div>{active?<><div className="payerStrip"><div className="payerAvatar">{active.last_name[0]}{active.first_name[0]}</div><div><b>{active.last_name} {active.middle_name} {active.first_name}</b><span>{active.matricule} · {active.class_label}</span><small>Famille : {active.family_name||'—'}</small></div><button onClick={()=>void addFamily()}>+ Ajouter un enfant</button><button onClick={()=>{setActive(null);setCharges([]);setSelected([])}}>Effacer</button></div>{cart.length>0&&<div className="familyChips">{cart.map(p=><button key={p.student_id} className={p.student_id===active.student_id?'active':''} onClick={()=>void choose(p)}>{p.first_name} · {p.class_label}</button>)}</div>}{oldDebts.length>0&&<div className="oldDebtNotice"><b>Dette d’une année antérieure détectée</b><span>{oldDebts.length} solde(s) restent ouverts. Vous pouvez les encaisser sans changer l’année scolaire de l’application.</span><div className="familyChips">{[...new Map(oldDebts.map(d=>[d.enrollment_id,d])).values()].map(d=><button key={d.enrollment_id} onClick={()=>void choose({...active!,enrollment_id:d.enrollment_id,class_label:d.class_label} as CheckoutPerson)}>{d.academic_year} · {money(oldDebts.filter(x=>x.enrollment_id===d.enrollment_id).reduce((n,x)=>n+Number(x.remaining),0),d.currency)}</button>)}</div></div>}<div className="chargeToolbar"><div><b>Frais à payer</b><span>{charges.filter(c=>Number(c.remaining)>0).length} obligation(s) ouverte(s)</span></div><button onClick={()=>void nextMonth()}>Action conseillée</button>{bundle?.ready&&bundle.items.length>0&&<button onClick={selectBundle}>Journal + écusson</button>}</div>
      {missingHere.length>0&&<div className="posPriorityBlock" role="alert"><b>Paiement bloqué : obligations d’inscription</b><p>{missingHere.length} obligation(s) doivent être réglées avant les autres frais.</p><ul>{missingHere.map(item=><li key={item.charge_id}>{active?.first_name} · {item.label} · {money(item.balance,item.currency)}</li>)}</ul><button type="button" onClick={fixCurrentPriorities}>Régler d’abord ces obligations</button></div>}
      <div className="posChargeGroup"><h3>À payer maintenant <small>{payable.length}</small></h3><div className="chargeList">{payable.map(renderCharge)}{payable.length===0&&<div className="checkoutEmpty">Aucun frais immédiatement payable.</div>}</div></div>
      {conditional.length>0&&<details className="posChargeGroup"><summary>À venir · obligations sous conditions <small>{conditional.length}</small></summary><div className="chargeList">{conditional.map(renderCharge)}</div></details>}
      <details className="posChargeGroup"><summary>Déjà soldées / historique</summary><p>Consultez le compte de l’élève pour les paiements déjà enregistrés.</p></details>
    </>:<div className="checkoutWelcome"><b>1. Recherchez · 2. Sélectionnez · 3. Encaissez</b><p>Toutes les échéances restent visibles. Mensualités, tranches et frais périodiques ordonnés sont verrouillés tant que l’échéance précédente n’est pas soldée.</p></div>}</div>
    {active&&<aside className={`posRight ${transactionOpen?'open':''}`} aria-label="Transaction active">
      <div className="posMobileHead"><b>Transaction</b><button type="button" onClick={()=>setTransactionOpen(false)} aria-label="Fermer la transaction">×</button></div>
      <p className="posKeys" aria-hidden="true">{familyMode?<><kbd>Entrée</kbd> au panier, enfant suivant · <kbd>F9</kbd> encaisser le panier</>:<><kbd>Entrée</kbd> ou <kbd>F9</kbd> encaisser · <kbd>F4</kbd> famille</>} · <kbd>Échap</kbd> effacer · <kbd>F2</kbd> rechercher</p>
      {basketMissing.length>0&&<div className="posPriorityBlock" role="alert"><b>Panier bloqué : obligations d’inscription</b><p>{basketMissing.length} obligation(s) doivent être ajoutées avant les autres frais.</p><ul>{basketMissing.map(({line,item})=><li key={line.enrollment_id+item.charge_id}>{line.child} · {item.label} · {money(item.balance,item.currency)}</li>)}</ul><button type="button" onClick={()=>void fixBasketPriorities()}>Régler d’abord ces obligations</button></div>}
      <div className="posBasketSummary"><b>Famille {active.family_name||'sélectionnée'}</b><small>{basket.length} enfant(s) dans le panier</small>{basketNeedsReview&&<button type="button" onClick={()=>void reviewRestoredBasket()} disabled={basketBusy}>Vérifier le panier retrouvé</button>}</div>
      {basket.length>0&&<div className="basketPanel" aria-label="Panier familial"><div className="basketHead"><b><NavGlyph g="cart" size={17}/>Panier familial · {basket.length} ligne(s)</b><button className="es-btn es-btn-ghost" onClick={()=>setBasket([])}>Vider</button></div>
  <ul>{basket.map(l=><li key={l.enrollment_id+l.currency}><div><b>{l.child}</b><small>{l.labels.join(' · ')}</small><button className="posEditLine" onClick={()=>void editBasketLine(l)}>Modifier</button></div><span>{money(l.amount,l.currency)}</span><button aria-label={`Retirer ${l.child}`} onClick={()=>setBasket(prev=>prev.filter(x=>x!==l))}><NavGlyph g="close" size={15}/></button></li>)}</ul>
  <div className="basketFoot"><div>{Object.entries(basketTotals).map(([c,v])=><span key={c}>Total {c==='CDF'?'FC':c} <b>{money(v,c)}</b></span>)}<small>Un reçu par élève. FC et USD restent séparés.</small></div><div className="basketPaymentMode"><label>Mode de paiement du panier<select aria-label="Mode de paiement du panier" value={payMode} onChange={e=>{setPayMode(e.target.value);setBasketActionError('')}}>{(payOptions?.accepted_modes??['CASH']).map(m=><option key={m} value={m}>{PAY_MODE_LABEL[m]??m}</option>)}</select></label>{payMode!=='CASH'&&<label>Référence de transaction<input aria-label="Référence de transaction du panier" value={payRef} maxLength={80} onChange={e=>{setPayRef(e.target.value);setBasketActionError('')}} autoComplete="off"/></label>}</div>{basketActionError&&<p className="basketActionError" role="alert">{basketActionError}{basketActionError.includes('caisse ouverte')&&can('finance.cash.read')&&<button type="button" onClick={onOpenCash}>Ouvrir la caisse</button>}</p>}<button id="basketCollectBtn" className="collectBtn" disabled={basketBusy} onClick={()=>requestBasket()}>{basketBusy?'Encaissement…':'Encaisser le panier'}</button></div></div>}
 {basketDone&&<div className="checkoutMessage basketDone" role="status"><b>Panier encaissé · {basketDone.lines.length} reçu(s){basketDone.replayed?' (déjà enregistré)':''}</b><ul>{basketDone.lines.map(l=><li key={l.payment_id}>{l.first_name} {l.last_name} · {l.receipt_number} · {money(l.amount,l.currency)}</li>)}</ul>{can('documents.receipts.bundle.print')&&can('finance.receipts.print')&&<><button className={printCfg?.receipt_policy==='PROPOSE'?'receiptBtn strong':'receiptBtn'} onClick={()=>void printBasketNow(basketDone)}><NavGlyph g="print" size={15}/>Imprimer les reçus</button><button className="receiptBtn" onClick={()=>void showBasketReceipts(basketDone)}>Ouvrir les reçus</button></>}</div>}
 {((basket.length===0&&!basketDone)||chosen.length>0)&&<div className="checkoutPay" role="region" aria-label="Paiement"><div className="posSelection"><b>Transaction active · {active?.first_name} {active?.last_name}</b>{chosen.length?<ul>{chosen.map(c=><li key={c.id}><span>{c.period_label||c.label}</span><strong>{money(c.remaining,c.currency)}</strong></li>)}{spread?.added.map(a=><li key={a.id} className="spreadLine"><span>{a.label}<small>{a.partial?`partiel · reste ${money(a.due-a.applied,currencies[0])}`:'ajouté avec le surplus'}</small></span><strong>{money(a.applied,currencies[0])}</strong></li>)}{planMode&&partHere&&<li className="spreadLine"><span>Part du plan · {partHere.target}<small>{partHere.planName}</small></span><strong>{money(entered-total,currencies[0])}</strong></li>}</ul>:<small>Choisissez les obligations dans la colonne de gauche.</small>}</div><div className="advancePanel">{partHere&&<div className="rhythmLine" role="note"><span>Plan de l’école <b>{partHere.planName}</b> : part de {partHere.target} <b>{money(partHere.part,partHere.currency)}</b> avec ce mois{planMode?' · incluse':''}</span>{!planMode&&<button type="button" className="softBtn" onClick={()=>setAmount(String(total+partHere.part))}>Ajouter la part</button>}</div>}{planFollowed&&!partHere&&<div className="rhythmLine" role="note"><span>Cet élève suit un <b>plan de l’école</b> : encaissez ce mois avec sa part du plan.</span><button type="button" className="softBtn" onClick={()=>{setAdvOpen(true);requestAnimationFrame(()=>document.querySelector('.planPanel')?.scrollIntoView({behavior:'smooth',block:'center'}))}}>Aller au plan</button></div>}{plan&&rhythm&&<div className="rhythmLine" role="note"><span>Plan de la famille : <b>{money(Number(rhythm.amount),rhythm.currency)}</b> à chaque passage{rhythm.until_month?` · tout soldé en ${monthName(rhythm.until_month)}`:''}{plan.last?' · dernier versement : il complète tout':''}{!plan.last&&Number(amount||0)>0&&Number(amount)<plan.reachable?` · après ce versement : reste ${money(plan.reachable-Number(amount),rhythm.currency)}`:''}</span>{entered!==plan.amount?<button type="button" className="softBtn" onClick={()=>setAmount(String(plan.amount))}>Revenir au plan : {money(plan.amount,rhythm.currency)}</button>:total>0&&Math.abs(total-plan.amount)>0.004&&<button type="button" className="softBtn" onClick={()=>setAmount(String(total))}>Seulement {chosen.length===1?(chosen[0].period_label||chosen[0].label).toLowerCase():'les mois cochés'} : {money(total,rhythm.currency)}</button>}</div>}<label htmlFor="checkoutAmount">Montant remis par le parent</label><div className="amountEntry"><input id="checkoutAmount" aria-label="Montant remis par le parent" inputMode="decimal" onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();if(familyMode)addAndNext();else requestPay()}}} title="Entrée : encaisser (famille : mettre au panier)" value={amount} onChange={e=>setAmount(e.target.value)} placeholder={String(planDefault||0)}/><b>{currencies[0]==='CDF'?'FC':currencies[0]||''}</b></div>{payOptions&&(payOptions.accepted_modes.length>1||payOptions.accepted_modes[0]!=='CASH')?<div className="payModeRow"><label>Mode de paiement<select value={payMode} onChange={e=>setPayMode(e.target.value)}>{(payOptions?.accepted_modes??['CASH']).map(m=><option key={m} value={m}>{PAY_MODE_LABEL[m]??m}</option>)}</select></label>{payMode!=='CASH'&&<label>Référence (n° de transaction)<input value={payRef} maxLength={80} onChange={e=>setPayRef(e.target.value)} autoComplete="off"/></label>}</div>:null}{excess>0&&<div className="advanceBlocked" role="status"><span>Plus rien à payer après {spread?.added.length?spread.added[spread.added.length-1].label:'ces frais'} : {money(excess,currencies[0]||schoolCurrency())} en trop. {fundAllowed?'Ils seront gardés en fonds anticipé (reçu distinct).':'Fonds anticipés indisponibles ou non autorisés pour ce compte : rendez la différence.'}</span><button type="button" onClick={()=>setAmount(String(entered-excess))}>Rendre {money(excess,currencies[0]||schoolCurrency())} au parent</button></div>}{!spread&&nextCharge&&selected.length>0&&<div className="amountChips"><button type="button" onClick={()=>toggle(nextCharge)}>+ {nextCharge.period_label||nextCharge.label} · total {money(total+[nextCharge.id,...(nextCharge.together??[])].reduce((a,id)=>a+Number(charges.find(x=>x.id===id)?.remaining||0),0),currencies[0]||schoolCurrency())}</button></div>}</div><div className="checkoutFooter"><div>{spread?.added.length?<><span>À encaisser</span><b>{money(entered-excess,currencies[0])}</b><small>{selected.length} frais choisi(s) · {spread.added.length} mois ajouté(s) avec le surplus</small></>:<><span>Obligations sélectionnées</span><b>{currencies.length===1?money(total,currencies[0]):selected.length?'Séparez FC / USD':'0'}</b><small>{selected.length} frais sélectionné(s)</small></>}</div><div className="collectActions">{canBasket&&cart.length>0&&<button className="basketBtn" disabled={!valid||entered>total||!sameFamily} title={!sameFamily?'Le panier contient déjà une autre famille':entered>total?'Le panier n’accepte pas d’avance':undefined} onClick={addAndNext}><NavGlyph g="cart" size={16}/>Ajouter au panier</button>}<button className="collectBtn" disabled={!valid||busy||!can('finance.checkout.collect')} onClick={()=>requestPay()}>{busy?'Validation…':'Encaisser maintenant'}</button></div></div></div>}
       <details className={`posAdvanced ${planFollowed?'planOn':''}`} open={advOpen} onToggle={e=>setAdvOpen((e.currentTarget as HTMLDetailsElement).open)}><summary>{planFollowed?'Plan anticipé de cet élève : encaisser selon le plan':'Avances et plans de paiement'}</summary>{(can('finance.anticipation_plans.read')||can('finance.anticipation.collect')||can('finance.anticipation_membership.set'))&&<PlanPayment key={active.enrollment_id+':'+planTick} onPreview={setSchoolPart} token={token} can={can} enrollmentId={active.enrollment_id} payMode={payMode} payRef={payRef} onPlans={(n,followed)=>{setPlanFollowed(n>0&&followed);if(n>0&&followed)setAdvOpen(true)}} onPaid={async(r)=>{setMsg(`Paiement selon le plan enregistré · reçu ${r.receipt_number} · ${r.allocations.map(x=>`${x.label} ${money(x.amount,r.currency)}`).join(' · ')}. L’impression reste un choix séparé.`);setLastPay({id:r.id,receipt:r.receipt_number});if(printCfg?.receipt_policy==='AUTO_PREVIEW'&&can('finance.receipts.print'))void showReceipt(r.id,r.receipt_number);setCharges((await checkoutBalance(token,active.enrollment_id)).items)}}/>}<AdvanceFundsPanel key={'f'+active.enrollment_id} token={token} can={can} enrollmentId={active.enrollment_id} options={payOptions} onChanged={async()=>setCharges((await checkoutBalance(token,active.enrollment_id)).items)}/></details>{msg&&<div key={msg} className="checkoutMessage" role="status" ref={revealOnMount}>{msg}{provisional&&can('finance.receipts.print')&&<>
       <button className="receiptBtn" onClick={()=>showProvisional(false)}>Ouvrir le reçu provisoire</button>
       <button className="receiptBtn strong" onClick={()=>showProvisional(true)}>Imprimer le reçu provisoire</button>
     </>}{lastPay&&can('finance.receipts.print')&&<><button className={printCfg?.receipt_policy==='PROPOSE'?'receiptBtn strong':'receiptBtn'} onClick={()=>void printReceiptNow(lastPay.id,lastPay.receipt)}><NavGlyph g="print" size={15}/>Imprimer le reçu</button><button className="receiptBtn" onClick={()=>void showReceipt(lastPay.id,lastPay.receipt)}>Ouvrir le reçu</button></>}{lastFund&&can('finance.advance_funds.receipt.print')&&<button className="receiptBtn" onClick={()=>void printFundNow(lastFund.id)}>Imprimer le reçu du fonds</button>}</div>}
 
    </aside>}
  </div>
  {/* Phone cash dock (owner, 2026-11-01: « l’encaissement se fait plusieurs fois par jour, l’utilisateur ne doit pas descendre ») —
      the POS pattern: the primary action stays in the thumb zone, always visible, and pays in ONE tap with the amount of the
      selection in cash. The sheet (Détails) is only for what changes the default: another amount, another mode, the basket. */}
  {active&&(()=>{
    const basketCur=Object.keys(basketTotals);const basketLabel=basketCur.length===1?money(Object.values(basketTotals)[0],basketCur[0]):basketCur.map(c=>money(basketTotals[c],c)).join(' + ');
    const needsSheet=payMode!=='CASH'&&!payRef.trim();
    const summary=selected.length?chosen.map(c=>c.period_label||c.label).join(' · '):basket.length?`${basket.length} enfant(s)`:basketDone?`${basketDone.lines.length} reçu(s)`:lastPay?`Reçu ${lastPay.receipt}`:msg?msg:'Touchez un frais à encaisser';
    const done=!selected.length&&!basket.length&&(!!basketDone||!!lastPay||!!provisional);
    let primary:React.ReactNode=null;
    if(selected.length&&familyMode){
      // Family: same rule as Entrée on a computer — each child goes to the basket, the next one opens by itself.
      primary=<button type="button" className="posDockPrimary" disabled={!valid||entered>total||!sameFamily} onClick={addAndNext}><NavGlyph g="cart" size={17}/>{currencies.length===1?`Au panier · ${money(entered,currencies[0])}`:'Séparez FC / USD'}</button>;
    }else if(selected.length){
      primary=<>{canBasket&&cart.length>0&&<button type="button" className="posDockSecondary" disabled={!valid||entered>total||!sameFamily} onClick={addAndNext} aria-label="Mettre au panier"><NavGlyph g="cart" size={18}/></button>}
        <button type="button" className="posDockPrimary" disabled={!valid||busy||!can('finance.checkout.collect')} onClick={requestPay}>{busy?'Validation…':currencies.length===1?`Encaisser ${money(entered,currencies[0])}`:'Séparez FC / USD'}</button></>;
    }else if(basket.length){
      primary=<button type="button" className="posDockPrimary" disabled={basketBusy} onClick={()=>{if(basketNeedsReview||basketMissing.length){setTransactionOpen(true);return}requestBasket()}}>{basketBusy?'Encaissement…':`Encaisser le panier · ${basketLabel}`}</button>;
    }else if(provisional&&can('finance.receipts.print')){
      primary=<button type="button" className="posDockPrimary print" onClick={()=>showProvisional(true)}><NavGlyph g="print" size={17}/>Imprimer</button>;
    }else if(basketDone&&can('documents.receipts.bundle.print')&&can('finance.receipts.print')){
      primary=<button type="button" className="posDockPrimary print" onClick={()=>void printBasketNow(basketDone)}><NavGlyph g="print" size={17}/>Imprimer les reçus</button>;
    }else if(lastPay&&can('finance.receipts.print')){
      primary=<><button type="button" className="posDockSecondary" aria-label={`Partager le reçu ${lastPay.receipt}`} onClick={()=>void shareReceipt(lastPay.id,lastPay.receipt)}><NavGlyph g="external" size={18}/></button><button type="button" className="posDockPrimary print" onClick={()=>void printReceiptNow(lastPay.id,lastPay.receipt)}><NavGlyph g="print" size={17}/>Imprimer</button></>;
    }
    return <div className={`posDock${done?' done':''}`} role="region" aria-label="Encaissement rapide">
      <button type="button" className="posDockInfo" onClick={()=>setTransactionOpen(true)}><small>{done?'✓ Enregistré':selected.length?`${selected.length} frais · ${PAY_MODE_LABEL[payMode]??payMode}`:basket.length?`Panier · ${PAY_MODE_LABEL[payMode]??payMode}`:'Transaction'}</small><span>{summary}</span><em>Détails</em></button>
      {primary}
    </div>;
  })()}
  {transactionOpen&&active&&<button type="button" className="posSheetBackdrop" aria-label="Fermer la transaction" onClick={()=>setTransactionOpen(false)}/>}
  {confirmReq&&active&&(()=>{const modes=payOptions?.accepted_modes?.length?payOptions.accepted_modes:['CASH'];
    const req=confirmReq==='single'
      ?{who:`${active.first_name} ${active.last_name}`.trim(),whoDetail:[active.class_label,active.matricule].filter(Boolean).join(' · '),currency:currencies[0]||schoolCurrency(),amount:entered,
        advance:excess,lines:[...chosen.map(c=>({label:c.period_label||c.label,detail:c.period_label&&c.label!==c.period_label?c.label:undefined,amount:Number(c.remaining)})),...(spread?.added??[]).map(a=>({label:a.label,detail:a.partial?`partiel · reste ${money(a.due-a.applied,currencies[0])}`:'payé avec le surplus',amount:a.applied})),...(planMode&&partHere?[{label:`Part du plan · ${partHere.target}`,detail:partHere.planName,amount:entered-total}]:[])],
        modes,mode:payMode,reference:payRef,busy}
      :{who:`Famille ${active.family_name||''}`.trim(),whoDetail:`${basket.length} enfant(s) · un reçu par élève`,currency:Object.keys(basketTotals)[0]||schoolCurrency(),amount:Number(Object.values(basketTotals)[0]||0),
        lines:basket.map(l=>({label:l.child,detail:l.labels.join(' · '),amount:Number(l.amount)})),modes,mode:payMode,reference:payRef,busy:basketBusy};
    if(confirmReq==='single'&&entered<total)req.lines=[...req.lines,{label:'Paiement partiel',detail:`reste ${money(total-entered,req.currency)} après ce paiement`,amount:-(total-entered)}];
    return <PaymentConfirmSheet req={req} onCancel={()=>setConfirmReq(null)} onConfirm={async(m,r)=>{setPayMode(m);setPayRef(r);
      if(confirmReq==='single')await pay({mode:m,ref:r});else await collectBasket({mode:m,ref:r});setConfirmReq(null)}}/>})()}
  {/* Owner, 2026-11-20: printing from the preview right after the payment marks the receipts « envoyés à l’imprimante »:
     the queue badge no longer grows at every payment and no manual confirmation is needed. */}
  {preview&&<ReceiptPreview url={preview.url} title={preview.title} onClose={()=>setPreview(null)} onPrinted={preview.ids?.length?()=>{void registerReceiptSubmission(token,preview.ids!,'')}:undefined}/>}
 </section>}

function PersonFinder({token,onChoose}:{token:string;onChoose:(p:CheckoutPerson)=>void}){const [q,setQ]=useState('');const [hits,setHits]=useState<CheckoutPerson[]>([]);useEffect(()=>{if(q.trim().length<2){setHits([]);return}const t=window.setTimeout(()=>checkoutSearch(token,q).then(x=>setHits(x.items)).catch(()=>setHits([])),180);return()=>window.clearTimeout(t)},[q,token]);return <div className="checkoutSearch"><label>Élève ou famille</label><div className="checkoutSearchBox"><span aria-hidden="true"><NavGlyph g="search" size={17}/></span><input value={q} onChange={e=>setQ(e.target.value)} aria-label="Rechercher un élève ou une famille" placeholder="Nom, matricule, famille ou téléphone…"/></div>{hits.length>0&&<div className="checkoutHits">{hits.map(p=><button key={p.student_id} onClick={()=>{onChoose(p);setQ('');setHits([])}}><b>{p.last_name} {p.middle_name} {p.first_name}</b><span>{p.matricule} · {p.class_label}</span><small>{(p as any).academic_year}{(p as any).has_old_debt?' · Dette antérieure':''}</small></button>)}</div>}</div>}
// Owner report 2026-11-08: a sale clicked several times was recorded several times (a new key per click), with no
// confirmation and the panel left in place. Now: one idempotency key per sale (same person, article and quantity),
// the button is locked while the sale is sent, a clear confirmation with the receipt, the panel is reset, and the
// payment zone stays pinned on screen.
function OtherCollections({token,can}:{token:string;can:(p:string)=>boolean}){const [person,setPerson]=useState<CheckoutPerson|null>(null);const [products,setProducts]=useState<SaleProduct[]>([]);const [product,setProduct]=useState<SaleProduct|null>(null);const [qty,setQty]=useState('1');const [msg,setMsg]=useState('');const [busy,setBusy]=useState(false);const [done,setDone]=useState<{payment_id?:string;receipt:string;label:string;amount:string;currency:string;qty:string;who:string;replayed?:boolean}|null>(null);
 const saleKey=useRef('');const newKey=()=>{saleKey.current=crypto.randomUUID()};useEffect(newKey,[person?.enrollment_id,product?.id,qty]);
 const [printCfg,setPrintCfg]=useState<PrintSettings|null>(null);useEffect(()=>{getPrintSettings(token).then(setPrintCfg).catch(()=>undefined)},[token]);
 useEffect(()=>{checkoutProducts(token).then(x=>setProducts(x.items)).catch(e=>setMsg(friendlyError(e)))},[token]);
 const total=product?Number(product.unit_price)*Number(qty||0):0;
 function choose(p:SaleProduct){setProduct(p);setDone(null);setMsg('');window.setTimeout(()=>document.querySelector('.saleFoot')?.scrollIntoView({behavior:'smooth',block:'nearest'}),60)}
 async function sell(){if(!product||!person||busy||!can('finance.products.sale'))return;setBusy(true);setMsg('');
  try{const r=await checkoutSellProduct(token,{student_id:person.student_id,enrollment_id:person.enrollment_id,product_id:product.id,quantity:qty},saleKey.current);
   const who=`${person.last_name} ${person.first_name}`;
   if((r as any).offline_queued){toast.success('Vente gardée sur cet appareil',{description:`${qty} × ${product.label} pour ${who} : envoyée automatiquement au retour de la connexion.`});setDone({receipt:'(hors connexion)',label:product.label,amount:String(total),currency:product.currency,qty,who})}
   else{setDone({payment_id:(r as any).payment_id,receipt:r.receipt_number,label:r.product_label,amount:r.amount,currency:r.currency,qty,who,replayed:(r as any).replayed});
    toast.success((r as any).replayed?'Cette vente était déjà enregistrée':'Vente encaissée',{description:`${qty} × ${r.product_label} · ${money(r.amount,r.currency)} · reçu ${r.receipt_number}`,duration:10000})}
   setProduct(null);setQty('1');newKey();setProducts((await checkoutProducts(token)).items)}
  catch(e){const m=friendlyError(e);setMsg(m);toast.error(m)}finally{setBusy(false)}}
 async function printDone(){
   const id=done?.payment_id;
   if(!id)return;
   try{
     const notice=await printReceiptOnWorkstation(format=>printReceipt(token,id,format??printCfg?.receipt_format),
       ()=>setMsg('Le dialogue d’impression ne s’est pas ouvert. Réessayez.'));
     if(notice)setMsg(await registerReceiptSubmission(token,[id],notice));
   }catch(e){setMsg(friendlyError(e))}
 }
 return <section className="checkoutWorkspace saleDesk"><div className="checkoutWelcome"><b>Vente d’articles</b><p>Choisissez l’élève, puis l’article. Le prix et le stock viennent du catalogue de l’école : aucune référence technique n’est à saisir au guichet.</p></div>
  <PersonFinder token={token} onChoose={p=>{setPerson(p);setDone(null)}}/>
  {person&&<div className="payerStrip"><div className="payerAvatar">{person.last_name[0]}{person.first_name[0]}</div><div><b>{person.last_name} {person.first_name}</b><span>{person.matricule} · {person.class_label}</span></div><button onClick={()=>{setPerson(null);setProduct(null);setDone(null)}}>Changer</button></div>}
  {done&&<div className="saleDone" role="status"><span className="saleDoneIcon" aria-hidden="true"><NavGlyph g="check" size={20}/></span><div><b>{done.replayed?'Vente déjà enregistrée (aucun double encaissement)':'Vente encaissée'}</b><span>{done.qty} × {done.label} · {money(done.amount,done.currency)} · {done.who}</span><small>Reçu {done.receipt}</small></div>
   {done.payment_id&&can('finance.receipts.print')&&<button type="button" className="receiptBtn strong" onClick={()=>void printDone()}><NavGlyph g="print" size={15}/>Imprimer le reçu</button>}</div>}
  <div className="chargeToolbar"><div><b>Choisir un article</b><span>{products.length} article(s) disponible(s) à la vente</span></div></div>
  <div className="chargeList">{[...products].sort((a,b)=>Number(!(a.stock_tracking&&Number(a.stock_quantity||0)<=0))<Number(!(b.stock_tracking&&Number(b.stock_quantity||0)<=0))?1:-1).map(p=><button key={p.id} className={`chargeRow ${product?.id===p.id?'selected':''}`} onClick={()=>choose(p)} disabled={busy||(p.stock_tracking&&Number(p.stock_quantity||0)<=0)}><span className="check">{product?.id===p.id?'✓':''}</span><span><b>{p.label}</b><small>{p.stock_tracking?(Number(p.stock_quantity||0)<=0?'Rupture de stock':`En stock : ${Number(p.stock_quantity||0).toLocaleString('fr-FR',{maximumFractionDigits:3})}`):'Stock non suivi'}</small></span><span><small>Prix unitaire</small><b>{money(p.unit_price,p.currency)}</b></span></button>)}</div>
  {product&&<div className="saleFoot" role="region" aria-label="Encaisser la vente"><div className="saleFootInfo"><b>{product.label}</b><span>{money(product.unit_price,product.currency)} l’unité{person?` · ${person.last_name} ${person.first_name}`:''}</span></div>
   <label className="saleQty"><span>Quantité</span><span className="saleStepper"><button type="button" aria-label="Diminuer" disabled={busy||Number(qty)<=1} onClick={()=>setQty(q=>String(Math.max(1,Number(q||1)-1)))}>−</button><input inputMode="numeric" aria-label="Quantité" value={qty} onChange={e=>setQty(e.target.value.replace(/[^\d]/g,''))}/><button type="button" aria-label="Augmenter" disabled={busy} onClick={()=>setQty(q=>String(Number(q||0)+1))}>+</button></span></label>
   <div className="saleTotal"><span>Total</span><b>{money(total,product.currency)}</b></div>
   <button className="collectBtn" disabled={busy||!person||Number(qty)<=0||!can('finance.products.sale')} onClick={()=>void sell()}>{busy?'Encaissement…':!person?'Choisissez d’abord l’élève':'Encaisser la vente'}</button></div>}
  {msg&&<div key={msg} className="checkoutMessage" role="alert" ref={revealOnMount}>{msg}</div>}</section>}
function DebtDesk({token,can}:{token:string;can:(p:string)=>boolean}){const [person,setPerson]=useState<CheckoutPerson|null>(null);const [debts,setDebts]=useState<OldDebt[]>([]);const [msg,setMsg]=useState('');async function choose(p:CheckoutPerson){setPerson(p);try{setDebts((await checkoutOldDebts(token,p.student_id)).items)}catch(e){setMsg(friendlyError(e))}}const grouped=debts.reduce((a,d)=>{(a[d.academic_year]??=[]).push(d);return a},{} as Record<string,OldDebt[]>);return <section className="checkoutWorkspace"><div className="checkoutWelcome"><b>Dettes antérieures</b><p>Consultez les soldes des années clôturées sans changer l’année scolaire active. Un paiement conserve toujours son année d’origine.</p></div><PersonFinder token={token} onChoose={p=>void choose(p)}/>{person&&<div className="payerStrip"><div className="payerAvatar">{person.last_name[0]}{person.first_name[0]}</div><div><b>{person.last_name} {person.first_name}</b><span>{person.matricule}</span></div></div>}{Object.entries(grouped).map(([year,items])=><div key={year} className="oldDebtYear"><div className="chargeToolbar"><div><b>{year}</b><span>Créances rattachées à cette année scolaire</span></div><b>{money(items.reduce((n,x)=>n+Number(x.remaining),0),items[0]?.currency||schoolCurrency())}</b></div><div className="chargeList">{items.map(d=><div key={d.charge_id} className="chargeRow"><span>↳</span><span><b>{d.label}</b><small>{d.class_label} · {d.period_label||'Dette scolaire'}</small></span><span><small>Reste dû</small><b>{money(d.remaining,d.currency)}</b></span><span><small>Action</small><b>Disponible depuis Encaissement rapide</b></span></div>)}</div></div>)}{person&&debts.length===0&&<div className="checkoutEmpty">Aucune dette antérieure ouverte pour cet élève.</div>}{msg&&<div key={msg} className="checkoutMessage" role="status" ref={revealOnMount}>{msg}</div>}</section>}

// Caisse industrialised 2026-10-25 → cash_desk.tsx (Desktop CashPage: state, balances, journal, past sessions, exports).
function CashDesk({token,can}:{token:string;can:(p:string)=>boolean}){return <CashDeskPro token={token} can={can}/>}
// Rapports 2026-10-25 → reports_hub.tsx: sections filtered by capability (the cashier opened a screen he may not use).
function ReportsHub({token,can}:{token:string;can:(p:string)=>boolean}){return <ReportsHubPro token={token} can={can} templates={<ReportsDesk token={token} can={can}/>}/>}
function ReportsDesk({token,can}:{token:string;can:(p:string)=>boolean}){const [templates,setTemplates]=useState<FinanceReportTemplate[]>([]);const [code,setCode]=useState('DAILY_CASH');const [period,setPeriod]=useState<'TODAY'|'WEEK'|'MONTH'|'CUSTOM'>('TODAY');const [currency,setCurrency]=useState<'CDF'|'USD'>(schoolCurrency);const [start,setStart]=useState('');const [end,setEnd]=useState('');const [report,setReport]=useState<any>(null);const [msg,setMsg]=useState('');useEffect(()=>{financeReportTemplates(token).then(x=>{setTemplates(x.items);if(x.items.length&&!x.items.some(t=>t.code===code))setCode(x.items[0].code)}).catch(e=>setMsg(friendlyError(e)))},[token]);async function run(){try{setReport(await financeReportPreview(token,code,period,currency,start||undefined,end||undefined))}catch(e){setMsg(friendlyError(e))}}return <section className="reportsDesk"><div className="reportControls"><label>Rapport<select value={code} onChange={e=>setCode(e.target.value)}>{templates.map(t=><option key={t.code} value={t.code}>{t.label}</option>)}</select></label><label>Période<select value={period} onChange={e=>setPeriod(e.target.value as any)}><option value="TODAY">Aujourd’hui</option><option value="WEEK">Cette semaine</option><option value="MONTH">Ce mois</option><option value="CUSTOM">Personnalisée</option></select></label>{period==='CUSTOM'&&<><label>Du<DateInput aria-label="Du" value={start} onChange={e=>setStart(e.target.value)}/></label><label>Au<DateInput aria-label="Au" value={end} onChange={e=>setEnd(e.target.value)}/></label></>}<label>Devise<select value={currency} onChange={e=>setCurrency(e.target.value as any)}><option value="CDF">FC</option><option>USD</option></select></label><button className="collectBtn" onClick={()=>void run()}>Afficher la synthèse</button></div>{report?<><div className="reportTitle"><div><span className="eyebrow">Rapport financier</span><h3>{report.template.label}</h3><small>{formatDate(report.period.start)} → {formatDate(report.period.end)} · {report.currency==='CDF'?'FC':report.currency}</small></div><b>{money(report.total,report.currency)}</b></div><div className="cashTableWrap"><table className="cashSummaryTable"><thead><tr><th>Rubrique</th><th>Opérations</th><th>Montant</th></tr></thead><tbody>{report.items.map((x:any,i:number)=><tr key={i}><td>{x.category}</td><td>{x.operations}</td><td><b>{money(x.amount,report.currency)}</b></td></tr>)}<tr><th>TOTAL</th><td></td><th>{money(report.total,report.currency)}</th></tr></tbody></table></div></>:<div className="checkoutEmpty">Choisissez la période et le modèle, puis générez le rapport.</div>}{msg&&<div key={msg} className="checkoutMessage" role="status" ref={revealOnMount}>{msg}</div>}</section>}

function FinanceControls({token,can}:{token:string;can:(p:string)=>boolean}){const initial=can('finance.decisions.read')?'student':can('finance.responsibility.read')?'responsibility':'credits';const [mode,setMode]=useState(initial);return <section className="financeControls"><div className="checkoutSubtabs">{can('finance.decisions.read')&&<button className={mode==='student'?'active':''} onClick={()=>setMode('student')}>Situation d’un élève</button>}{can('finance.decisions.read')&&<button className={mode==='decisions'?'active':''} onClick={()=>setMode('decisions')}>Décisions & exonérations</button>}{can('finance.decisions.read')&&<button className={mode==='rhythms'?'active':''} onClick={()=>setMode('rhythms')}>Plans détectés</button>}{can('finance.responsibility.read')&&<button className={mode==='responsibility'?'active':''} onClick={()=>setMode('responsibility')}>Prises en charge prévues</button>}{can('finance.credits.read')&&<button className={mode==='credits'?'active':''} onClick={()=>setMode('credits')}>Crédits & trop-perçus</button>}</div>{mode==='student'&&<StudentFinancePanel token={token} can={can}/>}{mode==='decisions'&&<DecisionRegister token={token} can={can}/>}{mode==='rhythms'&&<DetectedRhythms token={token} canCreate={can('finance.decisions.create')}/>} {mode==='responsibility'&&<ResponsibilityRegister token={token}/>} {mode==='credits'&&<CreditRegister token={token} can={can}/>}</section>}
function DecisionRegister({token,can}:{token:string;can:(p:string)=>boolean}){const [items,setItems]=useState<FinanceDecision[]>([]);const [status,setStatus]=useState('ACTIVE');const [msg,setMsg]=useState('');const load=()=>financeDecisions(token,status).then(x=>setItems(x.items)).catch(e=>setMsg(friendlyError(e)));useEffect(()=>{void load()},[token,status]);async function cancel(x:FinanceDecision){const reason=await promptText({title:'Annuler cette décision',label:'Motif d’annulation (obligatoire)',required:true,minLength:3,confirmLabel:'Annuler la décision'});if(!reason)return;try{await cancelDecision(token,x.id,reason);toast.success('Décision annulée ; montants recalculés');await load()}catch(e){setMsg(friendlyError(e))}}return <>{can('finance.decisions.create')&&<div className="reportControls dense"><GroupExemption token={token} onDone={load}/></div>}<div className="reportControls dense"><label>État<select value={status} onChange={e=>setStatus(e.target.value)}><option value="ACTIVE">Actives</option><option value="CANCELLED">Annulées</option><option value="ALL">Toutes</option></select></label><span className="controlHint">Le tarif officiel reste inchangé. Chaque exonération ou réduction est enregistrée séparément pour conserver son historique et son décideur.</span></div><div className="cashTableWrap decisionRegister"><table className="cashSummaryTable"><thead><tr><th>Date</th><th>Élève</th><th>Classe</th><th>Décision</th><th>Frais</th><th>Montant</th><th>Motif</th><th>État</th></tr></thead><tbody>{items.map(x=><tr key={x.id}><td>{frDate(x.effective_date)}</td><td><b>{x.student}</b></td><td>{x.class_label}</td><td>{KIND_LABEL[x.decision_type]??x.decision_type}</td><td>{x.fee_label||(x.scope_type==='ALL_FEES'||!x.scope_type?'Tous les frais':'—')}</td><td>{x.value_type==='PERCENT'?`${Number(x.amount).toLocaleString('fr-FR')} %`:money(x.amount,x.currency)}</td><td>{x.reason}</td><td>{x.status==='ACTIVE'?'Active':'Annulée'}{x.status==='ACTIVE'&&can('finance.decisions.cancel')&&<button className="ghost" onClick={()=>void cancel(x)}>Annuler</button>}</td></tr>)}{items.length===0&&<tr><td colSpan={8}>Aucune décision dans ce périmètre.</td></tr>}</tbody></table></div>{msg&&<div key={msg} className="checkoutMessage" role="status" ref={revealOnMount}>{msg}</div>}</>}
function ResponsibilityRegister({token}:{token:string}){const [items,setItems]=useState<FinanceResponsibility[]>([]);const [msg,setMsg]=useState('');useEffect(()=>{financeResponsibilities(token).then(x=>setItems(x.items)).catch(e=>setMsg(friendlyError(e)))},[token]);const label:any={FAMILY:'Famille',PAYROLL:'Retenue/paie',SCHOOL:'École',THIRD_PARTY:'Tiers'};return <><div className="reportControls dense"><span className="controlHint">Indique qui doit régler tout ou partie d’un frais : famille, retenue sur salaire, école ou tiers. Cette prévision ne déplace jamais un paiement déjà comptabilisé.</span></div><div className="cashTableWrap responsibilityRegister"><table className="cashSummaryTable"><thead><tr><th>Élève</th><th>Classe</th><th>Responsabilité</th><th>Responsable</th><th>Depuis</th><th>Jusqu’au</th><th>Note</th></tr></thead><tbody>{items.map(x=><tr key={x.id}><td><b>{x.student}</b></td><td>{x.class_label}</td><td>{label[x.responsibility_mode]}</td><td>{x.responsible_label||'—'}</td><td>{frDate(x.effective_from)}</td><td>{frDate(x.effective_until)}</td><td>{x.notes||'—'}</td></tr>)}{items.length===0&&<tr><td colSpan={7}>Aucune responsabilité particulière enregistrée.</td></tr>}</tbody></table></div>{msg&&<div key={msg} className="checkoutMessage" role="status" ref={revealOnMount}>{msg}</div>}</>}
function CreditRegister({token,can}:{token:string;can:(p:string)=>boolean}){const [items,setItems]=useState<FinanceCredit[]>([]);const [status,setStatus]=useState('OPEN');const [msg,setMsg]=useState('');const load=()=>financeCredits(token,status).then(x=>setItems(x.items)).catch(e=>setMsg(friendlyError(e)));useEffect(()=>{void load()},[token,status]);const [askClose,closeDialog]=useFundClosure(token,load);return <><div className="reportControls dense"><label>État<select value={status} onChange={e=>setStatus(e.target.value)}><option value="OPEN">Ouverts</option><option value="CONSUMED">Consommés</option><option value="REFUNDED">Remboursés</option><option value="CANCELLED">Annulés</option><option value="ALL">Tous</option></select></label><span className="controlHint">Registre de contrôle en lecture seule : aucun caissier ne crée ou n’efface manuellement un trop-perçu.</span></div><div className="cashTableWrap creditRegister"><table className="cashSummaryTable"><thead><tr><th>Date</th><th>Élève</th><th>Classe</th><th>Origine</th><th>Crédit initial</th><th>Utilisé</th><th>Disponible</th><th>État</th></tr></thead><tbody>{items.map(x=><tr key={x.id}><td>{new Date(x.created_at).toLocaleDateString('fr-FR')}</td><td><b>{x.student||'—'}</b></td><td>{x.class_label||'—'}</td><td>{FUND_ORIGIN[x.origin]??x.origin}</td><td>{money(x.original_amount,x.currency)}</td><td>{money(x.consumed_amount,x.currency)}</td><td><b>{money(x.remaining,x.currency)}</b></td><td>{FUND_STATUS[x.status]??x.status}{x.status==='ACTIF'&&Number(x.consumed_amount)===0&&can('finance.advance_funds.refund')&&<button className="ghost" onClick={()=>askClose(x.id,`${x.student||''} · ${money(x.original_amount,x.currency)}`)}>Rembourser / annuler</button>}</td></tr>)}{items.length===0&&<tr><td colSpan={8}>Aucun crédit ou trop-perçu dans ce périmètre.</td></tr>}</tbody></table></div>{closeDialog}{msg&&<div key={msg} className="checkoutMessage" role="status" ref={revealOnMount}>{msg}</div>}</>}

const FEE_PAGE=200
function FeeTracking({token}:{token:string}){
 const [currency,setCurrency]=useState<string>(schoolCurrency);const [classes,setClasses]=useState<SchoolClass[]>([]);const [section,setSection]=useState('');const [classId,setClassId]=useState('');
 const [tax,setTax]=useState<any[]>([]);const [overview,setOverview]=useState<any[]>([]);const [rows,setRows]=useState<FeeTrackingRow[]>([]);const [category,setCategory]=useState('');const [fee,setFee]=useState('');const [status,setStatus]=useState('');const [msg,setMsg]=useState('');
 const [total,setTotal]=useState(0);const [more,setMore]=useState(false);const [search,setSearch]=useState('');const [q,setQ]=useState('');const [sums,setSums]=useState<{net_expected:string;regularized:string;remaining:string}|null>(null);const [loading,setLoading]=useState(true);const gen=useRef(0);
 useEffect(()=>{listClassSelector(token,undefined,'finance.analysis.by_fee.read').then(setClasses).catch(e=>setMsg(friendlyError(e)))},[token]);
 const sections=useMemo(()=>Array.from(new Map(classes.map(c=>[c.section_id,c.section_label??'Section'])).entries()),[classes]);
 useEffect(()=>{setSection(v=>sections.some(([id])=>id===v)?v:sections.length===1?sections[0][0]:'');setClassId('')},[classes]);
 const classChoices=classes.filter(c=>!section||c.section_id===section);
 const scope={currency,classId:classId||undefined,sectionId:classId?undefined:section||undefined};
 useEffect(()=>{let alive=true;Promise.all([feeTrackingTaxonomy(token,scope),feeTrackingOverview(token,scope)]).then(([t,o])=>{if(!alive)return;setTax(t.items);setOverview(o.items);setCategory(v=>t.items.some((x:any)=>x.category_id===v)?v:'');setFee(v=>t.items.some((x:any)=>x.fee_type_id===v)?v:'')}).catch(e=>{if(!alive)return;setOverview([]);setMsg(friendlyError(e))});return()=>{alive=false}},[token,currency,section,classId]);
 useEffect(()=>{const t=window.setTimeout(()=>setQ(search.trim()),300);return()=>window.clearTimeout(t)},[search]);
 const filters={...scope,categoryId:category||undefined,feeTypeId:fee||undefined,status:status||undefined,q:q||undefined};
 useEffect(()=>{const my=++gen.current;setLoading(true);Promise.all([feeTrackingStudents(token,{...filters,limit:FEE_PAGE}),feeTrackingOverview(token,filters)]).then(([x,o])=>{if(my===gen.current){setRows(x.items);setTotal(x.total);setSums(x.totals||null);setOverview(o.items)}}).catch(e=>{if(my!==gen.current)return;setRows([]);setTotal(0);setSums(null);setOverview([]);setMsg(friendlyError(e))}).finally(()=>my===gen.current&&setLoading(false))},[token,currency,section,classId,category,fee,status,q]);
 async function loadMore(){const my=gen.current;setMore(true);try{const x=await feeTrackingStudents(token,{...filters,limit:FEE_PAGE,offset:rows.length});if(my!==gen.current)return;setRows(r=>[...r,...x.items]);setTotal(x.total);setSums(x.totals||null)}catch(e){if(my===gen.current)setMsg(friendlyError(e))}finally{setMore(false)}}
 const cats=Array.from(new Map(tax.map(x=>[x.category_id,x.category_label])).entries());const fees=tax.filter(x=>!category||x.category_id===category);
 const scopeLabel=classId?classChoices.find(c=>c.id===classId)?.label:section?sections.find(([id])=>id===section)?.[1]:'Toute l’école';
 return <section className="feeTracking">
  <div className="feeTrackHeading"><div><span className="eyebrow">Pilotage financier</span><h3>Suivi des frais</h3><p>Analyse des obligations réellement générées · {scopeLabel}</p></div></div>
  {/* One filter pattern for every list (owner, 2026-11-30): inline on a computer, bottom sheet + chips on a phone */}
  <MobileFilters title="Filtrer le suivi des frais" inlineClassName="feeTrackBar" onClearAll={()=>{if(sections.length>1)setSection('');setClassId('');setCategory('');setFee('');setStatus('');setCurrency(schoolCurrency())}}
   chips={[...(section&&sections.length>1?[{label:sections.find(([id])=>id===section)?.[1]??'Section',onClear:()=>{setSection('');setClassId('')}}]:[]),
    ...(classId?[{label:classChoices.find(c=>c.id===classId)?.label??'Classe',onClear:()=>setClassId('')}]:[]),
    ...(currency!==schoolCurrency()?[{label:currency,onClear:()=>setCurrency(schoolCurrency())}]:[]),
    ...(category?[{label:cats.find(([id])=>id===category)?.[1]??'Famille de frais',onClear:()=>{setCategory('');setFee('')}}]:[]),
    ...(fee?[{label:fees.find(x=>x.fee_type_id===fee)?.label??'Frais',onClear:()=>setFee('')}]:[]),
    ...(status?[{label:({IN_ORDER:'En ordre',PARTIAL:'Partiellement en ordre',NOT_IN_ORDER:'Non en ordre'} as Record<string,string>)[status]??status,onClear:()=>setStatus('')}]:[])]}>

   <label><span>Section</span><select aria-label="Section" value={section} onChange={e=>{setSection(e.target.value);setClassId('');setCategory('');setFee('')}}>{sections.length>1&&<option value="">Toutes les sections autorisées</option>}{sections.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
   <label><span>Classe</span><select aria-label="Classe" value={classId} onChange={e=>{setClassId(e.target.value);setCategory('');setFee('')}}><option value="">Toutes les classes</option>{classChoices.map(c=><option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
   <label><span>Devise</span><select aria-label="Devise" value={currency} onChange={e=>setCurrency(e.target.value)}><option value="CDF">FC</option><option>USD</option></select></label>
   <label><span>Famille de frais</span><select aria-label="Famille de frais" value={category} onChange={e=>{setCategory(e.target.value);setFee('')}}><option value="">Toutes les familles</option>{cats.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
   <label><span>Type de frais</span><select aria-label="Frais" value={fee} onChange={e=>setFee(e.target.value)}><option value="">Tous les frais applicables</option>{fees.map(x=><option key={x.fee_type_id} value={x.fee_type_id}>{x.label}</option>)}</select></label>
   <label><span>Situation</span><select aria-label="Situation" value={status} onChange={e=>setStatus(e.target.value)}><option value="">Toutes les situations</option><option value="IN_ORDER">En ordre</option><option value="PARTIAL">Partiellement en ordre</option><option value="NOT_IN_ORDER">Non en ordre</option></select></label>
  </MobileFilters>
  {!category&&!fee&&<div className="feeOverviewTable"><table><thead><tr><th>Famille de frais</th><th>Élèves concernés</th><th>Attendu</th><th>Régularisé</th><th>Reste à recouvrer</th><th>Taux</th></tr></thead><tbody>{overview.map((x:any)=><tr key={x.category_label}><th>{x.category_label}</th><td>{x.student_count}</td><td>{money(x.net_expected,currency)}</td><td>{money(x.regularized,currency)}</td><td>{money(x.remaining,currency)}</td><td>{x.rate}%</td></tr>)}</tbody></table></div>}
  <div className="feeStudentTable"><div className="chargeToolbar feeDetailToolbar"><div><b>Détail nominatif</b><span>{loading?'Chargement…':`${rows.length<total?`${rows.length} sur ${total}`:rows.length} obligation(s) · ${scopeLabel}`}</span></div><label className="feeSearch"><NavGlyph g="search" size={18}/><span>Rechercher</span><input aria-label="Rechercher un élève (nom ou matricule)" placeholder="Nom ou matricule…" value={search} onFocus={e=>revealOnMount(e.currentTarget)} onChange={e=>setSearch(e.target.value)}/></label></div>
   {sums&&total>0&&<div className="feeTotals" aria-label="Totaux de toutes les lignes filtrées"><span>Attendu <b>{money(sums.net_expected,currency)}</b></span><span>Régularisé <b>{money(sums.regularized,currency)}</b></span><span>Reste à recouvrer <b>{money(sums.remaining,currency)}</b></span><small>Totaux calculés sur les {total} obligation(s) filtrée(s), y compris les lignes non encore affichées.</small></div>}
   <table><thead><tr><th>Élève</th><th>Classe</th><th>Type de frais</th><th>Attendu</th><th>Régularisé</th><th>Reste</th><th>Situation</th></tr></thead><tbody>{rows.map((x,i)=>{const n=Number(x.net_expected),r=Number(x.regularized);const st=n<=r?'En ordre':r>0?'Partiel':'Non en ordre';return <tr key={`${x.student_id}-${x.fee_type_id}-${i}`}><th><b>{x.student_name}</b><small>{x.matricule}</small></th><td>{x.class_label}</td><td><b>{x.fee_label}</b><small>{x.category_label}</small></td><td>{money(x.net_expected,currency)}</td><td>{money(x.regularized,currency)}</td><td><b>{money(x.remaining,currency)}</b></td><td><em className={`feeState ${st==='En ordre'?'ok':st==='Partiel'?'partial':'due'}`}>{st}</em></td></tr>})}</tbody></table>
   {rows.length===0&&<div className="checkoutEmpty">Aucune obligation correspondant à cette classe et à ces critères.</div>}{rows.length<total&&<div className="feeMore"><button className="softBtn" disabled={more} onClick={()=>void loadMore()}>{more?'Chargement…':`Afficher ${Math.min(FEE_PAGE,total-rows.length)} ligne(s) de plus`}</button><span>{rows.length} affichée(s) sur {total}</span></div>}
  </div>{msg&&<div key={msg} className="checkoutMessage" role="status" ref={revealOnMount}>{msg}</div>}
 </section>
}

function FinanceHistoryImport({token,can}:{token:string;can:(p:string)=>boolean}){const [file,setFile]=useState<File|null>(null);const [a,setA]=useState<any>(null);const [busy,setBusy]=useState(false);const [msg,setMsg]=useState('');async function template(){try{const b=await financeHistoryImportTemplate(token);const u=URL.createObjectURL(b);const x=document.createElement('a');x.href=u;x.download='modele_reprise_historique_financiere_edusync.xlsx';x.click();URL.revokeObjectURL(u)}catch(e){setMsg(friendlyError(e))}}async function analyze(){if(!file)return;setBusy(true);setMsg('');try{setA(await analyzeFinanceHistoryImport(token,file))}catch(e){setMsg(friendlyError(e))}finally{setBusy(false)}}async function execute(){if(!a)return;setBusy(true);setMsg('');try{const r=await executeFinanceHistoryImport(token,a.batch_id,a.warning_rows>0);setA({...a,executed:true});setMsg(`${r.imported} ligne(s) reprises. Aucun encaissement de caisse ni reçu EduSync créé.`)}catch(e){setMsg(friendlyError(e))}finally{setBusy(false)}}return <section className="checkoutWorkspace importWorkspace"><div className="cardHeading"><div><span className="eyebrow">Migration contrôlée</span><h3>Reprise historique financière</h3><p>Anciennes preuves de paiement → contrôle → régularisation hors caisse. Jamais transformées en nouveaux encaissements.</p></div><button className="softBtn excel" onClick={template}>Télécharger le modèle</button></div><div className="oldDebtNotice"><b>Doctrine de sécurité financière</b><span>Cette opération modifie le reste dû historique, mais ne crédite aucune caisse, ne crée aucun reçu EduSync et ne modifie pas la date d’un encaissement courant.</span></div><div className="importDrop"><input type="file" aria-label="Fichier Excel à importer" accept=".xlsx" onChange={e=>{setFile(e.target.files?.[0]??null);setA(null)}}/><button className="collectBtn" disabled={!file||busy} onClick={()=>void analyze()}>{busy?'Analyse…':'Analyser le fichier'}</button></div>{a&&<><div className="importStats"><span><b>{a.total_rows}</b>Total</span><span className="ok"><b>{a.valid_rows}</b>Valides</span><span className="warn"><b>{a.warning_rows}</b>Avertissements</span><span className="bad"><b>{a.error_rows}</b>Erreurs</span></div><div className="mobileTableScroll"><table className="importPreview"><thead><tr><th>Ligne</th><th>Matricule</th><th>Année</th><th>Frais / période</th><th>Montant</th><th>Date historique</th><th>Contrôle</th></tr></thead><tbody>{a.preview.map((r:any)=><tr key={r.row_number}><td>{r.row_number}</td><td><b>{r.data.matricule}</b></td><td>{r.data.year}</td><td>{r.data.fee}{r.data.period?` · ${r.data.period}`:''}</td><td><b>{r.data.amount} {r.data.currency}</b></td><td>{r.data.paid_on??'—'}</td><td>{r.issues.length?r.issues.map((x:any)=><small key={`${x.code}-${x.field}`}>{x.message}<br/></small>):<small>Prêt</small>}</td></tr>)}</tbody></table></div><div className="importCommit"><p><b>Exécution atomique et auditée.</b><br/>Une erreur bloque le lot entier. Une ligne sans référence historique exige une confirmation.</p>{can('migration.finance_history.execute')&&<button className="collectBtn" disabled={!a.can_execute||a.executed||busy} onClick={()=>void execute()}>{a.executed?'Reprise terminée':'Reprendre définitivement'}</button>}</div></>}{msg&&<div key={msg} className="checkoutMessage" role="status" ref={revealOnMount}>{msg}</div>}<ImportHistory token={token} kind="finance-history"/></section>}
const MONTH_LABEL:Record<string,string>={'01':'Janvier','02':'Février','03':'Mars','04':'Avril','05':'Mai','06':'Juin','07':'Juillet','08':'Août','09':'Septembre','10':'Octobre','11':'Novembre','12':'Décembre'};
const MEMBERSHIP_LABEL:Record<string,string>={ENROLLED:'Adhésion enregistrée',DECLINED:'Participation refusée',PAUSED:'Participation suspendue',COMPLETED:'Plan soldé'};
type PlanPaid={id:string;receipt_number:string;amount:string;currency:string;allocations:{label:string;month:string;amount:string;target:boolean}[]};
/* Desktop parity lot L6 (app/db/anticipation.py): a payment plan pays the current month first, then only the plan's target
   months. It never keeps a surplus aside (Plan anticipé ≠ Fonds anticipé). Optional plan: the parent joins or declines;
   mandatory plan: membership is recorded at the first payment made with the plan. */
type SchoolPart={planId:string;planName:string;month:string;currency:string;currentDue:number;part:number;target:string};
function PlanPayment({token,can,enrollmentId,payMode,payRef,onPaid,onPlans,onPreview}:{token:string;can:(p:string)=>boolean;enrollmentId:string;payMode:string;payRef:string;onPaid:(r:PlanPaid)=>Promise<void>;onPlans?:(n:number,followed:boolean)=>void;onPreview?:(p:SchoolPart|null)=>void}){const planAttempt=useRef<{sig:string;key:string}|null>(null);
 const [plans,setPlans]=useState<ApplicablePlan[]>([]);const [planId,setPlanId]=useState('');const [month,setMonth]=useState('');const [pv,setPv]=useState<PlanPreview|null>(null);const [amount,setAmount]=useState('');const [busy,setBusy]=useState(false);const [err,setErr]=useState('');const [confirm,setConfirm]=useState(false);
 async function load(){try{const x=(await checkoutPlans(token,enrollmentId)).items;setPlans(x);/* 07/12/2026: a plan whose months this pupil does not owe (another fee, already paid) does not call the cashier */const useful=x.filter(p=>Number(p.remaining_target)>0||p.membership?.status==='ENROLLED');onPlans?.(x.length,useful.some(p=>p.membership?.status==='ENROLLED'||p.participation_mode==='MANDATORY'));setPlanId(id=>x.some(p=>p.id===id)?id:((useful[0]??x[0])?.id??''))}catch(e){setErr(friendlyError(e))}}
 useEffect(()=>{void load()},[token,enrollmentId]);
 const plan=plans.find(p=>p.id===planId);const status=plan?.membership?.status;const optional=plan?.participation_mode==='OPTIONAL';
 useEffect(()=>{if(!plan){setMonth('');return}const now=String(new Date().getMonth()+1).padStart(2,'0');setMonth(m=>plan.contribution_months.includes(m)?m:plan.contribution_months.includes(now)?now:plan.contribution_months[0])},[planId,plans.length]);
 useEffect(()=>{setPv(null);onPreview?.(null);if(!plan||!month)return;checkoutPlanPreview(token,plan.id,enrollmentId,month).then(x=>{setPv(x);const extra=x.membership?.status==='ENROLLED'?x.suggested_extra:!x.membership&&x.participation_required?x.suggested_extra_if_joined:'0';if(x.contribution_month_allowed)onPreview?.({planId:plan.id,planName:plan.name,month,currency:x.currency,currentDue:Number(x.current_due),part:Number(extra)||0,target:plan.target_months.map(m=>MONTH_LABEL[m]).join(', ')});setAmount(String(Number(x.current_due)+Number(extra)||''))}).catch(e=>setErr(friendlyError(e)))},[planId,month,status,plan?.remaining_target]);
 if(!plans.length)return null;
 const payable=status==='ENROLLED'||(!plan?.membership&&!optional);
 const canPay=!!pv&&pv.contribution_month_allowed&&payable&&can('finance.anticipation.collect');
 const entered=Number(String(amount).replace(',','.'));const max=pv?Number(pv.current_due)+Number(pv.remaining_target):0;
 const cur=pv?.currency??'';const toCurrent=Math.min(entered||0,Number(pv?.current_due??0));
 async function decide(next:'ENROLLED'|'DECLINED'){if(!plan)return;setBusy(true);setErr('');try{await checkoutPlanMembership(token,plan.id,{enrollment_id:enrollmentId,status:next});toast.success(next==='ENROLLED'?'Adhésion au plan enregistrée':'Refus du plan enregistré');await load()}catch(e){setErr(friendlyError(e))}finally{setBusy(false)}}
 async function pay(){if(!plan||!pv||!canPay)return;setErr('');
  if(!(entered>0)||!/^\d+([.,]\d{1,2})?$/.test(String(amount).trim())){setErr('Montant en chiffres, deux décimales au plus.');return}
  if(entered>max){setErr('Le montant dépasse le mois courant et les mois cibles du plan : aucun autre mois ne peut être alimenté.');return}
  if(!confirm){setConfirm(true);return}setConfirm(false);setBusy(true);
  try{const pb={enrollment_id:enrollmentId,plan_id:plan.id,contribution_month:month,amount:String(amount).replace(',','.'),currency:pv.currency,mode:payMode,reference:payMode==='CASH'?null:payRef.trim()||null};const sig=JSON.stringify(pb);if(planAttempt.current?.sig!==sig)planAttempt.current={sig,key:crypto.randomUUID()};const r=await checkoutCollectPlan(token,pb,planAttempt.current.key);planAttempt.current=null;await onPaid(r);await load()}catch(e){setErr(friendlyError(e))}finally{setBusy(false)}}
 return <div className="planPanel" aria-label="Paiement selon un plan anticipé"><div className="chargeToolbar"><div><b>Paiement selon un plan anticipé</b><span>Mois courant d’abord, puis uniquement les mois cibles du plan</span></div></div>
  {plans.length>1&&<label className="planField">Plan<select value={planId} onChange={e=>setPlanId(e.target.value)}>{plans.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}
  {plan&&<div className="planSummary"><b>{plan.name}</b><small>{plan.fee_label} · {optional?'facultatif':'obligatoire'} · mois cibles : {plan.target_months.map(m=>MONTH_LABEL[m]).join(', ')}</small><small>{status?MEMBERSHIP_LABEL[status]:optional?'Le parent n’a pas encore choisi':'Adhésion automatique au premier paiement selon le plan'} · reste sur les mois cibles : {money(plan.remaining_target,plan.membership?.currency??plan.target_rows[0]?.currency??'')}</small>
   {plan.installments.length>0&&<small>Échéancier : {plan.installments.map(i=>`${MONTH_LABEL[i.contribution_month]} ${money(i.planned_amount,plan.membership?.currency??'')}`).join(' · ')}</small>}</div>}
  {plan&&optional&&status!=='COMPLETED'&&can('finance.anticipation_membership.set')&&<div className="paymentChoice"><button type="button" className={status==='ENROLLED'?'active':''} disabled={busy||status==='ENROLLED'} onClick={()=>void decide('ENROLLED')}><b>Adhérer au plan</b><small>Le reste des mois cibles est figé et réparti sur les mois de contribution</small></button><button type="button" className={status==='DECLINED'?'active':''} disabled={busy||status==='DECLINED'} onClick={()=>void decide('DECLINED')}><b>Refuser</b><small>La caisse encaisse normalement</small></button></div>}
  {plan&&payable&&<label className="planField">Mois de contribution<select value={month} onChange={e=>setMonth(e.target.value)}>{plan.contribution_months.map(m=><option key={m} value={m}>{MONTH_LABEL[m]}</option>)}</select></label>}
  {pv&&payable&&<div className="advancePanel"><div className="allocationPreview"><span>Mois courant ({MONTH_LABEL[pv.current_month]}) <b>{money(pv.current_due,cur)}</b></span><span>Part du plan suggérée <b>{money(status==='ENROLLED'?pv.suggested_extra:pv.suggested_extra_if_joined,cur)}</b></span><span>Plafond (mois courant + mois cibles) <b>{money(max,cur)}</b></span></div>
   <label htmlFor="planAmount">Montant remis selon le plan</label><div className="amountEntry"><input id="planAmount" inputMode="decimal" value={amount} onChange={e=>setAmount(e.target.value)}/><b>{cur}</b></div>
   <div className="checkoutFooter"><div><span>Répartition</span><b>{money(toCurrent,cur)} mois courant · {money(Math.max(0,(entered||0)-toCurrent),cur)} mois cibles</b><small>Aucune conversion FC / USD · aucun montant mis en réserve</small></div><button className="collectBtn" disabled={busy||!canPay} onClick={()=>void pay()}>{busy?'Validation…':'Encaisser selon le plan'}</button></div></div>}
  {err&&<div className="error" role="alert">{err}</div>}
  {confirm&&pv&&<div className="checkoutModalBackdrop"><div className="checkoutModal" role="dialog" aria-modal="true" aria-label="Confirmer le paiement selon le plan"><span className="modalIcon">✓</span><h3>Confirmer le paiement selon le plan ?</h3><p>{!plan?.membership&&!optional?<>Ce plan est obligatoire : l’adhésion de l’élève sera enregistrée avec ce paiement.</>:<>Le paiement suit le plan <b>{plan?.name}</b>.</>}</p><div className="allocationPreview"><span>Mois courant <b>{money(toCurrent,cur)}</b></span><span>Mois cibles du plan <b>{money(Math.max(0,entered-toCurrent),cur)}</b></span><span>Total reçu <b>{money(entered,cur)}</b></span></div><div className="modalActions"><button onClick={()=>setConfirm(false)}>Retour</button><button className="confirm" onClick={()=>void pay()}>Confirmer et encaisser</button></div></div></div>}
 </div>}
