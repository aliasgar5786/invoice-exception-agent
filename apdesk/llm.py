"""Claude extractor: same output shape as extract_rules(). Needs ANTHROPIC_API_KEY.

Used as a fallback: the pipeline tries the free regex extractor first and calls Claude only for documents the regex
could not fully read (see README, "Hybrid mode"). The model reads; it never decides. All approval logic stays in
validate.py and config.yaml, so a model mistake can only route an invoice to a person, not pay it.
"""
from __future__ import annotations

import json
import os

from .extract import FIELDS

PROMPT = """Extract the supplier invoice fields from the document below. Return only JSON with keys:
vendor_name, tax_id, invoice_no, invoice_date (YYYY-MM-DD, the issue date), po ("PO-NNNNN" or null),
lines (list of {{item, qty, unit_price}}), subtotal, tax, total (as written, even if it does not add up),
bank_last4 (string). Use null for anything not in the document. Never compute or correct values.

<document>
{doc}
</document>"""


def extract_claude(text: str, model: str | None = None) -> dict:
    import anthropic  # optional dependency: pip install anthropic

    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    msg = client.messages.create(model=model or os.environ.get("APDESK_MODEL", "claude-sonnet-5-5"), max_tokens=1500,
                                 messages=[{"role": "user", "content": PROMPT.format(doc=text)}])
    raw = msg.content[0].text
    out = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    out["missing"] = [f for f in FIELDS if out.get(f) in (None, [], "")]
    return out
