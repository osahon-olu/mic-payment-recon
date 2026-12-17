"""Settings the business can change without touching the matching logic.

Every value here is printed in the audit log for each run, so a reviewer
can always see which settings produced a given result.
"""

# A payment can post this many days before or after its due date and still match.
DATE_WINDOW_DAYS = 5

# Differences at or below this amount (in dollars) are treated as rounding, not exceptions.
AMOUNT_TOLERANCE = 0.01

# Required columns. The run stops if an input file is missing any of them.
SCHEDULE_COLUMNS = ["loan_id", "borrower", "due_date", "amount_due", "payment_ref"]
BANK_COLUMNS = ["txn_id", "post_date", "amount", "description"]

# Loan-level statuses that need a person to look at them.
EXCEPTION_STATUSES = {
    "PARTIAL",
    "OVERPAYMENT",
    "NSF_RETURNED",
    "MISSED",
    "MATCHED_REVIEW",
}

# Bank-level statuses that need a person to look at them.
BANK_EXCEPTION_STATUSES = {
    "DUPLICATE_RECEIPT",
    "UNIDENTIFIED_RECEIPT",
    "UNLINKED_DEBIT",
}

# Statuses that go to the collections queue.
COLLECTIONS_STATUSES = {"PARTIAL", "NSF_RETURNED", "MISSED"}
