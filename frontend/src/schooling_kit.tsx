// Élèves & inscriptions — industrialised pieces (owner request 2026-10-25), Desktop golden master parity
// (app/ui/schooling_page.py: student filters year / section / class / status / sex, « Réinscription rapide »):
//  * ClassSelect (class_select.tsx): one compact field with search, sections and levels (never one endless list);
//  * StudentDirectoryPro: filters (section, class, Humanités option, sex, status, year or whole history), modern table,
//    exports with the same filters;
//  * ReenrollWizard: a re-enrollment is NOT a new enrollment — find a known pupil, see the last class, the arrears and
//    whether the pupil is already enrolled this year; the next class is proposed (promotion), the family is reused.
import React, {useEffect, useMemo, useState} from 'react';
import {MobileFilters, type FilterChip} from './platform/mobile_filters';
import {toast} from 'sonner';
import {
  SchoolClass, SchoolOption, SchoolingStudent, StudentFilters, type StudentKind, enrollFamily, listOptionSelector, listStudents, listYearSelector, studentDirectoryPdf, studentDirectoryXlsx, enrollmentRegister,
  type AcademicYear, type AdmissionPayment, type AdmissionPreview, type EnrollmentBatchInput, createEnrollmentDossier, previewFamilyEnrollment,
} from './api';
import {friendlyError, UserFacingError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {exportManaged, previewPdf} from './document_io';
import './schooling_kit.css';
import {ClassSelect} from './class_select';
import {AdmissionSettlement, settlementAction} from './admission_settlement';
import {hasFinance} from './finance_module';
import {isOfflineError} from './offline/admission_offline';

export const STATUS_FR: Record<string, string> = {ACTIVE: 'Actif', ABANDON: 'Abandon', TRANSFERRED: 'Transféré', SUSPENDED: 'Suspendu', GRADUATED: 'Diplômé'};
/** Lists opened by the cards at the top of the module. */
/** The word and the colour of a pupil: a death is never called a dropout. */
type Situation = {status: string; deceased?: boolean};
export const statusOf = (s: Situation) => s.deceased ? 'Décès' : STATUS_FR[s.status] ?? s.status;
export const statusTone = (s: Situation) => s.deceased ? 'deceased' : s.status.toLowerCase();
export const KIND_FR: Record<StudentKind, string> = {NEW: 'Nouvelles inscriptions', REENROLLMENT: 'Réinscriptions', STAFF_CHILD: 'Enfants d’agents', MOVED: 'Départs', TO_COMPLETE: 'Dossiers à compléter'};
const fullName = (s: Pick<SchoolingStudent, 'last_name' | 'middle_name' | 'first_name'>) => [s.last_name, s.middle_name, s.first_name].filter(Boolean).join(' ');
const initials = (s: Pick<SchoolingStudent, 'last_name' | 'first_name'>) => `${s.last_name?.[0] ?? ''}${s.first_name?.[0] ?? ''}`;
const sections = (classes: SchoolClass[]) => [...new Map(classes.map(c => [c.section_id, {id: c.section_id, label: c.section_label ?? 'Section', code: c.section_code ?? ''}])).values()];

/** Directory with Desktop filters (+ Humanités option), modern table, filtered exports. */
export function StudentDirectoryPro({token, schoolName, classes, filters, setFilters, students, loading, can, onSelect, page, hasMore, onPage}: {
  token: string; schoolName: string; classes: SchoolClass[]; filters: StudentFilters; setFilters: (f: StudentFilters) => void; students: SchoolingStudent[]; loading: boolean;
  can: (p: string) => boolean; onSelect: (s: SchoolingStudent) => void; page: number; hasMore: boolean; onPage: (p: number) => void}) {
  const [options, setOptions] = useState<SchoolOption[]>([]); const [years, setYears] = useState<AcademicYear[]>([]);
  useEffect(() => { listOptionSelector(token,'students.read').then(o => setOptions(o.filter(x => x.enabled))).catch(() => setOptions([])); listYearSelector(token).then(setYears).catch(() => setYears([])); }, [token]);
  const secs = sections(classes);
  const soleSection=secs.length===1?secs[0].id:'';
  useEffect(()=>{const nextSection=soleSection||(secs.some(s=>s.id===filters.section_id)?filters.section_id:'');const nextClass=classes.some(c=>c.id===filters.class_id&&(!nextSection||c.section_id===nextSection))?filters.class_id:'';if((nextSection||'')!==(filters.section_id||'')||nextClass!==(filters.class_id||''))setFilters({...filters,section_id:nextSection,class_id:nextClass,option_id:''})},[classes,token]);
  const set = (patch: StudentFilters) => setFilters({...filters, ...patch});
  const classChoices = classes.filter(c => (!filters.section_id || c.section_id === filters.section_id) && (!filters.option_id || c.option_id === filters.option_id));
  const optionChoices=options.filter(o=>!filters.section_id||o.section_id===filters.section_id);
  const active = (['section_id', 'class_id', 'option_id', 'gender', 'status', 'academic_year_id'] as const).filter(k => filters[k]).length + (filters.all_years ? 1 : 0);
  const yearLabel = filters.all_years ? 'Tout l’historique' : years.find(y => y.id === filters.academic_year_id)?.label;
  const studentChips: FilterChip[] = [
    ...(filters.kind ? [{label: KIND_FR[filters.kind], onClear: () => set({kind: ''})}] : []),
    ...(filters.section_id && secs.length > 1 ? [{label: secs.find(x => x.id === filters.section_id)?.label ?? 'Section', onClear: () => set({section_id: '', class_id: '', option_id: ''})}] : []),
    ...(filters.option_id ? [{label: options.find(o => o.id === filters.option_id)?.label ?? 'Option', onClear: () => set({option_id: '', class_id: ''})}] : []),
    ...(filters.class_id ? [{label: classes.find(c => c.id === filters.class_id)?.label ?? 'Classe', onClear: () => set({class_id: ''})}] : []),
    ...(filters.gender ? [{label: filters.gender === 'F' ? 'Filles' : 'Garçons', onClear: () => set({gender: '' as StudentFilters['gender']})}] : []),
    ...(filters.status ? [{label: `${STATUS_FR[filters.status as keyof typeof STATUS_FR] ?? filters.status}s`, onClear: () => set({status: ''})}] : []),
    ...(yearLabel ? [{label: yearLabel, onClear: () => set({all_years: false, academic_year_id: ''})}] : [])];
  async function pdf() { try { previewPdf(await studentDirectoryPdf(token, filters)); } catch (e) { toast.error(friendlyError(e)); } }
  async function xlsx() { try { await exportManaged(await studentDirectoryXlsx(token, filters), {school: schoolName, module: 'Scolarité', category: 'Élèves', filename: 'annuaire_eleves.xlsx'}); } catch (e) { toast.error(friendlyError(e)); } }
  async function register(kind: 'pdf' | 'xlsx') { try { const blob = await enrollmentRegister(token, kind, filters); if (kind === 'pdf') previewPdf(blob); else await exportManaged(blob, {school: schoolName, module: 'Scolarité', category: 'Inscriptions', filename: 'registre_inscriptions.xlsx'}); } catch (e) { toast.error(friendlyError(e)); } }
  return <section className="kp-directory">
    <div className="kp-toolbar">
      <div className="kp-searchBig"><NavGlyph g="search" size={18}/><input aria-label="Rechercher un élève" placeholder="Matricule, nom, famille, responsable ou téléphone…" value={filters.q ?? ''} onChange={e => set({q: e.target.value})}/></div>
      <div className="kp-exports">{can('students.directory.export') && <><button type="button" onClick={() => void pdf()}><NavGlyph g="doc" size={15}/>PDF</button><button type="button" onClick={() => void xlsx()}><NavGlyph g="sheet" size={15}/>Excel</button></>}
        {can('enrollments.export') && <span className="kp-register" role="group" aria-label="Registre des inscriptions"><small>Registre des inscriptions</small><button type="button" onClick={() => void register('pdf')} aria-label="Registre des inscriptions en PDF"><NavGlyph g="doc" size={15}/>PDF</button><button type="button" onClick={() => void register('xlsx')} aria-label="Registre des inscriptions en Excel"><NavGlyph g="sheet" size={15}/>Excel</button></span>}</div>
    </div>
    {/* One filter pattern for every list (owner, 2026-11-30): inline on a computer, bottom sheet + chips on a phone */}
    <MobileFilters title="Filtrer les élèves" inlineClassName="kp-filters" chips={studentChips} onClearAll={() => setFilters({q: filters.q})}
      resultLabel={loading ? 'Voir les élèves' : `Voir ${students.length}${hasMore ? '+' : ''} élève${students.length > 1 ? 's' : ''}`}>

      <label><span>Liste</span><select value={filters.kind ?? ''} onChange={e => set({kind: e.target.value as StudentFilters['kind']})}><option value="">Tous les élèves</option>{Object.entries(KIND_FR).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <label><span>Section</span><select value={filters.section_id ?? ''} onChange={e => set({section_id: e.target.value, class_id: '', option_id: e.target.value && secs.find(s => s.id === e.target.value)?.code !== 'SECONDAIRE' ? '' : filters.option_id})}>
        {secs.length>1&&<option value="">Toutes les sections autorisées</option>}{secs.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
      {optionChoices.length > 0 && <label><span>Option</span><select value={filters.option_id ?? ''} onChange={e => set({option_id: e.target.value, class_id: ''})}><option value="">Toutes</option>{optionChoices.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}</select></label>}
      <label><span>Classe</span><select value={filters.class_id ?? ''} onChange={e => set({class_id: e.target.value})}><option value="">Toutes</option>{classChoices.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
      <label><span>Sexe</span><select value={filters.gender ?? ''} onChange={e => set({gender: e.target.value as StudentFilters['gender']})}><option value="">Filles et garçons</option><option value="F">Filles</option><option value="M">Garçons</option></select></label>
      <label><span>Statut</span><select value={filters.status ?? ''} onChange={e => set({status: e.target.value})}><option value="">Tous</option>{Object.entries(STATUS_FR).slice(0, 4).map(([k, l]) => <option key={k} value={k}>{l}s</option>)}</select></label>
      <label><span>Année</span><select value={filters.all_years ? 'ALL' : filters.academic_year_id ?? ''} onChange={e => set(e.target.value === 'ALL' ? {all_years: true, academic_year_id: ''} : {all_years: false, academic_year_id: e.target.value})}>
        <option value="">Année en cours</option>{years.filter(y => y.status !== 'ACTIVE').map(y => <option key={y.id} value={y.id}>{y.label}</option>)}<option value="ALL">Tout l’historique</option></select></label>
        </MobileFilters>
    <div className="kp-table" role="table" aria-label="Élèves">
      <div className="kp-row kp-head" role="row"><span role="columnheader">Élève</span><span role="columnheader">Classe</span><span role="columnheader">Famille</span><span role="columnheader">Dossier</span><span role="columnheader">Statut</span><span aria-hidden="true"/></div>
      {loading && students.length === 0 ? [0, 1, 2, 3].map(i => <div key={i} className="kp-row kp-skel"><i/><i/><i/><i/><i/></div>)
        : students.length === 0 ? <div className="kp-emptyRow"><NavGlyph g="students" size={26}/><b>Aucun élève ne correspond</b><small>Modifiez la recherche ou les filtres.</small></div>
        : students.map(s => <button key={s.id} type="button" role="row" className="kp-row" onClick={() => onSelect(s)}>
          <span className="kp-who"><i className={s.gender === 'F' ? 'f' : ''}>{initials(s)}</i><span><b>{fullName(s)}</b><small>{s.matricule}</small></span></span>
          <span><b>{s.class_label ?? '—'}</b><small>{s.section_label ?? ''}{filters.all_years && s.academic_year_label ? ` · ${s.academic_year_label}` : ''}</small></span>
          <span><b>{s.family_name ?? '—'}</b><small>{s.family_phone ?? 'Contact à compléter'}</small></span>
          <span className="kp-progress" title={`Dossier complété à ${s.profile_completeness} %`}><i><b style={{width: `${s.profile_completeness}%`}}/></i><small>{s.profile_completeness} %</small></span>
          <span><em className={`kp-status ${statusTone(s)}`}>{statusOf(s)}</em></span>
          <span className="kp-chev" aria-hidden="true"><NavGlyph g="chevronRight" size={16}/></span>
        </button>)}
    </div>
    <div className="kp-pager"><span>Page {page + 1}{students.length ? ` · ${students.length} élève(s) affiché(s)` : ''}</span>
      <button type="button" disabled={page === 0} onClick={() => onPage(page - 1)}>‹ Précédente</button><button type="button" disabled={!hasMore} onClick={() => onPage(page + 1)}>Suivante ›</button></div>
  </section>;
}

/** Next class proposed for a re-enrollment: the level that follows, same option and same parallel letter when possible. */
export function proposeNextClass(last: {class_reference_code?: string | null; class_option_id?: string | null; class_label?: string | null}, classes: SchoolClass[], order: Record<string, number>): string {
  const ref = (last.class_reference_code ?? '').toUpperCase(); if (!ref || order[ref] === undefined) return '';
  const next = Object.entries(order).filter(([, o]) => o > order[ref]).sort((a, b) => a[1] - b[1])[0]?.[0]; if (!next) return '';
  const letter = /\s([A-J])$/.exec(last.class_label ?? '')?.[1];
  const pool = classes.filter(c => (c.reference_code ?? '').toUpperCase() === next);
  const sameOption = pool.filter(c => !last.class_option_id || c.option_id === last.class_option_id);
  const candidates = sameOption.length ? sameOption : pool;
  return (candidates.find(c => letter && c.label.endsWith(` ${letter}`)) ?? candidates[0])?.id ?? '';
}

export function ReenrollWizard({token, classes, refOrder, levelLabels, onClose, onDone}: {token: string; classes: SchoolClass[]; refOrder: Record<string, number>; levelLabels?: Record<string, string>; onClose: () => void; onDone: () => Promise<void>}) {
  const [q, setQ] = useState(''); const [hits, setHits] = useState<SchoolingStudent[]>([]); const [busy, setBusy] = useState(false); const [searching, setSearching] = useState(false);
  const [pupil, setPupil] = useState<SchoolingStudent | null>(null); const [classId, setClassId] = useState(''); const [error, setError] = useState('');
  const [active, setActive] = useState<AcademicYear | null>(null);
  useEffect(() => { listYearSelector(token).then(y => setActive(y.find(x => x.status === 'ACTIVE') ?? null)).catch(() => setActive(null)); }, [token]);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === 'Escape' && !busy) onClose(); }; window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k); }, [busy, onClose]);
  useEffect(() => { if (q.trim().length < 2) { setHits([]); return; } setSearching(true);
    const t = window.setTimeout(() => listStudents(token, {q: q.trim(), all_years: true, limit: 12}).then(r => setHits(r.items)).catch(() => setHits([])).finally(() => setSearching(false)), 220);
    return () => window.clearTimeout(t); }, [q, token]);
  const yearClasses = classes.filter(c => !active || c.academic_year_id === active.id);
  const suggested = pupil ? proposeNextClass(pupil, yearClasses, refOrder) : '';
  const already = pupil && active && pupil.academic_year_id === active.id && pupil.enrollment_status !== 'CANCELLED';
  function choose(s: SchoolingStudent) { setPupil(s); setError(''); setClassId(proposeNextClass(s, yearClasses, refOrder)); }
  // Atomic re-enrollment (owner report 2026-11-06): the conditions fixed by the school are paid in the same operation.
  const [preview, setPreview] = useState<AdmissionPreview | null>(null); const [previewBusy, setPreviewBusy] = useState(false); const [previewError, setPreviewError] = useState('');
  const [previewOffline, setPreviewOffline] = useState(false);
  const [waivers, setWaivers] = useState<Record<number, string>>({}); const [payment, setPayment] = useState<AdmissionPayment>({mode: 'CASH', reference: ''});
  const input = (withWaiver: boolean): EnrollmentBatchInput | null => !pupil || !classId || !pupil.gender || pupil.gender === 'X' ? null
    : {family_id: pupil.family_id, household_confidence: 'CERTAIN', children: [{student_id: pupil.id, class_id: classId, gender: pupil.gender as 'M' | 'F', origin: 'REENROLLMENT',
        condition_waiver: withWaiver && (waivers[0] ?? '').trim().length >= 5 ? waivers[0].trim() : null} as any]};
  useEffect(() => {
    const body = input(!!preview?.can_waive);
    setPreviewOffline(false);
    if (!body || already) { setPreview(null); setPreviewBusy(false); return; }
    let current = true;
    setPreviewBusy(true);
    setPreviewError('');
    const t = window.setTimeout(async () => {
      try {
        const result = await previewFamilyEnrollment(token,body);
        if (current) setPreview(result);
      } catch (error) {
        if (current) {
          setPreviewOffline(isOfflineError(error) || (error instanceof UserFacingError && error.code === 'SESSION_RESTORING'));
          setPreviewError(friendlyError(error));
          setPreview(null);
        }
      } finally {
        if (current) setPreviewBusy(false);
      }
    }, waivers[0] ? 450 : 150);
    return () => { current = false; window.clearTimeout(t); };
  }, [token, pupil?.id, classId, already, preview?.can_waive ? waivers[0] : '']);
  const action = settlementAction(preview, 1);
  async function submit() {
    if (!pupil) return; if (!classId) { setError('Choisissez la nouvelle classe.'); return; }
    if (!pupil.gender || pupil.gender === 'X') { setError('Le sexe de l’élève est à compléter dans sa fiche avant la réinscription.'); return; }
    if (!preview && !previewOffline) return;
    try { setBusy(true); setError('');
      const target = classes.find(c => c.id === classId)?.label ?? 'nouvelle classe';
      if (previewOffline || action.kind === 'DOSSIER') {
        const dossier = await createEnrollmentDossier(token, input(!previewOffline)!);
        if ('offline_queued' in dossier && dossier.offline_queued) toast.success('Dossier de réinscription enregistré sur cet appareil', {description: 'Il sera envoyé au retour de la connexion.'});
        else toast.success(`Dossier de réinscription de ${fullName(pupil)} enregistré${hasFinance() ? ' en attente de paiement' : ''}`, hasFinance() ? {description: 'Le caissier encaissera et la réinscription deviendra effective en une seule opération.'} : undefined);
        await onDone(); onClose(); return;
      }
      const res = await enrollFamily(token, {...input(Boolean(preview?.can_waive))!, payment: action.kind === 'PAY' ? {mode: payment.mode, reference: (payment.reference ?? '').trim() || null} : null});
      const receipts = (res?.admission_payment?.lines ?? []).map((l: any) => l.receipt_number).filter(Boolean);
      if (res?.offline_queued) toast.success(`Hors connexion : réinscription de ${fullName(pupil)} en ${target} enregistrée sur cet appareil`, {description: 'Envoyée automatiquement au retour de la connexion.'});
      else toast.success(`${fullName(pupil)} est réinscrit(e) en ${target}`, receipts.length ? {description: `Conditions payées · reçu ${receipts.join(', ')}`} : undefined); await onDone(); onClose();
    } catch (e) { setError(friendlyError(e)); } finally { setBusy(false); }
  }
  return <div className="kp-backdrop" onClick={() => { if (!busy) onClose(); }}>
    <div className="kp-dialog" role="dialog" aria-modal="true" aria-labelledby="kp-re-title" onClick={e => e.stopPropagation()}>
      <header className="kp-dhead"><span className="kp-dicon"><NavGlyph g="sync" size={22}/></span><div><h3 id="kp-re-title">Réinscription</h3>
        <p>Élève déjà connu de l’école : sa fiche, sa famille et son historique sont conservés. {active ? `Année : ${active.label}.` : ''}</p></div>
        <button type="button" className="kp-close" aria-label="Fermer" onClick={onClose} disabled={busy}><NavGlyph g="close" size={18}/></button></header>
      <div className="kp-dbody">
        <section><h4><span>1</span>Retrouver l’élève</h4>
          <div className="kp-searchBig"><NavGlyph g="search" size={18}/><input autoFocus aria-label="Rechercher l’élève à réinscrire" placeholder="Matricule, nom de l’élève, famille ou téléphone…" value={q} onChange={e => setQ(e.target.value)}/></div>
          {!pupil && <div className="kp-hits">{searching && <p className="kp-empty">Recherche…</p>}
            {!searching && q.trim().length >= 2 && hits.length === 0 && <p className="kp-empty">Aucun élève connu ne correspond. Pour un nouvel élève, utilisez « Nouvelle inscription ».</p>}
            {hits.map(s => <button key={s.id} type="button" className="kp-hit" onClick={() => choose(s)}><i>{initials(s)}</i><span><b>{fullName(s)}</b><small>{s.matricule} · {s.class_label ?? 'sans classe'}{s.academic_year_label ? ` · ${s.academic_year_label}` : ''}</small></span>
              <em className={`kp-status ${statusTone(s)}`}>{statusOf(s)}</em></button>)}</div>}
          {pupil && <div className="kp-pupil"><i>{initials(pupil)}</i><div><b>{fullName(pupil)}</b><small>{pupil.matricule} · famille {pupil.family_name ?? '—'}{pupil.family_phone ? ` · ${pupil.family_phone}` : ''}</small>
            <small>Dernière classe : <b>{pupil.class_label ?? '—'}</b>{pupil.academic_year_label ? ` (${pupil.academic_year_label})` : ''} · statut {statusOf(pupil)}</small></div>
            <button type="button" className="kp-link" onClick={() => { setPupil(null); setClassId(''); }}>Changer</button></div>}
          {already && <div className="kp-warn" role="alert"><NavGlyph g="alert" size={16}/> Cet élève est déjà inscrit en {active?.label} ({pupil?.class_label}). Un changement de classe se fait depuis sa fiche.</div>}
          {pupil?.deceased && <div className="kp-warn" role="alert"><NavGlyph g="alert" size={16}/> Le décès de cet élève est noté : il ne peut pas être réinscrit. Si c’est une erreur, ouvrez sa fiche et touchez « Réintégrer ».</div>}
          {pupil && !pupil.deceased && pupil.status !== 'ACTIVE' && <div className="kp-note"><NavGlyph g="info" size={16}/> Statut actuel : {statusOf(pupil)}. La réinscription le remet dans l’année en cours{hasFinance() ? ' ; les dettes antérieures restent dues séparément' : ''}.</div>}
        </section>
        {pupil && !already && !pupil.deceased && <section><h4><span>2</span>Nouvelle classe {suggested && <small>la classe suivante est proposée</small>}</h4>
          <ClassSelect classes={yearClasses} value={classId} onChange={setClassId} suggested={suggested} levelLabels={levelLabels} ariaLabel="Nouvelle classe"/></section>}
        {pupil && !already && classId && <section><h4><span>3</span>{hasFinance() ? 'Conditions de réinscription' : 'Vérification'}</h4>
          {previewOffline ? <div className="kp-note" role="status">Vous pouvez enregistrer le dossier sur cet appareil. Le serveur vérifiera les conditions au retour de la connexion, {hasFinance() ? 'avant tout paiement' : 'avant d’inscrire l’élève'}.</div> :
          <AdmissionSettlement preview={preview} loading={previewBusy} error={previewError} waivers={waivers} onWaiver={(i, r) => setWaivers(w => { const n = {...w}; if (r === null) delete n[i]; else n[i] = r; return n; })} payment={payment} onPayment={setPayment}/>}</section>}
        {error && <div className="error" role="alert">{error}</div>}
      </div>
      <footer className="kp-dfoot"><span className="kp-summary">{pupil && classId ? <>{fullName(pupil)} → <b>{classes.find(c => c.id === classId)?.label}</b></> : 'Retrouvez l’élève, puis choisissez sa nouvelle classe'}</span>
        <button type="button" className="kp-btn ghost" onClick={onClose} disabled={busy}>Annuler</button>
        <button type="button" className="kp-btn primary" disabled={busy || !pupil || !!already || !classId || previewBusy || (!previewOffline && (!preview || action.kind === 'BLOCKED'))} onClick={() => void submit()}><NavGlyph g="sync" size={16}/>{busy ? 'Réinscription…' : previewOffline ? 'Enregistrer le dossier' : action.kind === 'ENROLL' ? 'Réinscrire' : action.label.replace('et inscrire', 'et réinscrire')}</button></footer>
    </div></div>;
}
