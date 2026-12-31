// Moteur de questions (propriétaire, 30/12/2026) : ce que le serveur répond, et l'écran qui montre la même chose.
import {openPedagogyTab} from './pedagogy_nav';
import {setFinanceTarget, type FinanceTarget} from './finance_nav';
import {openUnpaid} from './unpaid_nav';

export type AnswerRow = {title: string; detail: string; value: string};
export type Answer = {sentence: string; figures: AnswerRow[]; rows: AnswerRow[]; total_rows: number; notes: string[];
  screen: {key: string; label: string; period_order: number | null; student_id?: string | null} | null; understood: boolean; proposed: string[]};

const FINANCE: Record<string, FinanceTarget> = {RECOVERY: 'recovery', CASH: 'cash', CHECKOUT: 'checkout', REPORTS: 'reports', CONTROLS: 'controls', PRODUCTS: 'products', IMPORT: 'import'};
const PEDAGOGY: Record<string, string> = {ATTENDANCE: 'attendance', FOLLOW: 'follow', MINE: 'mine', BULLETINS: 'bulletins', HONOURS: 'honours', CALENDAR: 'calendar', PROGRAMMES: 'programmes',
  TEACHERS: 'teachers', CONDUCT: 'conduct', LINKS: 'links'};
const MODULES = ['students', 'headcounts', 'personnel', 'settings', 'access', 'communications', 'documents', 'stewardship', 'supervision', 'sync', 'subscription', 'parents'];
const moduleOf = (key: string) => key === 'UNPAID' || FINANCE[key] ? 'finance' : PEDAGOGY[key] ? 'pedagogy' : key === 'STUDENT' ? 'students' : MODULES.find(m => m === key.toLowerCase());

/** The module to open, once the screen inside it has been asked for. */
export function openAnswerScreen(screen: NonNullable<Answer['screen']>, go: (module: string) => void) {
  if (screen.key === 'UNPAID') openUnpaid({periodOrder: screen.period_order});
  else if (FINANCE[screen.key]) setFinanceTarget(FINANCE[screen.key]);
  else if (PEDAGOGY[screen.key]) openPedagogyTab(PEDAGOGY[screen.key]);
  else if (screen.key === 'STUDENT' && screen.student_id) {
    try { sessionStorage.setItem('edusync.students.open', screen.student_id); } catch { /* optional browser storage */ }
    window.dispatchEvent(new CustomEvent('edusync:student-open'));      // the pupils' page may already be open
  }
  go(moduleOf(screen.key)!);
}
export const canOpenAnswerScreen = (screen: Answer['screen'], modules: string[]) => !!screen && modules.includes(moduleOf(screen.key) ?? '');
