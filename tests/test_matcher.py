"""Each test is one real-world situation the reconciliation must handle correctly."""

import pandas as pd
import pytest

from recon import config
from recon.matcher import reconcile


def schedule(*rows):
    return pd.DataFrame(
        [{"loan_id": lid, "borrower": f"Borrower {lid}", "due_date": d,
          "amount_due": amt, "payment_ref": f"CMI-{lid}-202611"} for lid, d, amt in rows]
    )


def bank(*rows):
    return pd.DataFrame(
        [{"txn_id": f"T{i}", "post_date": d, "amount": amt, "description": desc}
         for i, (d, amt, desc) in enumerate(rows, start=1)]
    )


def status(result, loan_id):
    return result.loans.set_index("loan_id").loc[loan_id, "status"]


def bank_status(result, txn_id):
    return result.bank.set_index("txn_id").loc[txn_id, "status"]


def test_exact_match():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-02", 5000.00, "EFT CMI-L1-202611")))
    assert status(r, "L1") == "MATCHED"
    assert r.controls["balanced"]


def test_rounding_within_tolerance_still_matches():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-01", 5000.01, "EFT CMI-L1-202611")))
    assert status(r, "L1") == "MATCHED"


def test_partial_payment_is_flagged_with_shortfall():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-01", 3000.00, "EFT CMI-L1-202611")))
    row = r.loans.iloc[0]
    assert row["status"] == "PARTIAL"
    assert row["variance"] == -2000.00


def test_overpayment_is_flagged():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-01", 5500.00, "EFT CMI-L1-202611")))
    assert status(r, "L1") == "OVERPAYMENT"


def test_duplicate_payment_applies_once_and_holds_the_second():
    r = reconcile(schedule(("L1", "2026-11-01",5000.00)),
                  bank(("2026-11-01", 5000.00, "EFT CMI-L1-202611"),
                       ("2026-11-02", 5000.00, "EFT CMI-L1-202611")))
    assert status(r, "L1") == "MATCHED"
    assert r.loans.iloc[0]["amount_received"] == 5000.00
    assert bank_status(r, "T2") == "DUPLICATE_RECEIPT"
    assert r.controls["balanced"]


def test_split_payment_that_adds_up_is_matched():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-01", 2000.00, "EFT CMI-L1-202611"),
                       ("2026-11-02", 3000.00, "EFT CMI-L1-202611")))
    assert status(r, "L1") == "MATCHED"


def test_nsf_return_reverses_the_payment():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-01", 5000.00, "PAD CMI-L1-202611"),
                       ("2026-11-04", -5000.00, "NSF RETURN CMI-L1-202611")))
    row = r.loans.iloc[0]
    assert row["status"] == "NSF_RETURNED"
    assert row["amount_received"] == 0.00
    assert r.controls["balanced"]


def test_late_payment_needs_review_not_auto_match():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-20", 5000.00, "CHQ CMI-L1-202611")))
    assert status(r, "L1") == "MATCHED_REVIEW"


@pytest.mark.parametrize("days_off, expected", [
    (config.DATE_WINDOW_DAYS, "MATCHED"),             # last day of the window, after due date
    (-config.DATE_WINDOW_DAYS, "MATCHED"),            # last day of the window, before due date
    (config.DATE_WINDOW_DAYS + 1, "MATCHED_REVIEW"),  # one day past the window
])
def test_payment_on_last_day_of_date_window_still_matches(days_off, expected):
    due = pd.Timestamp("2026-11-10")
    posted = (due + pd.Timedelta(days=days_off)).strftime("%Y-%m-%d")
    r = reconcile(schedule(("L1", "2026-11-10", 5000.00)),
                  bank((posted, 5000.00, "EFT CMI-L1-202611")))
    assert status(r, "L1") == expected
    assert r.controls["balanced"]


def test_no_reference_unique_fit_needs_review():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-01", 5000.00, "E-TRANSFER SMITH")))
    assert status(r, "L1") == "MATCHED_REVIEW"


def test_no_reference_ambiguous_is_never_guessed():
    # Two loans owe the same amount and one deposit has no reference: the tool must not pick one.
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00), ("L2", "2026-11-01", 5000.00)),
                  bank(("2026-11-01", 5000.00, "E-TRANSFER")))
    assert status(r, "L1") == "MISSED"
    assert status(r, "L2") == "MISSED"
    assert bank_status(r, "T1") == "UNIDENTIFIED_RECEIPT"
    assert any(a["decision"] == "NOT_MATCHED" for a in r.audit)


def test_missed_payment():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00), ("L2", "2026-11-01", 4000.00)),
                  bank(("2026-11-01", 4000.00, "EFT CMI-L2-202611")))
    assert status(r, "L1") == "MISSED"


def test_unknown_money_and_fees_are_held_not_lost():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00)),
                  bank(("2026-11-01", 5000.00, "EFT CMI-L1-202611"),
                       ("2026-11-03", 999.00, "WIRE UNKNOWN"),
                       ("2026-11-30", -45.00, "SERVICE FEE")))
    assert bank_status(r, "T2") == "UNIDENTIFIED_RECEIPT"
    assert bank_status(r, "T3") == "UNLINKED_DEBIT"
    assert r.controls["balanced"]


def test_every_decision_is_logged():
    r = reconcile(schedule(("L1", "2026-11-01", 5000.00), ("L2", "2026-11-01", 100.00)),
                  bank(("2026-11-01", 5000.00, "EFT CMI-L1-202611")))
    logged = {a["loan_id"] for a in r.audit}
    assert {"L1", "L2"} <= logged
    assert all(a["rule"] and a["reason"] for a in r.audit)


def test_missing_column_stops_the_run():
    bad = bank(("2026-11-01", 5000.00, "x")).drop(columns=["description"])
    with pytest.raises(ValueError, match="missing required columns"):
        reconcile(schedule(("L1", "2026-11-01", 5000.00)), bad)


def test_repeated_reference_in_schedule_stops_the_run():
    s = schedule(("L1", "2026-11-01", 5000.00), ("L1", "2026-11-01", 5000.00))
    with pytest.raises(ValueError, match="repeated payment references"):
        reconcile(s, bank(("2026-11-01", 5000.00, "x")))


def test_full_sample_cycle_balances(tmp_path):
    from generate_data import build
    build(tmp_path)
    r = reconcile(pd.read_csv(tmp_path / "loan_schedule.csv"), pd.read_csv(tmp_path / "bank_statement.csv"))
    assert r.controls["balanced"]
    manual = pd.read_csv(tmp_path / "manual_recon.csv").set_index("loan_id")["manual_status"]
    tool = r.loans.set_index("loan_id")["status"]
    # Exactly one disagreement: the human error planted in the manual reconciliation.
    assert (tool != manual).sum() == 1
