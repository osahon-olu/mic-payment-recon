# Project instructions for Claude Code

This is a mortgage payment reconciliation tool for a mortgage investment corporation.

## Rules
- Use synthetic data only. Never add real borrower, loan or bank data to this repository.
- Every matching decision must write an audit entry with a rule ID and a plain-English reason.
- When the tool is not sure, it must not guess: send the item to a person (MATCHED_REVIEW or an exception status).
- The balancing control (`control_totals`) must always pass on the sample data.
- Nothing in this tool sends messages to borrowers. Collections notes stay PENDING APPROVAL.
- Write for non-technical readers: reasons, report labels and docs in plain English.

## Before finishing any change
1. `python -m pytest` must pass.
2. `python generate_data.py && python run_recon.py --parallel-run` must show BALANCED.
3. Add a test for any new rule or situation.
4. Update README.md and RUNBOOK.md if behaviour or settings changed.
