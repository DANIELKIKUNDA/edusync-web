/** The school's own currency (owner 2026-12-15: a school billed in dollars opens its money screens in USD, not FC).
 * Given by the server at login (the currency of the school's tuition) and set by the school app before its screens render. */
export type Currency = 'CDF' | 'USD';
let current: Currency = 'CDF';
export function setSchoolCurrency(c?: string | null) { current = c === 'USD' ? 'USD' : 'CDF'; }
export function schoolCurrency(): Currency { return current; }
