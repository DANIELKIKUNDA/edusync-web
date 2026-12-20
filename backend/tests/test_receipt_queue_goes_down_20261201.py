"""La file des reçus diminue quand on imprime (propriétaire, 01/12/2026)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
read = lambda rel: (ROOT / rel).read_text(encoding="utf-8")


def test_browser_print_reports_the_receipt_as_sent_without_ever_printing_twice():
    src = read("frontend/src/platform/receipt_print.ts")
    assert "export function browserReceiptPrint(blob: Blob, onError: () => void, onSent?: () => void)" in src
    assert "try { onSent?.(); } catch" in src and "browserReceiptPrint(await prepareReceiptPdf(loadPdf, format), onBrowserError, onBrowserSent)" in src


def test_queue_and_cash_desk_mark_browser_prints_as_sent():
    assert "()=>void sent());" in read("frontend/src/receipt_queue.tsx")
    assert "ids?()=>{void registerReceiptSubmission(token,ids,'')}:undefined" in read("frontend/src/finance.tsx")


def test_server_opens_the_sent_tab_and_clears_previous_days_to_sent_only():
    src = read("backend/src/edusync/modules/finance_checkout/api/router.py")
    assert "pattern='^(PENDING|SUBMITTED|PRINTED|FAILED|ALL)$'" in src
    queue = read("backend/src/edusync/adapters/postgres_receipts.py")
    clear = queue[queue.index("def submit_previous_days"):]
    assert "SET status='SUBMITTED'" in clear and "PRINTED" not in clear and "_OWN" in clear
    assert "p.actor_user_id=CAST(:cashier AS uuid)" in queue     # rights and audit: test_receipts_20261220.py
