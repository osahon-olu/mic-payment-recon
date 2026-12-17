# Runbook: Mortgage Payment Reconciliation

A plain-English guide for whoever runs or supports this tool. It is written so the tool never depends on one person.

## At a glance

| | |
|---|---|
| **What it does** | Matches expected mortgage payments to the trust account bank statement, flags exceptions, drafts collections notes and proves every dollar is accounted for |
| **Business owner** | Controller / Accounting lead (approves rules and signs off each cycle) |
| **Technical owner** | Operations Manager, AI and Automation |
| **Runs** | Monthly per payment cycle (can run daily) |
| **Takes** | Under a minute to run, plus reviewer time on exceptions only |
| **Inputs** | Loan schedule export, bank statement export |
| **Outputs** | Excel workbook and audit CSV in `output/` |

## How to run it

1. Export this cycle's payment schedule from the loan system as CSV with the columns `loan_id, borrower, due_date, amount_due, payment_ref`.
2. Export the trust account bank statement as CSV with the columns `txn_id, post_date, amount, description`.
3. Run:
   ```
   python run_recon.py --schedule <schedule.csv> --bank <statement.csv> --cycle 2026-12
   ```
4. Open the workbook in `output/`. Start on the **Summary** tab.

## How to check it is working

Check these every time, before anything is posted:

1. **Summary says BALANCED and the difference is 0.00.** If not, stop (see below).
2. **Loan and bank counts match the source files.** The number of loans should equal the rows in the schedule export.
3. **Input fingerprints are recorded.** Save the workbook with the cycle's working papers.
4. **Exceptions look reasonable.** A sudden jump (say, 15 missed payments when it's usually 3) usually means a bad export, not 15 borrowers defaulting.

Health check for the tool itself: `python -m pytest` should show all tests passing. Run it after any change to the code or settings.

## Reviewing the results

| Status | What the reviewer does |
|---|---|
| MATCHED | Nothing. Spot-check a sample each cycle. |
| MATCHED_REVIEW | Confirm the deposit belongs to this loan and cycle, then post. |
| PARTIAL / MISSED / NSF_RETURNED | Approve or edit the draft in Collections Queue, then hand off to Collections. |
| OVERPAYMENT | Confirm with the borrower: apply to principal, next payment, or refund. |
| DUPLICATE_RECEIPT | Hold. Confirm with the borrower and refund or apply as instructed. |
| UNIDENTIFIED_RECEIPT | Hold in suspense. Identify the payer before posting. |
| UNLINKED_DEBIT | Investigate (usually a bank fee or a returned item without a reference). |

Record your name in `approved_by` for each collections note you approve.

## What to do if it fails

| What you see | Likely cause | What to do |
|---|---|---|
| `STOPPED: ... missing required columns` | Export format changed | Re-export with the right columns, or update the column names in `recon/config.py` (technical owner) |
| `STOPPED: ... repeated payment references` | Duplicate rows in the loan export | Fix the export at the source; do not delete rows by hand |
| `NOT BALANCED` | Corrupt or partial file, or a code fault | Do not post. Re-export both files and re-run. If it still fails, use the manual process and contact the technical owner |
| Far more exceptions than usual | Wrong cycle, wrong account, or bad export | Check the dates and account on both files |
| Tool will not start | Python or package issue | `pip install -r requirements.txt`; if still failing, use the manual process |

**Manual fallback:** the manual reconciliation process stays documented and usable. If the tool is down, Finance reconciles by hand for that cycle. No other process depends on this tool.

## Changing the rules

- The date window and rounding tolerance live in `recon/config.py`. Changes need the business owner's approval.
- After any change: run `python -m pytest`, then re-run a past cycle and compare it to the previous result.
- Every report prints the settings used, so past results can always be explained.

## Access and data

- Inputs and outputs contain borrower data. Keep them in the Finance-restricted SharePoint location only.
- AI drafting is off by default. If turned on, only business name, amounts, dates and payment reference are sent.
- Keep each cycle's workbook and audit CSV with the month-end working papers.
