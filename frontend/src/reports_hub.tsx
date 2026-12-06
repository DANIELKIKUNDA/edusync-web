// Rapports (owner report 2026-10-25: opening the tab showed « Une difficulté est survenue »). The hub opened « Rapports
// périodiques » for everyone, a screen that needs finance.reports.periodic.generate. Each section is now shown only to the
// roles holding its capability and the first allowed one opens; the cashier finally reaches what his role grants: the
// daily financial report, the article sales report and the register of generated reports.
import React, {useEffect, useMemo, useState} from 'react';
import {toast} from 'sonner';
import {cashDayPdf, type SchoolCashDay} from './api';
import {formatMoney} from './platform/format';
import {previewPdf} from './document_io';
import {friendlyError} from './platform/errors';
import {NavGlyph} from './platform/nav_icons';
import {FinanceAnalyses, PeriodicReports, getJson} from './reports_ui';
import {ProductSalesReport} from './schooling_parity_ui';
import {generatedReports, type GeneratedReport} from './api';
import './reports_hub.css';
import {DateInput} from './platform/date_input';

type Key = 'daily' | 'periodic' | 'sales' | 'analyses' | 'templates' | 'history';
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const PERIOD: Record<string, string> = {JOURNALIER: 'Journalier', HEBDOMADAIRE: 'Hebdomadaire', MENSUEL: 'Mensuel', PERSONNALISE: 'Personnalisé', ARCHIVE: 'Document archivé'};
const frDay=(v:string)=>{const [y,m,d]=v.split('-').map(Number);return y&&m&&d?new Date(y,m-1,d).toLocaleDateString('fr-FR') : v};
const revealMobileField=(el:HTMLElement)=>{if(!window.matchMedia?.('(max-width: 800px)').matches)return;window.setTimeout(()=>el.scrollIntoView({block:'center',behavior:'smooth'}),180)};

/* Owner, 2026-11-08: « est-ce normal que le promoteur ait Générer le rapport officiel ? » — no. An official report is frozen
   and archived by those who run the cash and the finances (caissier, gestionnaire, responsable financier, direction for its
   section); the promoteur (and his assistant, a clone of the role) reads: preview, download, the reports already generated
   — and receives them. He is recognised by what he does: he supervises the cash desks without operating any of them nor
   deciding (no receipt, no financial decision). His rights are unchanged, so he keeps seeing every archived report. */
export function officialReportProducer(can: (p: string) => boolean): boolean {
  const supervisesOnly = can('finance.cash.other.read') && !can('finance.decisions.create') && !can('finance.receipts.print') && !can('finance.checkout.collect');
  return !supervisesOnly;
}

