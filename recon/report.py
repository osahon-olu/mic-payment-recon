"""Write the Excel workbook the reviewer opens."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

NAVY = "1F3A5F"
HEADER = PatternFill("solid", fgColor=NAVY)
STATUS_FILL = {
    "MATCHED": "E3F1E8",
    "MATCHED_REVIEW": "FFF4D6",
    "PARTIAL": "FDE2D3",
    "OVERPAYMENT": "FFF4D6",
    "NSF_RETURNED": "F8D0D0",
    "MISSED": "F8D0D0",
    "DUPLICATE_RECEIPT": "FDE2D3",
    "UNIDENTIFIED_RECEIPT": "FDE2D3",
    "UNLINKED_DEBIT": "FDE2D3",
    "AGREE": "E3F1E8",
    "DISAGREE": "F8D0D0",
}
THIN = Border(bottom=Side(style="thin", color="D0D7DE"))
MONEY = '#,##0.00;[Red](#,##0.00)'


def _sheet(wb, title, df, money_cols=(), wrap_cols=(), status_col="status"):
    ws = wb.create_sheet(title)
    ws.append(list(df.columns))
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER
        c.alignment = Alignment(vertical="center")
    for row in df.itertuples(index=False):
        ws.append([v.to_pydatetime().date() if isinstance(v, pd.Timestamp) else v for v in row])
    cols = list(df.columns)
    for i, col in enumerate(cols, start=1):
        letter = get_column_letter(i)
        width = max(len(str(col)), *(len(str(v)) for v in df[col].head(200))) if len(df) else len(col)
        ws.column_dimensions[letter].width = min(max(width + 2, 10), 70)
        for cell in ws[letter][1:]:
            cell.border = THIN
            if col in money_cols:
                cell.number_format = MONEY
            if col in wrap_cols:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            if "date" in col:
                cell.number_format = "yyyy-mm-dd"
    if status_col in cols:
        si = cols.index(status_col) + 1
        for r in range(2, ws.max_row + 1):
            cell = ws.cell(r, si)
            fill = STATUS_FILL.get(str(cell.value))
            if fill:
                cell.fill = PatternFill("solid", fgColor=fill)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def write(path: Path, result, queue: pd.DataFrame, run_info: dict, parallel: pd.DataFrame | None):
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    loans, bank, ctl = result.loans, result.bank, result.controls

    ws["A1"] = "Mortgage Payment Reconciliation"
    ws["A1"].font = Font(bold=True, size=16, color=NAVY)
    ws["A2"] = f"Cycle: {run_info['cycle']}   |   Run ID: {run_info['run_id']}   |   Run at: {run_info['run_at']}"
    ws["A2"].font = Font(italic=True, color="555555")

    r = 4
    ws.cell(r, 1, "Control check").font = Font(bold=True, size=12, color=NAVY)
    r += 1
    for label, key in [
        ("Net movement on bank statement", "bank_net_total"),
        ("Applied to loans", "applied_to_loans"),
        ("Duplicate receipts (held)", "duplicate_receipts"),
        ("Unidentified receipts (held)", "unidentified_receipts"),
        ("Unlinked bank debits", "unlinked_debits"),
        ("Difference (must be zero)", "difference"),
    ]:
        ws.cell(r, 1, label)
        c = ws.cell(r, 2, ctl[key])
        c.number_format = MONEY
        r += 1
    ok = ws.cell(r, 1, "BALANCED: every dollar accounted for" if ctl["balanced"]
                 else "NOT BALANCED: do not post, investigate first")
    ok.font = Font(bold=True, color="1A6B3C" if ctl["balanced"] else "B22222")
    r += 2

    ws.cell(r, 1, "Loans by status").font = Font(bold=True, size=12, color=NAVY)
    r += 1
    for i, h in enumerate(["Status", "Loans", "Amount due", "Received"], start=1):
        ws.cell(r, i, h).font = Font(bold=True, color="555555")
    r += 1
    counts = loans.groupby("status").agg(loans=("loan_id", "count"), due=("amount_due", "sum"),
                                         received=("amount_received", "sum"))
    for status, row in counts.sort_values("loans", ascending=False).iterrows():
        ws.cell(r, 1, status).fill = PatternFill("solid", fgColor=STATUS_FILL.get(status, "FFFFFF"))
        ws.cell(r, 2, int(row["loans"]))
        ws.cell(r, 3, row["due"]).number_format = MONEY
        ws.cell(r, 4, row["received"]).number_format = MONEY
        r += 1
    auto = int((loans["status"] == "MATCHED").sum())
    r += 1
    ws.cell(r, 1, f"{auto} of {len(loans)} loans cleared automatically. "
                  f"{int(loans['needs_review'].sum())} loan items and "
                  f"{int(bank['needs_review'].sum())} bank items need a person.").font = Font(bold=True)
    r += 1
    if parallel is not None:
        agree = int((parallel["result"] == "AGREE").sum())
        ws.cell(r, 1, f"Parallel run: tool agreed with manual reconciliation on {agree} of "
                      f"{len(parallel)} loans. See 'Parallel Run' tab for differences.").font = Font(bold=True)
        r += 1

    r += 1
    ws.cell(r, 1, "Input files (SHA-256 fingerprints, to prove which data was used)").font = Font(bold=True, color=NAVY)
    r += 1
    for name, h in run_info["input_hashes"].items():
        ws.cell(r, 1, name)
        ws.cell(r, 2, h).font = Font(name="Consolas", size=9)
        r += 1
    ws.cell(r, 1, "Settings")
    ws.cell(r, 2, run_info["settings"])
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 16
    ws.column_dimensions["D"].width = 16
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    exc = loans[loans["needs_review"]].sort_values(["status", "loan_id"])
    _sheet(wb, "Loan Exceptions",
           exc[["loan_id", "borrower", "status", "amount_due", "amount_received", "variance",
                "due_date", "matched_txn_ids", "rule", "reason"]],
           money_cols={"amount_due", "amount_received", "variance"}, wrap_cols={"reason"})
    bexc = bank[bank["needs_review"]]
    _sheet(wb, "Bank Exceptions",
           bexc[["txn_id", "post_date", "amount", "description", "status", "linked_loan", "rule", "reason"]],
           money_cols={"amount"}, wrap_cols={"reason"})
    if not queue.empty:
        _sheet(wb, "Collections Queue", queue, money_cols={"amount_due", "amount_received"},
               wrap_cols={"draft_note"})
    if parallel is not None:
        _sheet(wb, "Parallel Run", parallel, status_col="result")
    _sheet(wb, "All Loans",
           loans[["loan_id", "borrower", "payment_ref", "due_date", "amount_due", "amount_received",
                  "variance", "status", "rule", "matched_txn_ids", "reason"]],
           money_cols={"amount_due", "amount_received", "variance"})
    _sheet(wb, "All Bank Lines",
           bank[["txn_id", "post_date", "amount", "description", "status", "linked_loan", "rule"]],
           money_cols={"amount"})
    _sheet(wb, "Audit Log", pd.DataFrame(result.audit), wrap_cols={"reason"}, status_col="decision")
    wb.save(path)
