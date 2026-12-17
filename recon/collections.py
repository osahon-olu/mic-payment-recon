"""Draft follow-up notes for the collections team.

Every draft is marked PENDING APPROVAL. Nothing here sends anything to a
borrower: a person reads, edits and approves each note first.

By default drafts come from fixed templates, so the tool works with no
internet connection or API key. If ANTHROPIC_API_KEY is set and --ai-drafts
is used, Claude rewrites each draft in a clearer, more personal tone. Only
the borrower's business name, amounts and dates are sent; no account
numbers or contact details.
"""

from __future__ import annotations

import os

import pandas as pd

from . import config

TEMPLATES = {
    "MISSED": ("We have not yet received your payment of ${due:,.2f} due on {date} "
               "(reference {ref}). Please arrange payment or contact us to discuss."),
    "PARTIAL": ("Thank you for your payment of ${received:,.2f} toward ${due:,.2f} due on {date} "
                "(reference {ref}). A balance of ${short:,.2f} remains outstanding."),
    "NSF_RETURNED": ("Your payment of ${due:,.2f} for reference {ref} was returned by your bank. "
                     "Please arrange a replacement payment. An NSF fee may apply under your loan terms."),
}


def _template(row) -> str:
    return TEMPLATES[row.status].format(
        due=row.amount_due, received=max(row.amount_received, 0),
        short=row.amount_due - max(row.amount_received, 0),
        date=pd.Timestamp(row.due_date).strftime("%B %d, %Y"), ref=row.payment_ref,
    )


def _ai_rewrite(text: str, borrower: str) -> str:
    import anthropic  # only needed when AI drafts are switched on

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=300,
        messages=[{
            "role": "user",
            "content": (
                "Rewrite this mortgage payment follow-up note to a commercial borrower so it is "
                "clear, polite and firm. Keep every amount, date and reference exactly as given. "
                "Do not add facts, threats or legal statements. Return only the note.\n\n"
                f"Borrower: {borrower}\nNote: {text}"
            ),
        }],
    )
    return msg.content[0].text.strip()


def build_queue(loans: pd.DataFrame, use_ai: bool = False) -> pd.DataFrame:
    rows = loans[loans["status"].isin(config.COLLECTIONS_STATUSES)]
    ai_ready = use_ai and bool(os.environ.get("ANTHROPIC_API_KEY"))
    out = []
    for r in rows.itertuples():
        draft = _template(r)
        source = "template"
        if ai_ready:
            try:
                draft = _ai_rewrite(draft, r.borrower)
                source = "Claude (check amounts against template)"
            except Exception as e:  # fall back, never block the run
                source = f"template (AI unavailable: {type(e).__name__})"
        out.append({
            "loan_id": r.loan_id, "borrower": r.borrower, "status": r.status,
            "amount_due": r.amount_due, "amount_received": r.amount_received,
            "draft_note": draft, "draft_source": source,
            "approval": "PENDING APPROVAL", "approved_by": "",
        })
    return pd.DataFrame(out)
