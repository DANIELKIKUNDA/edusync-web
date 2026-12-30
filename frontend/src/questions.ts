// Moteur de questions (propriétaire, 30/12/2026) : ce que le serveur répond, et l'écran qui montre la même chose.
import {openPedagogyTab} from './pedagogy_nav';
import {setFinanceTarget} from './finance_nav';
import {openUnpaid} from './unpaid_nav';

export type AnswerRow = {title: string; detail: string; value: string};
export type ScreenKey = 'UNPAID' | 'RECOVERY' | 'CASH' | 'CHECKOUT' | 'HEADCOUNTS' | 'ATTENDANCE' | 'STUDENTS';
export type Answer = {sentence: string; figures: AnswerRow[]; rows: AnswerRow[]; total_rows: number; notes: string[];
  screen: {key: ScreenKey; label: string; period_order: number | null} | null; understood: boolean; proposed: string[]};

const MODULE: Record<ScreenKey, string> = {UNPAID: 'finance', RECOVERY: 'finance', CASH: 'finance', CHECKOUT: 'finance', HEADCOUNTS: 'headcounts', ATTENDANCE: 'pedagogy', STUDENTS: 'students'};

/** The module to open, once the screen inside it has been asked for. */
export function openAnswerScreen(screen: NonNullable<Answer['screen']>, go: (module: string) => void) {
  if (screen.key === 'UNPAID') openUnpaid({periodOrder: screen.period_order});
  else if (screen.key === 'RECOVERY') setFinanceTarget('recovery');
  else if (screen.key === 'CASH') setFinanceTarget('cash');
  else if (screen.key === 'CHECKOUT') setFinanceTarget('checkout');
  else if (screen.key === 'ATTENDANCE') openPedagogyTab('attendance');
  go(MODULE[screen.key]);
}
export const canOpenAnswerScreen = (screen: Answer['screen'], modules: string[]) => !!screen && modules.includes(MODULE[screen.key]);
