// Moteur de questions (propriétaire, 30/12/2026) : ce que le serveur répond, et l'écran qui montre la même chose.
import {openPedagogyTab} from './pedagogy_nav';
import {setFinanceTarget, type FinanceTarget} from './finance_nav';
import {openUnpaid} from './unpaid_nav';

export type AnswerRow = {title: string; detail: string; value: string; share?: number | null};
export type AnswerScreen = {key: string; label: string; period_order: number | null; student_id?: string | null; section?: string | null};
export type AnswerDocument = {key: string; label: string; currency: string; fee_id: string | null; period_order: number | null};
export type Lesson = {title: string; steps: string[]; screen: AnswerScreen};
export type Answer = {sentence: string; figures: AnswerRow[]; rows: AnswerRow[]; total_rows: number; notes: string[];
  screen: AnswerScreen | null; understood: boolean; proposed: string[]; lesson?: boolean; documents?: AnswerDocument[]; goes_on?: boolean; kept?: boolean /* from the copies of the device */};

/** The names of buttons written « … » in a step. */
export const quoted = (step: string) => Array.from(step.matchAll(/«\s*([^»]+?)\s*»/g), m => m[1].replace(/\s+/g, ' '));

/** « Ouvrez « Finances » » : the cashier's menu says « Centre financier ». A lesson speaks with the names of the person's own menu. */
export type MenuItem = {key: string; label: string};
export function inMyWords(steps: string[], screen: AnswerScreen, menu: MenuItem[]): string[] {
  const mine = menu.find(m => m.key === moduleOf(screen.key))?.label;
  return steps.map((s, i) => (i === 0 && mine ? s.replace(/«\s*[^»]+?\s*»/, `« ${mine} »`) : s).replace(/«\s*/g, '«\u00a0').replace(/\s*»/g, '\u00a0»'));
}

// Lessons already followed: a mark for the person, on this device only.
const learnedKey = (person: string) => `edusync.lessons.${person}`;
export function learned(person: string): string[] {
  try { const v = JSON.parse(localStorage.getItem(learnedKey(person)) ?? '[]'); return Array.isArray(v) ? v : []; } catch { return []; }
}
export function markLearned(person: string, title: string) {
  try { localStorage.setItem(learnedKey(person), JSON.stringify([...new Set([...learned(person), title])])); } catch { /* optional browser storage */ }
}

const FINANCE: Record<string, FinanceTarget> = {RECOVERY: 'recovery', CASH: 'cash', CHECKOUT: 'checkout', REPORTS: 'reports', CONTROLS: 'controls', PRODUCTS: 'products', IMPORT: 'import'};
const PEDAGOGY: Record<string, string> = {ATTENDANCE: 'attendance', FOLLOW: 'follow', MINE: 'mine', BULLETINS: 'bulletins', HONOURS: 'honours', CALENDAR: 'calendar', PROGRAMMES: 'programmes',
  TEACHERS: 'teachers', CONDUCT: 'conduct', LINKS: 'links'};
const MODULES = ['students', 'headcounts', 'personnel', 'settings', 'access', 'communications', 'documents', 'stewardship', 'supervision', 'sync', 'subscription', 'parents'];
const moduleOf = (key: string) => key === 'UNPAID' || FINANCE[key] ? 'finance' : PEDAGOGY[key] ? 'pedagogy' : key === 'STUDENT' ? 'students' : MODULES.find(m => m === key.toLowerCase());

/** The module to open, once the screen inside it has been asked for. */
export function openAnswerScreen(screen: AnswerScreen, go: (module: string) => void) {
  if (screen.key === 'UNPAID') openUnpaid({periodOrder: screen.period_order});
  else if (FINANCE[screen.key]) setFinanceTarget(FINANCE[screen.key]);
  else if (PEDAGOGY[screen.key]) openPedagogyTab(PEDAGOGY[screen.key]);
  else if (screen.key === 'STUDENT' && screen.student_id) {
    try { sessionStorage.setItem('edusync.students.open', screen.student_id); } catch { /* optional browser storage */ }
    window.dispatchEvent(new CustomEvent('edusync:student-open'));      // the pupils' page may already be open
  }
  else if (screen.key === 'SETTINGS' && screen.section) {
    try { sessionStorage.setItem('edusync.settings.open', screen.section); } catch { /* optional browser storage */ }
    window.dispatchEvent(new CustomEvent('edusync:settings-open'));      // the settings may already be open
  }
  go(moduleOf(screen.key)!);
}
export const canOpenAnswerScreen = (screen: Answer['screen'], modules: string[]) => !!screen && modules.includes(moduleOf(screen.key) ?? '');
