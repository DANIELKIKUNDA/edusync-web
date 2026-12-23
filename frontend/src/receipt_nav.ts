// « Imprimer les reçus » from the home page: opens the receipt queue, also when the finance page is not on screen yet.
const KEY = 'edusync.receipts.open', TTL_MS = 5_000;
export function openReceiptQueue() {
  try { sessionStorage.setItem(KEY, String(Date.now())); } catch {/* optional browser storage */}
  window.dispatchEvent(new Event('edusync:receipts-open'));
}
/** Read by every mount during a few seconds (the finance page may be mounted twice in a row, see unpaid_nav.ts). */
export function receiptQueueAsked(now = Date.now()): boolean {
  try { const at = Number(sessionStorage.getItem(KEY) || 0); if (at && now - at <= TTL_MS) return true; sessionStorage.removeItem(KEY); } catch {/* optional */}
  return false;
}
