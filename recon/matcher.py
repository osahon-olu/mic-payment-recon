"""Matching rules.

The rules run in a fixed order, and every decision is written to the audit
log with the rule that made it and the reason. Nothing is matched silently.

  R1  Reference + amount + date all agree           -> MATCHED
  R2  Reference agrees, less money received         -> PARTIAL
  R3  Reference agrees, more money received         -> OVERPAYMENT
  R4  Same payment received twice                   -> MATCHED + DUPLICATE_RECEIPT
  R5  Reference agrees, posted outside date window  -> MATCHED_REVIEW
  R6  Payment later returned by the bank (NSF)      -> NSF_RETURNED
  R7  No reference, but one unique amount/date fit  -> MATCHED_REVIEW
  R8  Nothing received                              -> MISSED
  R9  Money received that fits no loan              -> UNIDENTIFIED_RECEIPT
  R10 Bank debit that fits no loan                  -> UNLINKED_DEBIT
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from . import config


@dataclass
class ReconResult:
    loans: pd.DataFrame
    bank: pd.DataFrame
    audit: list[dict] = field(default_factory=list)
    controls: dict = field(default_factory=dict)


def validate(schedule: pd.DataFrame, bank: pd.DataFrame) -> None:
    """Stop the run if inputs are incomplete. Better to fail loudly than reconcile bad data."""
    for name, df, cols in (
        ("loan schedule", schedule, config.SCHEDULE_COLUMNS),
        ("bank statement", bank, config.BANK_COLUMNS),
    ):
        missing = [c for c in cols if c not in df.columns]
        if missing:
            raise ValueError(f"The {name} is missing required columns: {missing}")
        if df.empty:
            raise ValueError(f"The {name} has no rows.")
    if schedule["payment_ref"].duplicated().any():
        dupes = schedule.loc[schedule["payment_ref"].duplicated(), "payment_ref"].tolist()
        raise ValueError(f"The loan schedule has repeated payment references: {dupes}")
    if bank["txn_id"].duplicated().any():
        raise ValueError("The bank statement has repeated transaction IDs.")


def _same(a: float, b: float) -> bool:
    return abs(round(a - b, 2)) <= config.AMOUNT_TOLERANCE


def reconcile(schedule: pd.DataFrame, bank: pd.DataFrame) -> ReconResult:
    validate(schedule, bank)

    sched = schedule.copy()
    sched["due_date"] = pd.to_datetime(sched["due_date"])
    sched["amount_due"] = sched["amount_due"].astype(float).round(2)

    bk = bank.copy()
    bk["post_date"] = pd.to_datetime(bk["post_date"])
    bk["amount"] = bk["amount"].astype(float).round(2)
    bk["description"] = bk["description"].fillna("").astype(str)

    window = pd.Timedelta(days=config.DATE_WINDOW_DAYS)
    audit: list[dict] = []

    def log(rule, decision, reason, loan_id="", txn_ids=()):
        audit.append(
            {
                "rule": rule,
                "decision": decision,
                "loan_id": loan_id,
                "txn_ids": ";".join(txn_ids),
                "reason": reason,
            }
        )

    # Find which schedule reference (if any) appears in each bank description.
    refs = sched["payment_ref"].tolist()
    upper_desc = bk["description"].str.upper()
    bk["found_ref"] = [
        next((r for r in refs if r.upper() in d), None) for d in upper_desc
    ]

    loan_rows = {
        r.loan_id: {
            "loan_id": r.loan_id,
            "borrower": r.borrower,
            "payment_ref": r.payment_ref,
            "due_date": r.due_date,
            "amount_due": r.amount_due,
            "amount_received": 0.0,
            "status": None,
            "rule": "",
            "matched_txn_ids": "",
            "reason": "",
        }
        for r in sched.itertuples()
    }
    ref_to_loan = dict(zip(sched["payment_ref"], sched["loan_id"]))

    bank_rows = {
        r.txn_id: {
            "txn_id": r.txn_id,
            "post_date": r.post_date,
            "amount": r.amount,
            "description": r.description,
            "status": None,
            "linked_loan": "",
            "rule": "",
            "reason": "",
        }
        for r in bk.itertuples()
    }

    def set_loan(loan_id, status, rule, received, txns, reason):
        row = loan_rows[loan_id]
        row.update(
            status=status,
            rule=rule,
            amount_received=round(received, 2),
            matched_txn_ids=";".join(txns),
            reason=reason,
        )
        log(rule, status, reason, loan_id, txns)

    def set_bank(txn_id, status, rule, loan_id, reason):
        bank_rows[txn_id].update(status=status, rule=rule, linked_loan=loan_id, reason=reason)
        if status in config.BANK_EXCEPTION_STATUSES:
            log(rule, status, reason, loan_id, (txn_id,))

    credits = bk[bk["amount"] > 0]
    debits = bk[bk["amount"] < 0]

    # ---- Pass 1: payments that carry the loan's reference (R1-R5) ----
    for ref, group in credits[credits["found_ref"].notna()].groupby("found_ref"):
        loan_id = ref_to_loan[ref]
        loan = loan_rows[loan_id]
        due, due_date = loan["amount_due"], loan["due_date"]
        group = group.sort_values("post_date")
        txns = group["txn_id"].tolist()
        amounts = group["amount"].tolist()

        if len(group) > 1 and all(_same(a, due) for a in amounts):
            keep, extra = txns[0], txns[1:]
            set_loan(loan_id, "MATCHED", "R4", due, [keep],
                     f"Payment of ${due:,.2f} received {len(txns)} times; first one applied.")
            set_bank(keep, "MATCHED", "R4", loan_id, "Applied to loan.")
            for t in extra:
                set_bank(t, "DUPLICATE_RECEIPT", "R4", loan_id,
                         "Same payment received again. Confirm with borrower and refund or hold.")
            continue

        total = round(sum(amounts), 2)
        days_off = max(abs((d - due_date).days) for d in group["post_date"])
        split = f" across {len(txns)} deposits" if len(txns) > 1 else ""

        if _same(total, due) and days_off > config.DATE_WINDOW_DAYS:
            status, rule = "MATCHED_REVIEW", "R5"
            reason = (f"Amount and reference agree{split}, but posted {days_off} days from due date "
                      f"(window is {config.DATE_WINDOW_DAYS}). Confirm it belongs to this cycle.")
        elif _same(total, due):
            status, rule = "MATCHED", "R1"
            reason = f"Reference, amount and date agree{split}."
        elif total < due:
            status, rule = "PARTIAL", "R2"
            reason = f"Received ${total:,.2f} of ${due:,.2f}{split}; short ${due - total:,.2f}."
        else:
            status, rule = "OVERPAYMENT", "R3"
            reason = f"Received ${total:,.2f} against ${due:,.2f}{split}; over by ${total - due:,.2f}."

        set_loan(loan_id, status, rule, total, txns, reason)
        for t in txns:
            set_bank(t, "MATCHED", rule, loan_id, "Applied to loan.")

    # ---- Pass 2: returned payments (R6) ----
    is_return = debits["description"].str.upper().str.contains("NSF|RETURN", regex=True)
    for r in debits[is_return & debits["found_ref"].notna()].itertuples():
        loan_id = ref_to_loan[r.found_ref]
        loan = loan_rows[loan_id]
        if loan["status"] is None:
            continue  # nothing to reverse; falls to R10 below
        net = round(loan["amount_received"] + r.amount, 2)
        reason = (f"Payment of ${-r.amount:,.2f} returned by bank on {r.post_date:%Y-%m-%d}. "
                  f"Net received ${net:,.2f}.")
        txns = [t for t in loan["matched_txn_ids"].split(";") if t] + [r.txn_id]
        set_loan(loan_id, "NSF_RETURNED", "R6", net, txns, reason)
        set_bank(r.txn_id, "MATCHED", "R6", loan_id, "Returned payment linked to loan.")

    # ---- Pass 3: payments with no reference, matched only if there is exactly one fit (R7) ----
    open_loans = [lid for lid, row in loan_rows.items() if row["status"] is None]
    open_credits = credits[credits["found_ref"].isna()]
    fits = {}
    for lid in open_loans:
        loan = loan_rows[lid]
        cand = open_credits[
            (open_credits["amount"].sub(loan["amount_due"]).abs() <= config.AMOUNT_TOLERANCE)
            & ((open_credits["post_date"] - loan["due_date"]).abs() <= window)
        ]
        fits[lid] = cand["txn_id"].tolist()
    claimed = pd.Series([t for ts in fits.values() for t in ts]).value_counts()
    for lid, cands in fits.items():
        if len(cands) == 1 and claimed[cands[0]] == 1:
            t = cands[0]
            amt = bank_rows[t]["amount"]
            set_loan(lid, "MATCHED_REVIEW", "R7", amt, [t],
                     "No reference on deposit; matched on unique amount and date. Confirm before posting.")
            set_bank(t, "MATCHED", "R7", lid, "Matched on amount and date only.")
        elif len(cands) > 1:
            log("R7", "NOT_MATCHED", f"{len(cands)} deposits fit this loan; left for a person to decide.",
                lid, cands)
        elif len(cands) == 1:
            log("R7", "NOT_MATCHED",
                f"Deposit {cands[0]} also fits {claimed[cands[0]] - 1} other loan(s); not guessed.",
                lid, cands)

    # ---- Pass 4: what is left (R8-R10) ----
    for lid, row in loan_rows.items():
        if row["status"] is None:
            set_loan(lid, "MISSED", "R8", 0.0, [],
                     f"No payment found for ${row['amount_due']:,.2f} due {row['due_date']:%Y-%m-%d}.")
    for tid, row in bank_rows.items():
        if row["status"] is None:
            if row["amount"] > 0:
                set_bank(tid, "UNIDENTIFIED_RECEIPT", "R9", "",
                         "Deposit does not fit any scheduled payment. Identify the payer before posting.")
            else:
                set_bank(tid, "UNLINKED_DEBIT", "R10", "",
                         "Bank debit not linked to any loan. Investigate.")

    loans_df = pd.DataFrame(loan_rows.values())
    loans_df["variance"] = (loans_df["amount_received"] - loans_df["amount_due"]).round(2)
    loans_df["needs_review"] = loans_df["status"].isin(config.EXCEPTION_STATUSES)
    bank_df = pd.DataFrame(bank_rows.values())
    bank_df["needs_review"] = bank_df["status"].isin(config.BANK_EXCEPTION_STATUSES)

    controls = control_totals(loans_df, bank_df)
    return ReconResult(loans=loans_df, bank=bank_df, audit=audit, controls=controls)


def control_totals(loans: pd.DataFrame, bank: pd.DataFrame) -> dict:
    """Prove every dollar on the bank statement is accounted for exactly once."""
    bank_net = round(bank["amount"].sum(), 2)
    applied = round(loans["amount_received"].sum(), 2)
    dup = round(bank.loc[bank["status"] == "DUPLICATE_RECEIPT", "amount"].sum(), 2)
    unid = round(bank.loc[bank["status"] == "UNIDENTIFIED_RECEIPT", "amount"].sum(), 2)
    unlinked = round(bank.loc[bank["status"] == "UNLINKED_DEBIT", "amount"].sum(), 2)
    explained = round(applied + dup + unid + unlinked, 2)
    return {
        "bank_net_total": bank_net,
        "applied_to_loans": applied,
        "duplicate_receipts": dup,
        "unidentified_receipts": unid,
        "unlinked_debits": unlinked,
        "explained_total": explained,
        "difference": round(bank_net - explained, 2),
        "balanced": abs(bank_net - explained) <= config.AMOUNT_TOLERANCE,
        "scheduled_total": round(loans["amount_due"].sum(), 2),
    }
