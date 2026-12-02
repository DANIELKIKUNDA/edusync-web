import type {FollowupResponse, FollowupRow} from '../api';

type Period = FollowupResponse['fees'][number]['periods'][number];
type Student = Pick<FollowupRow, 'student_id'|'matricule'|'student_name'|'terminal'> & {
  cells: Record<string,[number,number]>;
};
export type ClassFinancePack = Pick<FollowupResponse,'academic_year'|'currency'|'fees'|'class_label'> & {
  default_column: string|null;
  students: Student[];
};

// Amounts in the pack are integer hundredths, calculated by the server from the register.
export function readClassFollowup(pack:ClassFinancePack, column:string|null, cumulative:boolean):FollowupResponse|null {
  const {academic_year, currency, fees, class_label} = pack;
  const base = {academic_year, currency, fees, class_label};
  const key = column || pack.default_column;
  if (!key) return {...base, data:null};
  const fee = fees.find(group => group.periods.some(p => p.key === key));
  const target = fee?.periods.find(p => p.key === key);
  if (!fee || !target) return null;
  const periods:Period[] = cumulative ? fee.periods.filter(p => p.order <= target.order) : [target];
  const money = (cents:number) => (cents / 100).toFixed(2);
  let expected = 0, outstanding = 0;
  const counts = {students:0,in_order:0,not_in_order:0,partial:0};
  const rows = pack.students.map(({cells,...student}):FollowupRow => {
    let due = 0, settled = 0;
    const missing:string[] = [];
    for (const period of periods) {
      const cell = cells[period.key];
      if (!cell) continue;
      due += cell[0];
      settled += cell[1];
      if (cell[0] > cell[1]) missing.push(period.label + (cell[1] ? ' (partiel)' : ''));
    }
    const remainder = Math.max(0,due-settled);
    const status = due <= 0 ? 'NA' : !remainder ? 'OK' : settled > 0 ? 'PARTIAL' : 'NONE';
    if (status !== 'NA') {
      expected += due;
      outstanding += remainder;
      counts.students++;
      if (status === 'OK') counts.in_order++;
      else counts.not_in_order++;
      if (status === 'PARTIAL') counts.partial++;
    }
    return {...student, due:money(due),settled:money(settled),remaining:money(remainder),missing,status,
      status_label:{OK:'En ordre',PARTIAL:'Partiel',NONE:'Non payé',NA:'Non concerné'}[status]};
  });
  const rank = {PARTIAL:0,NONE:0,NA:1,OK:2};
  rows.sort((a,b)=>rank[a.status]-rank[b.status] || a.student_name.localeCompare(b.student_name,'fr'));
  return {...base,data:{class_label,currency,column:key,cumulative,fee_label:fee.label,period_label:target.label,
    periods:periods.map(p=>p.label), title:fee.label+' — '+(cumulative && periods.length>1?'jusqu’à ':'')+target.label,
    counts,rows,expected:money(expected),remaining:money(outstanding),rate:expected?Math.round((expected-outstanding)*1000/expected)/10:0}};
}
