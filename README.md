# Mortgage Payment Reconciliation

**Built by Osahon Oluwole with Claude Code** · Python · runs locally · uses made-up data only

Every month, a mortgage investment corporation (MIC) has to prove that each borrower payment it expected actually arrived in the trust account. It also has to find what went wrong: short payments, bounced payments, duplicates and money nobody can identify. Most teams do this by hand, with a loan-system export on one screen and a bank statement on the other.

This tool does the matching, shows a person only the items that need judgment, drafts the collections follow-ups and proves that every dollar is accounted for. Each step leaves an audit trail.

![Sample run](docs/sample_run.png)

---

## The problem

| Manual process today | With this tool |
|---|---|
| Tick off each payment against the bank statement line by line | 75% of loans clear automatically on the sample cycle (45 of 60) |
| Exceptions found late, often by the borrower | Partial, NSF, missed, duplicate and unidentified items listed on the day of the run |
| Collections notes written one by one | Drafts created for every collections item, **held for human approval** |
| Hard to prove to an auditor how a match was made | Every decision logged with the rule and the reason |
| Errors slip through (a partial payment ticked as paid) | Parallel run against the manual reconciliation catches the difference |

On the sample data, the parallel run found a real-style human error: loan L1060 was marked paid in full by hand, but only $6,951.73 of $9,268.98 had arrived.

## What it does

1. **Checks the inputs** and stops if columns are missing, references repeat or transaction IDs repeat. Bad data fails loudly. It is never reconciled quietly.
2. **Matches payments** with ten rules applied in a fixed order (see `recon/matcher.py`):

   | Rule | Situation | Result |
   |---|---|---|
   | R1 | Reference, amount and date agree (including split payments that add up) | MATCHED |
   | R2 | Less money than due | PARTIAL |
   | R3 | More money than due | OVERPAYMENT |
   | R4 | Same payment received twice | First applied, second held as DUPLICATE_RECEIPT |
   | R5 | Right reference and amount, but posted outside the date window | MATCHED_REVIEW |
   | R6 | Payment returned by the bank | NSF_RETURNED |
   | R7 | No reference, but exactly one loan fits on amount and date | MATCHED_REVIEW |
   | R8 | Nothing received | MISSED |
   | R9 | Money received that fits no loan | UNIDENTIFIED_RECEIPT |
   | R10 | Bank debit linked to no loan | UNLINKED_DEBIT |

   If a deposit with no reference could belong to more than one loan, **the tool does not guess**. It leaves the deposit for a person to decide and logs why.
3. **Proves the totals.** Net bank movement must equal money applied to loans plus held duplicates, unidentified receipts and unlinked debits. If the difference isn't zero, the report says **NOT BALANCED: do not post**, and the run returns an error code.
4. **Builds the collections queue.** Missed, partial and NSF items get a draft note. With `--ai-drafts` and an API key, Claude rewrites each note in a clearer tone, keeping every amount and date, and the template version stays alongside for checking. Every note is marked `PENDING APPROVAL`, and nothing is ever sent.
5. **Writes one Excel workbook** for the reviewer: Summary, Loan Exceptions, Bank Exceptions, Collections Queue, Parallel Run, All Loans, All Bank Lines and Audit Log. It also writes a separate audit CSV.

## Controls built in

- **Audit trail:** each decision records the run ID, time, user, rule, loan, transactions and reason.
- **Proof of inputs:** the SHA-256 fingerprint of each input file is printed on the Summary, so anyone can confirm which data produced the result.
- **Balancing control:** the run fails if any dollar is unexplained.
- **Human checkpoints:** anything uncertain (review matches, duplicates, unidentified money, all borrower communication) goes to a person.
- **Read-only inputs:** the tool never changes the source files.
- **Parallel run:** run the tool alongside the manual process until the two agree cycle after cycle. Only then retire the manual step.
- **Manual fallback:** if the tool is unavailable, the existing manual reconciliation still works. Nothing upstream depends on this tool.
- **Settings in one place:** the date window and rounding tolerance live in `recon/config.py` and are printed in every report.

## Try it

You need Python 3.10 or newer.

```bash
pip install -r requirements.txt
python generate_data.py          # creates one month of made-up data in data/
python run_recon.py --parallel-run
python -m pytest                 # 19 tests, one per real-world situation
```

The report appears in `output/`. A finished example is in [`docs/sample_report.xlsx`](docs/sample_report.xlsx), and a one-page summary is in [`EXEC_SUMMARY.md`](EXEC_SUMMARY.md).

## Tested situations

`tests/test_matcher.py` covers exact matches, rounding, partial payments, overpayments, duplicates, split payments, NSF returns, late payments, payments on the last day of the date window (and one day past it), deposits with no reference (both the clear case and the ambiguous one), missed payments, unknown money and fees, the audit log, missing columns, repeated references and a full sample month that must balance.

## Connecting it to real systems (next steps)

| Today (demo) | In production |
|---|---|
| CSV exported from the loan system | Scheduled export or API pull from the loan management system |
| CSV bank statement | Bank's daily BAI2 or CSV file dropped to a secure SharePoint folder |
| Excel report in `output/` | Report saved to SharePoint, with a summary posted to the Finance Teams channel |
| Collections drafts in Excel | Drafts pushed to the CRM as tasks for the collections team to approve |
| Run by hand | Run on a schedule each business day, with access limited to Finance |

Before any live data touches it: run on historical months, run in parallel for at least two full cycles, and get sign-off from Accounting and the COO on the rules and the review thresholds.

## Project layout

```
recon/config.py        settings the business can change
recon/matcher.py       the ten matching rules and the balancing control
recon/collections.py   collections drafts (template, optional Claude)
recon/report.py        Excel workbook
run_recon.py           command-line entry point, parallel run, audit file
generate_data.py       synthetic data generator
tests/                 automated tests
RUNBOOK.md             how to operate it and what to do if it fails
```

## Data and privacy

All names, loans, amounts and transactions are generated by `generate_data.py`. No real borrower, lender or bank data is used. In production, borrower data would stay inside the company's Microsoft 365 environment. The optional AI step sends only business name, amounts, dates and reference, and is off by default.
