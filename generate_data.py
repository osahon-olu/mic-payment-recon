"""Create realistic but entirely made-up data for one monthly payment cycle.

No real borrower, loan or bank data is used anywhere in this project.

Writes three files to data/:
  loan_schedule.csv   what the loan system says is due this month
  bank_statement.csv  what actually arrived in (or left) the trust account
  manual_recon.csv    a reconciliation done the old way, by hand, used for the parallel run
"""

import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

SEED = 2026
CYCLE = date(2026, 11, 1)
N_LOANS = 60

FIRST = ["Amara", "Liam", "Priya", "Noah", "Chen", "Sofia", "Kwame", "Olivia", "Raj", "Emma",
         "Tunde", "Mia", "Diego", "Ava", "Hassan", "Chloe", "Marco", "Zara", "Ethan", "Leila"]
LAST = ["Holdings Ltd", "Properties Inc", "Developments", "Realty Corp", "Investments",
        "Capital Ltd", "Homes Inc", "Ventures"]


def build(out_dir: Path = Path("data")) -> None:
    rng = random.Random(SEED)
    out_dir.mkdir(exist_ok=True)

    loans = []
    for i in range(N_LOANS):
        lid = f"L{1001 + i}"
        due = CYCLE + timedelta(days=rng.choice([0, 0, 0, 14]))
        amount = round(rng.uniform(1800, 14500), 2)
        loans.append({
            "loan_id": lid,
            "borrower": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            "due_date": due.isoformat(),
            "amount_due": amount,
            "payment_ref": f"CMI-{lid}-202611",
        })

    ids = [l["loan_id"] for l in loans]
    pick = rng.sample(ids, 20)
    scenario = {
        "partial": pick[0:3],
        "overpay": pick[3:5],
        "duplicate": pick[5:7],
        "nsf": pick[7:10],
        "missed": pick[10:13],
        "no_ref": pick[13:16],
        "late": pick[16:17],
        "split": pick[17:18],
    }
    kind = {lid: k for k, v in scenario.items() for lid in v}

    txns, manual = [], []
    n = 0

    def add(d, amt, desc):
        nonlocal n
        n += 1
        txns.append({"txn_id": f"T{50000 + n}", "post_date": d.isoformat(),
                     "amount": round(amt, 2), "description": desc})

    for l in loans:
        lid, ref, amt = l["loan_id"], l["payment_ref"], l["amount_due"]
        due = date.fromisoformat(l["due_date"])
        on_time = due + timedelta(days=rng.choice([-1, 0, 0, 1, 2]))
        k = kind.get(lid, "normal")
        expected = {
            "normal": "MATCHED", "partial": "PARTIAL", "overpay": "OVERPAYMENT",
            "duplicate": "MATCHED", "nsf": "NSF_RETURNED", "missed": "MISSED",
            "no_ref": "MATCHED_REVIEW", "late": "MATCHED_REVIEW", "split": "MATCHED",
        }[k]

        if k == "normal":
            add(on_time, amt, f"EFT CREDIT {ref}")
        elif k == "partial":
            add(on_time, amt * rng.choice([0.5, 0.6, 0.75]), f"EFT CREDIT {ref}")
        elif k == "overpay":
            add(on_time, amt + rng.choice([250, 500, 1000]), f"EFT CREDIT {ref}")
        elif k == "duplicate":
            add(on_time, amt, f"EFT CREDIT {ref}")
            add(on_time + timedelta(days=1), amt, f"EFT CREDIT {ref}")
        elif k == "nsf":
            add(on_time, amt, f"PAD CREDIT {ref}")
            add(on_time + timedelta(days=3), -amt, f"NSF RETURN {ref}")
        elif k == "no_ref":
            add(on_time, amt, f"E-TRANSFER {l['borrower'].split()[0].upper()}")
        elif k == "late":
            add(due + timedelta(days=11), amt, f"CHQ DEP {ref}")
        elif k == "split":
            first = round(amt * 0.4, 2)
            add(on_time, first, f"EFT CREDIT {ref}")
            add(on_time + timedelta(days=1), round(amt - first, 2), f"EFT CREDIT {ref}")
        # "missed" adds nothing

        manual.append({"loan_id": lid, "manual_status": expected})

    # Money that fits no loan, and a bank fee nobody linked.
    add(CYCLE + timedelta(days=4), 3125.00, "WIRE IN UNKNOWN SENDER")
    add(CYCLE + timedelta(days=9), 780.40, "DEPOSIT BRANCH 0412")
    add(CYCLE + timedelta(days=30), -45.00, "ACCOUNT SERVICE FEE")

    # The manual reconciliation contains one human error, as real ones often do:
    # a partial payment was ticked off as paid in full.
    manual_df = pd.DataFrame(manual)
    manual_df.loc[manual_df["loan_id"] == scenario["partial"][0], "manual_status"] = "MATCHED"

    rng.shuffle(txns)
    pd.DataFrame(loans).to_csv(out_dir / "loan_schedule.csv", index=False)
    pd.DataFrame(txns).to_csv(out_dir / "bank_statement.csv", index=False)
    manual_df.to_csv(out_dir / "manual_recon.csv", index=False)
    print(f"Wrote {len(loans)} loans and {len(txns)} bank transactions to {out_dir}/")


if __name__ == "__main__":
    build()
