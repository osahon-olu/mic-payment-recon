"""Run the monthly reconciliation.

Examples:
  python run_recon.py                       # uses the sample data in data/
  python run_recon.py --parallel-run        # also compare against the manual reconciliation
  python run_recon.py --ai-drafts           # Claude polishes collections notes (needs ANTHROPIC_API_KEY)
  python run_recon.py --schedule my_schedule.csv --bank my_statement.csv --cycle 2026-12
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import sys
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd

from recon import config, report
from recon.collections import build_queue
from recon.matcher import reconcile


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parallel_compare(loans: pd.DataFrame, manual_path: Path) -> pd.DataFrame:
    manual = pd.read_csv(manual_path)
    df = loans[["loan_id", "borrower", "status", "reason"]].merge(manual, on="loan_id", how="left")
    df = df.rename(columns={"status": "tool_status"})
    df["result"] = (df["tool_status"] == df["manual_status"]).map({True: "AGREE", False: "DISAGREE"})
    df["what_to_check"] = df.apply(
        lambda r: "" if r.result == "AGREE" else f"Tool says {r.tool_status}; manual says {r.manual_status}. {r.reason}",
        axis=1,
    )
    return df[["loan_id", "borrower", "manual_status", "tool_status", "result", "what_to_check"]] \
        .sort_values(["result", "loan_id"], ascending=[False, True])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Mortgage payment reconciliation")
    p.add_argument("--schedule", default="data/loan_schedule.csv")
    p.add_argument("--bank", default="data/bank_statement.csv")
    p.add_argument("--manual", default="data/manual_recon.csv")
    p.add_argument("--cycle", default="2026-11")
    p.add_argument("--out", default="output")
    p.add_argument("--parallel-run", action="store_true")
    p.add_argument("--ai-drafts", action="store_true")
    a = p.parse_args(argv)

    sched_path, bank_path = Path(a.schedule), Path(a.bank)
    for f in (sched_path, bank_path):
        if not f.exists():
            print(f"Input file not found: {f}. Run 'python generate_data.py' for sample data.")
            return 2

    run_id = uuid.uuid4().hex[:8].upper()
    run_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    hashes = {sched_path.name: sha256(sched_path), bank_path.name: sha256(bank_path)}
    settings = f"date window ±{config.DATE_WINDOW_DAYS} days; amount tolerance ${config.AMOUNT_TOLERANCE}"

    try:
        result = reconcile(pd.read_csv(sched_path), pd.read_csv(bank_path))
    except ValueError as e:
        print(f"STOPPED: {e}")
        return 2

    for entry in result.audit:
        entry.update(run_id=run_id, run_at=run_at, run_by=getpass.getuser())
    result.audit = [{k: e[k] for k in ("run_id", "run_at", "run_by", "rule", "decision",
                                       "loan_id", "txn_ids", "reason")} for e in result.audit]

    queue = build_queue(result.loans, use_ai=a.ai_drafts)
    parallel = parallel_compare(result.loans, Path(a.manual)) if a.parallel_run else None

    out = Path(a.out)
    out.mkdir(exist_ok=True)
    xlsx = out / f"recon_{a.cycle}_{run_id}.xlsx"
    report.write(xlsx, result, queue,
                 {"run_id": run_id, "run_at": run_at, "cycle": a.cycle,
                  "input_hashes": hashes, "settings": settings}, parallel)
    pd.DataFrame(result.audit).to_csv(out / f"audit_{a.cycle}_{run_id}.csv", index=False)

    loans, bank, c = result.loans, result.bank, result.controls
    print(f"\nRun {run_id}  |  cycle {a.cycle}")
    print(f"Loans: {len(loans)}  |  Bank lines: {len(bank)}")
    print(loans["status"].value_counts().to_string())
    print(f"\nControl check: {'BALANCED' if c['balanced'] else 'NOT BALANCED'} "
          f"(difference ${c['difference']:,.2f})")
    print(f"Cleared automatically: {(loans['status'] == 'MATCHED').sum()} of {len(loans)}")
    print(f"Need a person: {int(loans['needs_review'].sum())} loan items, "
          f"{int(bank['needs_review'].sum())} bank items")
    print(f"Collections drafts (pending approval): {len(queue)}")
    if parallel is not None:
        dis = parallel[parallel["result"] == "DISAGREE"]
        print(f"\nParallel run: agreed on {len(parallel) - len(dis)} of {len(parallel)} loans")
        for r in dis.itertuples():
            print(f"  {r.loan_id}: {r.what_to_check}")
    print(f"\nReport: {xlsx}")
    return 0 if c["balanced"] else 1


if __name__ == "__main__":
    sys.exit(main())
