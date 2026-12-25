// Pédagogie ouverte directement sur une tâche (« Appel », « Cotes »…) depuis la barre du bas ou le menu (propriétaire, 25/12/2026).
export const PEDAGOGY_TAB_KEY = 'edusync.pedagogy.tab';
const OPEN = 'edusync:pedagogy-open', SHOWN = 'edusync:pedagogy-shown';
export type DailyTask = {key: 'call' | 'grades' | 'payments' | 'conduct' | 'bulletins'; label: string; in_bar: boolean; target?: string};
export const TASK_ICON: Record<DailyTask['key'], string> = {call: 'users', grades: 'doc', payments: 'finance', conduct: 'shield', bulletins: 'folder'};

/** The Pédagogie tab of a task: a teacher types his marks, a direction follows them. */
export function tabOf(key: DailyTask['key'], has: (c: string) => boolean): string | null {
  return key === 'call' ? 'attendance' : key === 'grades' ? (has('pedagogy.teaching.own.read') ? 'mine' : 'follow') : key === 'payments' ? null : key;
}
export function openPedagogyTab(tab: string) {
  try { sessionStorage.setItem(PEDAGOGY_TAB_KEY, tab); } catch { /* private mode */ }
  window.dispatchEvent(new CustomEvent(OPEN, {detail: tab}));
}
export const tellPedagogyTab = (tab: string) => { window.dispatchEvent(new CustomEvent(SHOWN, {detail: tab})); };
function listen(name: string, run: (tab: string) => void) {
  const on = (e: Event) => run((e as CustomEvent<string>).detail);
  window.addEventListener(name, on); return () => window.removeEventListener(name, on);
}
export const onOpenPedagogyTab = (run: (tab: string) => void) => listen(OPEN, run);
export const onPedagogyTab = (run: (tab: string) => void) => listen(SHOWN, run);
