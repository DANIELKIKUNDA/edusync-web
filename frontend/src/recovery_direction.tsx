// Rapport de recouvrement de direction (owner, 2026-11-14): the report given to the school's hierarchy, by fee and period.
// The screen shows the key figures; the full report (classes, analysis, pupils to follow up, pupils not concerned) is the PDF.
import React,{useEffect,useState,useMemo} from 'react';
import {recoveryDigestPdf,recoveryDirectionReport,recoveryDirectionReportPdf,recoveryFees} from './api';
import {previewPdf} from './document_io';
import {openPrintableDocument} from './platform/printable_document';
import {NavGlyph} from './platform/nav_icons';
import {relanceLinks,shareOrPreviewPdf,sortPupils,type PupilSort} from './unpaid_actions';
import {friendlyError} from './platform/errors';
import './recovery_direction.css';

const today=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`};
const money=(v:any,c:string)=>`${Number(v||0).toLocaleString('fr-FR')} ${c==='CDF'?'FC':c}`;
const pct=(v:any)=>`${Number(v||0).toLocaleString('fr-FR',{minimumFractionDigits:1,maximumFractionDigits:1})} %`;
const revealMobileField=(el:HTMLElement)=>{if(!window.matchMedia?.('(max-width: 800px)').matches)return;window.setTimeout(()=>el.scrollIntoView({block:'center',behavior:'smooth'}),180)};

export default function RecoveryDirection({token,can,yearId,currency,live,initialPeriodOrder=null,schoolName}:{token:string;can:(p:string)=>boolean;yearId:string;currency:string;live:number;initialPeriodOrder?:number|null;schoolName?:string}){
  const [fees,setFees]=useState<any[]>([]),[feeTypeId,setFeeTypeId]=useState(''),[periodOrder,setPeriodOrder]=useState(initialPeriodOrder?String(initialPeriodOrder):''),[asOf,setAsOf]=useState(today());
  const [report,setReport]=useState<any>(null),[loading,setLoading]=useState(false),[msg,setMsg]=useState(''),[busy,setBusy]=useState(false);
  const [search,setSearch]=useState(''),[section,setSection]=useState(''),[classFilter,setClassFilter]=useState(''),[page,setPage]=useState(0);
  // Phone (owner, 2026-11-30 « des filtres très professionnels sur mobile »): filters in a bottom sheet, the active ones as
  // removable chips, the count and the total always shown, the list sorted by what is owed first.
  const [sheet,setSheet]=useState(false),[sort,setSort]=useState<PupilSort>('due');
  const [draft, setDraft] = useState({fee: '', period: '', section: '', classroom: '', date: today(), sort: 'due' as PupilSort});
  const openFilters = () => {
    setDraft({fee: feeTypeId, period: periodOrder, section, classroom: classFilter, date: asOf, sort});
    setSheet(true);
  };
  const applyFilters = () => {
    setFeeTypeId(draft.fee); setPeriodOrder(draft.period);
    setSection(draft.section); setClassFilter(draft.classroom);
    setAsOf(draft.date); setSort(draft.sort); setSheet(false);
  };
  // without a fee chosen: the months of every fee (« Septembre » = minerval + frais de pratique + frais connexes)
  const allPeriods=Array.from(new Map(fees.flatMap((f:any)=>f.periods??[]).map((p:any)=>[p.order,p])).values()).sort((a:any,b:any)=>a.order-b.order);
  const periods=feeTypeId?(fees.find(f=>f.id===feeTypeId)?.periods??[]):allPeriods;
  const draftPeriods = draft.fee ? (fees.find(f => f.id === draft.fee)?.periods ?? []) : allPeriods;
  const params={yearId:yearId||undefined,currency,feeTypeId:feeTypeId||undefined,periodOrder:periodOrder?Number(periodOrder):undefined,asOf:asOf||undefined};

  useEffect(()=>{if(!yearId)return;recoveryFees(token,yearId).then(x=>{setFees(x.items);setFeeTypeId(v=>x.items.some((f:any)=>f.id===v)?v:'')}).catch(e=>setMsg(friendlyError(e)))},[token,yearId]);
  useEffect(()=>{if(!yearId)return;let active=true;setReport(null);setLoading(true);setMsg('');
    recoveryDirectionReport(token,params).then(x=>{if(active)setReport(x)}).catch(e=>{if(active){setReport(null);setMsg(friendlyError(e))}}).finally(()=>{if(active)setLoading(false)});
    return()=>{active=false}},[token,yearId,currency,feeTypeId,periodOrder,asOf,live]);

  async function pdf(){setBusy(true);setMsg('');try{previewPdf(await recoveryDirectionReportPdf(token,params),'Rapport de recouvrement')}catch(e){setMsg(friendlyError(e))}finally{setBusy(false)}}
  const t=report?.total;
  const unpaid:any[]=report?.unpaid??[];
  const sections=Array.from(new Set(unpaid.map(s=>s.section_label))).sort();
  const classes=Array.from(new Set(unpaid.filter(s=>!section||s.section_label===section).map(s=>s.class_label))).sort((a,b)=>a.localeCompare(b,'fr',{numeric:true}));
  const draftClasses = Array.from(new Set(unpaid.filter(s => !draft.section || s.section_label === draft.section).map(s => s.class_label))).sort((a,b) => a.localeCompare(b,'fr',{numeric:true}));
  const normalize=(v:string)=>v.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('fr');
  const filtered=useMemo(()=>sortPupils(unpaid.filter(s=>(!section||s.section_label===section)&&(!classFilter||s.class_label===classFilter)&&normalize([s.student_name,s.matricule,s.contact_name,s.contact_phone].join(' ')).includes(normalize(search.trim()))),sort),[report,search,section,classFilter,sort]);
  const feeLabel=fees.find((f:any)=>f.id===feeTypeId)?.label,periodLabel=periods.find((x:any)=>String(x.order)===periodOrder)?.label;
  type Chip=[string,()=>void];
  const chips:Chip[]=[...(feeTypeId?[[feeLabel??'Frais',()=>{setFeeTypeId('');setPeriodOrder('')}] as Chip]:[]),...(periodOrder?[[periodLabel??'Période',()=>setPeriodOrder('')] as Chip]:[]),
    ...(section?[[section,()=>{setSection('');setClassFilter('')}] as Chip]:[]),...(classFilter?[[classFilter,()=>setClassFilter('')] as Chip]:[]),
    ...(asOf!==today()?[[`Au ${asOf.split('-').reverse().join('/')}`,()=>setAsOf(today())] as Chip]:[])];
  const clearAll=()=>{setFeeTypeId('');setPeriodOrder('');setSection('');setClassFilter('');setAsOf(today());setSearch('')};
  async function share(){setBusy(true);try{await shareOrPreviewPdf(await recoveryDirectionReportPdf(token,params),`eleves_a_relancer_${asOf}.pdf`,report?.title?`Élèves à relancer — ${report.title}`:'Élèves à relancer')}catch(e){setMsg(friendlyError(e))}finally{setBusy(false)}}
  function printUnpaid() {
    const opened = openPrintableDocument('Élèves à relancer', add => {
      add('h1', 'Élèves à relancer');
      if (schoolName) add('p', schoolName);
      add('p', `${report.title} · situation au ${report.as_of_label}`);
      const table = add('table', '');
      const header = add('tr', '', add('thead', '', table));
      for (const heading of ['Élève', 'Classe', 'Parent ou tuteur', 'Non réglé', 'Reste dû']) add('th', heading, header);
      const body = add('tbody', '', table);
      for (const pupil of filtered) {
        const row = add('tr', '', body);
        for (const value of [pupil.student_name, pupil.class_label, pupil.contact_name ?? 'Non renseigné', pupil.missing.join(', '), money(pupil.remaining, currency)])
          add('td', value, row);
      }
    }, true);
    if (!opened) setMsg('Autorisez l’ouverture de la fenêtre pour imprimer la liste.');
  }
  useEffect(()=>{setPage(0)},[report,search,section,classFilter]);
  useEffect(()=>{setSection('');setClassFilter('')},[token,yearId]);
  const pageSize=50,maxPage=Math.max(0,Math.ceil(filtered.length/pageSize)-1),currentPage=Math.min(page,maxPage);


  // Owner, 2026-11-19: the weekly / monthly letter, in the reader's scope (whole school, or his section).
  async function digest(kind:'WEEK'|'MONTH'){setBusy(true);setMsg('');try{previewPdf(await recoveryDigestPdf(token,kind,currency),kind==='WEEK'?'Rapport de la semaine':'Rapport du mois')}catch(e){setMsg(friendlyError(e))}finally{setBusy(false)}}
  return <>
    {/* Owner, 2026-11-22: « cette page tu l'as trop salie avec beaucoup de textes ». One bar of settings + the PDF; the
        weekly / monthly letters on one discreet line. No sentence that repeats what a button already says. */}
    <div className="dirBar">
      <label><span>Type de frais</span><select aria-label="Type de frais du rapport" value={feeTypeId} onChange={e=>{setFeeTypeId(e.target.value);setPeriodOrder('')}}>
        <option value="">Tous les frais échus</option>{fees.map(f=><option key={f.id} value={f.id}>{f.label}</option>)}</select></label>
      <label><span>Période</span><select aria-label="Période du rapport" value={periodOrder} onChange={e=>setPeriodOrder(e.target.value)} disabled={periods.length===0}>
        <option value="">Toutes les périodes échues</option>{periods.map((p:any)=><option key={p.order} value={p.order}>{p.label}</option>)}</select></label>
      <label><span>Situation au</span><input type="date" aria-label="Date de situation" value={asOf} max={today()} onChange={e=>setAsOf(e.target.value||today())}/></label>
      {can('finance.views.vf01.export')&&<button type="button" className="dirPdf" onClick={()=>void pdf()} disabled={busy||!t?.concerned}>{busy?'Préparation…':'Rapport PDF'}</button>}
    </div>
    {can('finance.views.vf01.export')&&<div className="dirLetters">
      <span>Lettre à la direction :</span>
      <button type="button" disabled={busy} onClick={()=>void digest('WEEK')}>Semaine</button>
      <button type="button" disabled={busy} onClick={()=>void digest('MONTH')}>Mois</button>
    </div>}
    {msg&&<div className="error" role="alert">{msg}</div>}
    {loading&&<div className="recoveryLoading" role="status">Calcul du rapport…</div>}
    {report&&<div className="directionReport" aria-busy={loading}>
      <p className="directionScope">{report.title} · situation au {report.as_of_label}</p>
      {!t.concerned?<p className="empty">Aucun élève n’est concerné à cette date.</p>:<>
        <div className="kpis">
          <article><span>%</span><b>{pct(t.rate)}</b><small>Taux de recouvrement</small></article>
          <article><span>✓</span><b>{money(t.collected,currency)}</b><small>Encaissé sur {money(t.expected,currency)}</small></article>
          <article><span>!</span><b>{money(t.remaining,currency)}</b><small>Reste à recouvrer</small></article>
          <article><span>=</span><b>{t.in_order} sur {t.concerned}</b><small>Élèves à jour · {t.not_in_order} à relancer</small></article>
        </div>
        <div className="directionTable" role="table" aria-label="Résultats par section">
          <div className="directionRow head" role="row"><span>Section</span><span>Élèves</span><span>À jour</span><span>Pas à jour</span><span>Attendu</span><span>Encaissé</span><span>Reste</span><span>Taux</span></div>
          {[...report.sections,t].map((s:any,i:number)=><div role="row" key={i} className={`directionRow ${i===report.sections.length?'total':''}`}>
            <b>{s.label}</b><span>{s.concerned}</span><span>{s.in_order}</span><span>{s.not_in_order}</span><span>{money(s.expected,currency)}</span>
            <span>{money(s.collected,currency)}</span><span>{money(s.remaining,currency)}</span><strong>{pct(s.rate)}</strong></div>)}
        </div>
      </>}
        <section className="directionPupils" aria-label="Élèves à relancer">
          <div className="directionPupilsTitle"><div><h3>Élèves à relancer</h3></div><strong>{unpaid.length} élève(s)</strong></div>
          {/* Phone toolbar (Baymard / Material 3): the search always visible, « Filtres (n) » opens a bottom sheet */}
          <div className="dirTool">
            <label className="dirSearch"><NavGlyph g="search" size={17}/><input type="search" placeholder="Nom, matricule ou téléphone…" aria-label="Rechercher un élève à relancer" value={search} onFocus={e=>revealMobileField(e.currentTarget)} onChange={e=>setSearch(e.target.value)}/></label>
            <button type="button" className={`dirFilterBtn${chips.length?' on':''}`} onClick={openFilters} aria-haspopup="dialog"><NavGlyph g="sliders" size={17}/>Filtres{chips.length?<i>{chips.length}</i>:null}</button>
          </div>
          {chips.length>0&&<div className="dirChips" aria-label="Filtres actifs">{chips.map(([l,rm])=><button type="button" key={l} onClick={rm} aria-label={`Retirer le filtre ${l}`}>{l}<span aria-hidden="true">×</span></button>)}<button type="button" className="dirClear" onClick={clearAll}>Tout effacer</button></div>}
          <div className="directionPupilFilters">
            <label>Section<select aria-label="Section des élèves à relancer" value={section} onChange={e=>{setSection(e.target.value);setClassFilter('')}}><option value="">Toutes les sections autorisées</option>{sections.map(s=><option key={s}>{s}</option>)}</select></label>
            <label>Classe<select aria-label="Classe des élèves à relancer" value={classFilter} onChange={e=>setClassFilter(e.target.value)}><option value="">Toutes les classes autorisées</option>{classes.map(c=><option key={c}>{c}</option>)}</select></label>
            <label>Trier par<select aria-label="Ordre des élèves" value={sort} onChange={e=>setSort(e.target.value as PupilSort)}><option value="due">Reste dû (le plus élevé d’abord)</option><option value="name">Nom</option><option value="class">Classe</option></select></label>
          </div>
          <div className="dirSummary" role="status"><span><b>{filtered.length}</b> élève{filtered.length>1?'s':''} à relancer</span><span>Reste dû <b>{money(filtered.reduce((sum,s)=>sum+Number(s.remaining||0),0),currency)}</b></span>
            {can('finance.views.vf01.export')&&<>
              <button type="button" className="dirShare" disabled={!filtered.length} onClick={printUnpaid}><NavGlyph g="print" size={16}/>Imprimer la liste</button>
              <button type="button" className="dirShare" disabled={busy||!filtered.length} onClick={()=>void share()}><NavGlyph g="external" size={16}/>Partager la liste</button>
            </>}</div>
          {sheet&&<div className="dirSheetBackdrop" onClick={e=>{if(e.target===e.currentTarget)setSheet(false)}}><div className="dirSheet" role="dialog" aria-modal="true" aria-label="Filtrer les élèves à relancer">
            <div className="dirSheetHandle" aria-hidden="true"/>
            <header><h4>Filtrer</h4><button type="button" onClick={()=>setSheet(false)} aria-label="Fermer"><NavGlyph g="close" size={20}/></button></header>
            <div className="dirSheetBody">
              <label><span>Type de frais</span><select value={draft.fee} onChange={e=>setDraft({...draft, fee:e.target.value, period:''})}><option value="">Tous les frais échus</option>{fees.map((f:any)=><option key={f.id} value={f.id}>{f.label}</option>)}</select></label>
              <label><span>Période</span><select value={draft.period} onChange={e=>setDraft({...draft, period:e.target.value})} disabled={draftPeriods.length===0}><option value="">Toutes les périodes échues</option>{draftPeriods.map((x:any)=><option key={x.order} value={x.order}>{x.label}</option>)}</select></label>
              <details className="dirAdvancedFilters"><summary>Section, classe, date et tri</summary>
              <label><span>Section</span><select value={draft.section} onChange={e=>setDraft({...draft, section:e.target.value, classroom:''})}><option value="">Toutes les sections</option>{sections.map(s=><option key={s}>{s}</option>)}</select></label>
              <label><span>Classe</span><select value={draft.classroom} onChange={e=>setDraft({...draft, classroom:e.target.value})}><option value="">Toutes les classes</option>{draftClasses.map(c=><option key={c}>{c}</option>)}</select></label>
              <label><span>Situation au</span><input type="date" value={draft.date} max={today()} onChange={e=>setDraft({...draft, date:e.target.value||today()})}/></label>
              <fieldset><legend>Trier par</legend><div className="dirSeg">{([['due','Reste dû'],['name','Nom'],['class','Classe']] as const).map(([k,l])=><button type="button" key={k} aria-pressed={draft.sort===k} className={draft.sort===k?'on':''} onClick={()=>setDraft({...draft, sort:k})}>{l}</button>)}</div></fieldset>
              </details>
            </div>
            <footer><button type="button" className="dirGhost" onClick={()=>setDraft({fee:'', period:'', section:'', classroom:'', date:today(), sort:'due'})}>Tout effacer</button><button type="button" className="dirPrimary" onClick={applyFilters}>Appliquer les filtres</button></footer>
          </div></div>}
          <div className="directionPupilTable"><table><caption>Élèves non en ordre — {report.title}</caption><thead><tr><th>Élève</th><th>Section / classe</th><th>Non réglé</th><th>Parent ou tuteur</th><th>Reste dû</th><th>Relancer</th></tr></thead><tbody>
            {filtered.slice(currentPage*pageSize,(currentPage+1)*pageSize).map(s=><tr key={s.enrollment_id}><td className="dirPupilName"><b>{s.student_name}</b><small>{s.matricule}</small></td><td>{s.section_label}<small>{s.class_label}</small></td><td>{s.missing.join(', ')}</td><td>{s.contact_name||'Non renseigné'}<small>{s.contact_phone?<a href={`tel:${s.contact_phone.replace(/[^+0-9]/g,'')}`}>{s.contact_phone}</a>:'Téléphone non renseigné'}</small></td><td className="directionDebt">{money(s.remaining,currency)}</td><td className="dirActions">{(()=>{const l=relanceLinks(s,money(s.remaining,currency),schoolName);return l?<><a href={l.tel} aria-label={`Appeler ${s.contact_name||"le parent"}`}><NavGlyph g="phone" size={17}/><span>Appeler</span></a><a href={l.whatsapp} target="_blank" rel="noopener" aria-label="Écrire sur WhatsApp"><NavGlyph g="message" size={17}/><span>WhatsApp</span></a><a href={l.sms} aria-label="Envoyer un SMS"><NavGlyph g="doc" size={17}/><span>SMS</span></a></>:<small>Pas de numéro</small>})()}</td></tr>)}
            {!filtered.length&&<tr><td colSpan={6}>{unpaid.length?'Aucun élève ne correspond à ces filtres.':t.concerned?'Tous les élèves concernés sont en ordre.':'Aucun élève concerné. Modifiez les filtres pour élargir la recherche.'}</td></tr>}
          </tbody></table></div>
          {filtered.length>pageSize&&<nav className="directionPagination" aria-label="Pages des élèves à relancer"><button disabled={currentPage===0} onClick={()=>setPage(currentPage-1)}>Précédent</button><span>Page {currentPage+1} sur {maxPage+1}</span><button disabled={currentPage===maxPage} onClick={()=>setPage(currentPage+1)}>Suivant</button></nav>}
        </section>
        <p className="recoveryFootnote">
          {report.analysis.without_contact>0&&<>{report.analysis.without_contact} élève(s) pas à jour sans numéro de téléphone enregistré. </>}
          {(report.exempted_counts.ARRIVAL+report.exempted_counts.EXEMPTION)>0&&<>{report.exempted_counts.ARRIVAL+report.exempted_counts.EXEMPTION} élève(s) non concerné(s) (inscription après la date limite ou exonération), non comptés. </>}
        </p>
    </div>}
  </>;
}
