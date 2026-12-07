// Owner, 2026-12-07 (Riziki: a parent on a 69 000 plan, the month shows 27 000): the cashier types what the parent gives and
// EduSync fills the next obligations of the SAME sequence in order (November, then December…), like international school
// billing (an amount above the instalment pays the next ones). The last month filled may stay partly paid. Fees of another
// kind (uniform, transport…) are never touched: only charges unlocked by the selection (their `requires`) are candidates.
import type {CheckoutCharge} from './api';

export type SpreadLine={id:string;ids:string[];label:string;applied:number;due:number;partial:boolean};
export type Spread={ids:string[];added:SpreadLine[];excess:number};

const cents=(n:number)=>Math.round(n*100)/100;

/** The next obligation of the same sequence, unlocked by what is already selected (its predecessors all chosen). */
export function nextUnlocked(charges:CheckoutCharge[],selected:string[]):CheckoutCharge|undefined{
  const cur=charges.find(c=>selected.includes(c.id))?.currency;
  return charges.find(c=>!selected.includes(c.id)&&Number(c.remaining)>0&&(!cur||c.currency===cur)
    &&(c.requires?.length??0)>0&&(c.requires??[]).every(r=>selected.includes(r)));
}

/** Money beyond the selected obligations fills the next ones; `excess` is what is left once nothing more can be filled. */
export function spreadAmount(charges:CheckoutCharge[],selected:string[],amount:number):Spread{
  const ids=[...selected];const added:SpreadLine[]=[];
  let left=cents(amount-charges.filter(c=>ids.includes(c.id)).reduce((a,c)=>a+Number(c.remaining),0));
  while(left>0){
    const next=nextUnlocked(charges,ids);
    if(!next)break;
    const month=[next,...charges.filter(o=>(next.together??[]).includes(o.id)&&!ids.includes(o.id)&&Number(o.remaining)>0)];
    const due=cents(month.reduce((a,c)=>a+Number(c.remaining),0));
    const applied=Math.min(left,due);
    ids.push(...month.map(c=>c.id));
    added.push({id:next.id,ids:month.map(c=>c.id),label:next.period_label||next.label,applied,due,partial:applied<due});
    left=cents(left-applied);
  }
  return {ids,added,excess:Math.max(0,left)};
}

export type Rhythm={amount:string;currency:string;until_month:string|null};
export type RhythmPlan={amount:number;reachable:number;last:boolean};

/** Owner, 2026-12-07: a family plan (« 69 000 FC à chaque passage, tout soldé en avril »). The cash desk proposes the plan
 *  amount, never more than what the sequence still owes; from the end month on, it proposes everything left (the last
 *  payment completes). Null when there is no plan or the selection is in another currency. */
export function rhythmAmount(charges:CheckoutCharge[],selected:string[],rhythm:Rhythm|null|undefined,today=new Date()):RhythmPlan|null{
  if(!rhythm||!selected.length)return null;
  const cur=charges.find(c=>selected.includes(c.id))?.currency;
  if(cur!==rhythm.currency)return null;
  const chosen=charges.filter(c=>selected.includes(c.id)).reduce((a,c)=>a+Number(c.remaining),0);
  const reachable=cents(chosen+spreadAmount(charges,selected,Number.MAX_SAFE_INTEGER/100).added.reduce((a,l)=>a+l.due,0));
  const ym=`${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}`;
  const last=!!rhythm.until_month&&ym>=rhythm.until_month;
  return {amount:last?reachable:Math.min(Number(rhythm.amount),reachable),reachable,last:last||Number(rhythm.amount)>=reachable};
}