export function ReportsHubPro({token, can, templates}: {token: string; can: (p: string) => boolean; templates: React.ReactNode}) {
  const producer = officialReportProducer(can);
  // Templates and the register of generated reports are school-wide read models: the server says whether this actor's
  // scope reaches them (a section-only Préfet / Directeur does not — PR #27). Unknown (no periodic right) = unchanged.
  const [schoolHistory, setSchoolHistory] = useState(true);
  useEffect(() => { if (!can('finance.reports.periodic.generate')) return;
    getJson<{generated_history_available: boolean}>(token, '/finance/reports/profiles', 'Profils indisponibles')
      .then(x => setSchoolHistory(x.generated_history_available !== false)).catch(() => {}); }, [token, can]);
  const sections = useMemo(() => ([
    ['daily', 'Rapport du jour', 'doc', can('finance.reports.daily.generate')],
    ['periodic', 'Rapports périodiques', 'calendar', can('finance.reports.periodic.generate')],
    ['sales', 'Ventes d’articles', 'cart', can('finance.products.sales_report.read')],
    ['analyses', 'Analyses de gestion', 'chart', can('finance.analysis.by_fee.read') || can('finance.analysis.by_cashier.read') || can('finance.analysis.advance.read')],
    ['templates', 'Synthèses par modèle', 'layers', can('finance.reports.periodic.generate') && schoolHistory],
    ['history', 'Rapports générés', 'clock', can('finance.reports.history.read') && schoolHistory],
  ] as Array<[Key, string, string, boolean]>).filter(s => s[3]), [can, schoolHistory]);
  const [key, setKey] = useState<Key | null>(sections[0]?.[0] ?? null);
  if (!sections.length) return <p className="rh-empty">Aucun rapport n’est ouvert à votre rôle.</p>;
  return <section className="rh-root">
    <nav className="rh-tabs" role="tablist" aria-label="Rapports">{sections.map(([k, l, g]) => <button key={k} type="button" role="tab" aria-selected={key === k} className={key === k ? 'on' : ''} onClick={() => setKey(k)}><NavGlyph g={g} size={16}/>{l}</button>)}</nav>
    {key === 'daily' && <DailyReport token={token} official={producer}/>}
    {key === 'periodic' && <PeriodicReports token={token} can={can} official={producer}/>}
    {key === 'sales' && <ProductSalesReport token={token}/>}
    {key === 'analyses' && <FinanceAnalyses token={token} can={(p: string) => p !== 'finance.products.sales_report.read' && can(p)}/>}
    {key === 'templates' && templates}
    {key === 'history' && <GeneratedList token={token}/>}
  </section>;
}

type DailyPreview = Pick<SchoolCashDay, 'day' | 'status' | 'totals'> & {
  payments?: {payment_id: string; party: string; class_label: string | null; allocation_detail: string | null;
    amount: string; currency: string; reference: string; reversed: boolean}[];
};

function DailyReport({token, official}: {token: string; official: boolean}) {
  const [day, setDay] = useState(iso(new Date())); const [busy, setBusy] = useState<'preview'|'official'|''>('');
  const [summary, setSummary] = useState<DailyPreview | null>(null);
  async function open(preview:boolean) { try { setBusy(preview?'preview':'official'); previewPdf(await cashDayPdf(token, 'report', day, preview), preview?'Aperçu du rapport financier journalier':'Rapport financier journalier officiel');
      toast.success(preview?'Aperçu préparé':'Rapport officiel généré et archivé dans Documents'); }
    catch (e) {
      if (!preview) { toast.error(friendlyError(e)); return; }
      try {
        setSummary(await getJson<DailyPreview>(token,
          `/finance/cash/day/report-preview?${new URLSearchParams({day})}`, 'Rapport journalier indisponible'));
      } catch (error) { toast.error(friendlyError(error)); }
    } finally { setBusy(''); } }
  return <article className="rh-card"><div><h4>Rapport financier journalier</h4><p>{official ? 'L’aperçu ne crée aucun document officiel. « Générer le rapport officiel » archive une version figée dans Documents.' : 'Consultez le rapport de n’importe quelle journée. Les rapports officiels archivés par la caisse et la gestion sont dans « Rapports générés » et dans Documents.'}</p></div>
    <div className="rh-row"><label className="rh-field"><span>Journée</span><DateInput value={day} max={iso(new Date())} onChange={e => setDay(e.target.value)}/></label>
      <button type="button" className="rh-btn" disabled={!!busy || !day} onClick={() => void open(true)}><NavGlyph g="eye" size={17}/>{busy==='preview'?'Préparation…':'Aperçu'}</button>
      {official && <button type="button" className="rh-btn primary" disabled={!!busy || !day} onClick={() => void open(false)}><NavGlyph g="doc" size={17}/>{busy==='official'?'Génération…':'Générer le rapport officiel'}</button>}</div>
    {summary?.day === day && <section aria-label="Totaux du rapport journalier">
      <h5>Totaux du {frDay(summary.day)} · {summary.status === 'CLOSED' ? 'Journée clôturée' : 'Journée ouverte'}</h5>
      {summary.totals.length ? <ul>{summary.totals.map(total => <li key={total.currency}>
        Entrées {formatMoney(total.entries, total.currency)} · Sorties {formatMoney(total.outflows, total.currency)} · Solde {formatMoney(total.net, total.currency)}
      </li>)}</ul> : <p>Aucun mouvement pour cette journée.</p>}
      {!!summary.payments?.length && <section aria-label="Paiements par élève">
        <h5>Paiements par élève</h5>
        <ul className="rh-dailyPayments">{summary.payments.map(payment => <li key={payment.payment_id}>
          <strong>{payment.party || 'Élève'}</strong>
          <span>{[payment.class_label, payment.reference].filter(Boolean).join(' · ')}</span>
          {payment.allocation_detail && <span>{payment.allocation_detail}</span>}
          <b>{formatMoney(payment.amount, payment.currency)}</b>
          {payment.reversed && <span>Contre-opération enregistrée</span>}
        </li>)}</ul>
      </section>}
    </section>}
  </article>;
}

