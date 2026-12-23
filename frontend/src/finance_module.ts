// Modules à la carte (owner, 2026-12-23): a school may have EduSync without the finance. The server takes the money rights
// away; the screens read this flag (from /access/me) to stop speaking of fees where they do so without a right of their own.
let on = true;                                   // a server that does not say so has the finance
export function setFinanceModule(active: boolean | undefined): void { on = active !== false; }
export function hasFinance(): boolean { return on; }
