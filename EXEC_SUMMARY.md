# One-page summary: Mortgage Payment Reconciliation

**Osahon Oluwole** · Prepared for CMI · December 2026

## The problem
Each month, Finance checks every expected borrower payment against the trust account by hand. That's slow, exceptions surface late, and it's hard to show an auditor how each match was made. Human errors, like ticking a partial payment as paid, can reach investor reporting.

## What I built
A working tool, built with Claude Code, that:
- **Matches payments automatically** using ten clear rules, and refuses to guess when a deposit could belong to more than one loan
- **Sends only exceptions to a person:** partial, missed, bounced (NSF), duplicate, overpaid and unidentified items
- **Proves every dollar is accounted for** with a balancing control that blocks posting if anything is unexplained
- **Drafts collections follow-ups**, held for human approval (optionally polished by Claude)
- **Records every decision** in an audit log, along with fingerprints of the input files

## Results on a sample month (60 loans, 66 bank lines, synthetic data)
| | |
|---|---|
| Loans cleared with no human touch | **45 of 60 (75%)** |
| Items routed to a reviewer, each with a reason | 15 loan items, 5 bank items |
| Balancing control | **Balanced to $0.00** |
| Parallel run against the manual reconciliation | Agreed on 59 of 60. **The one difference was a human error the tool caught:** a $2,317 shortfall marked as paid |
| Automated tests | 19 passing, one per real-world situation |

## How I would take it live at CMI
1. **Week 1:** Map the current reconciliation with Accounting; confirm rules and review thresholds with the COO.
2. **Weeks 2–3:** Connect to the loan system export and the bank file; run on 3+ historical months.
3. **Weeks 4–8:** Run in parallel with the manual process for two full cycles. Retire the manual step only after sign-off.
4. **Hand over:** a plain-English runbook (owner, health checks, what to do if it fails), Finance-only access, and the manual process kept as a fallback.

## Why it matters
Quick wins like this free Finance time for review and judgment, and the same pattern applies to investor distributions, payables and lender reporting.

**Code, tests and documentation:** see the repository README and RUNBOOK.