function GeneratedList({token}: {token: string}) {
  const [items, setItems] = useState<GeneratedReport[] | null>(null); const [err, setErr] = useState(''); const [q, setQ] = useState('');
  useEffect(() => { generatedReports(token).then(setItems).catch(e => setErr(friendlyError(e))); }, [token]);
  const [generatedDay, setGeneratedDay] = useState('');
  const search = q.trim().toLocaleLowerCase('fr');
  const schoolDate = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Africa/Lubumbashi', year: 'numeric', month: '2-digit', day: '2-digit',
  });
  const rows = (items ?? []).filter(report =>
    (!generatedDay || schoolDate.format(new Date(report.generated_at)) === generatedDay) &&
    (!search || `${report.report_label} ${report.profile_code}`.toLocaleLowerCase('fr').includes(search))
  );
  return <article className="rh-card"><div className="rh-row spread"><div><h4>Rapports générés</h4><p>Les rapports officiels numérotés et les rapports archivés sont également classés dans « Documents ».</p></div>
    <label className="rh-search"><NavGlyph g="search" size={15}/><input value={q} onFocus={e=>revealMobileField(e.currentTarget)} onChange={e => setQ(e.target.value)} placeholder="Numéro, profil…" aria-label="Rechercher un rapport"/></label></div>
    <div className="rh-row">
      <label className="rh-field"><span>Date de génération</span>
        <DateInput aria-label="Date de génération" value={generatedDay} onChange={e => setGeneratedDay(e.target.value)}/>
      </label>
      {(generatedDay || q) && <button type="button" className="softBtn" onClick={() => { setGeneratedDay(''); setQ(''); }}>Réinitialiser les filtres</button>}
    </div>
    {err && <div className="error" role="alert">{err}</div>}
    <div className="rh-table" role="table" aria-label="Rapports générés"><div className="rh-tr rh-th" role="row"><span>N°</span><span>Profil</span><span>Période</span><span>Du</span><span>Au</span><span>Généré le</span></div>
      {rows.map(r => <div className="rh-tr" role="row" key={r.id}><span data-label="N°"><b>{r.report_label}</b></span><span data-label="Profil">{r.profile_code}</span><span data-label="Période">{PERIOD[r.period_type] ?? r.period_type}</span><span data-label="Du">{frDay(r.start_date)}</span><span data-label="Au">{frDay(r.end_date)}</span><span data-label="Généré le">{new Date(r.generated_at).toLocaleString('fr-FR', {dateStyle: 'short', timeStyle: 'short', timeZone: 'Africa/Lubumbashi'})}</span></div>)}
      {items && rows.length === 0 && <p className="rh-empty">{generatedDay || search ? 'Aucun rapport ne correspond aux filtres.' : 'Aucun rapport généré pour le moment.'}</p>}
      {!items && !err && <p className="rh-empty">Chargement…</p>}</div></article>;
}
