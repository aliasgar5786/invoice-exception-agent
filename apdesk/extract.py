"""Pull invoice fields out of a document's text.

extract_rules() is layout-agnostic regex: no model, no cost, fully explainable. It returns the fields it found and
lists the ones it could not find, so the pipeline routes incomplete documents to a person instead of guessing.
An LLM extractor (Claude, see README) returns the same dict shape and can be swapped in per document.
"""
from __future__ import annotations

import datetime as dt
import re

from pypdf import PdfReader

FIELDS = ["vendor_name", "tax_id", "invoice_no", "invoice_date", "po", "lines", "subtotal", "tax", "total", "bank_last4"]
NUM = r"\$?([\d,]+\.\d{2})"


def read_text(path) -> str:
    path = str(path)
    if path.endswith(".pdf"):
        return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)
    return open(path).read()


def _num(s):
    return float(s.replace(",", "")) if s else None


def _first(patterns, text, flags=re.I):
    for p in patterns:
        m = re.search(p, text, flags)
        if m:
            return m.group(1).strip()
    return None


def _date(s):
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%m/%d/%Y", "%d.%m.%Y", "%B %d, %Y"):
        try:
            return dt.datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def extract_rules(text: str) -> dict:
    t = text
    out: dict = {}
    out["tax_id"] = _first([r"(?:Tax ID|EIN|TIN)[:\s]+(\d{2}-\d{7})"], t)
    out["invoice_no"] = _first([r"Invoice Number:\s*(\S+)", r"\bNo\.\s*([A-Z]{3}-\d{4})", r"Inv#\s*([A-Z]{3}-\d{4})",
                                r"invoice\s+([A-Z]{3}-\d{4})"], t, 0) or _first([r"invoice\s+([A-Z]{3}-\d{4})"], t)
    out["invoice_date"] = _date(_first([r"Invoice Date:\s*(\d{4}-\d{2}-\d{2})", r"Issued\s+(\d{1,2} \w{3} \d{4})",
                                        r"Inv#\S+\s*/\s*(\d{2}/\d{2}/\d{4})", r"dated\s+(\w+ \d{1,2}, \d{4})",
                                        r"invoice \S+ - (\d{2}\.\d{2}\.\d{4})"], t))
    po = _first([r"PO Number:\s*(PO-\d{5})", r"Your ref:\s*(PO-\d{5})", r"PO#(PO-\d{5})", r"PO:?\s+(PO-\d{5})", r"\b(PO-\d{5})\b"], t, 0)
    out["po"] = po
    out["subtotal"] = _num(_first([r"Subtotal\s*\n?\s*" + NUM, r"Net\s+" + NUM, r"SUB\s+" + NUM, r"\$([\d,]+\.\d{2}) before tax", r"Goods\s+" + NUM], t))
    out["tax"] = _num(_first([r"Sales Tax\s*\n?\s*" + NUM, r"\bTax\s+" + NUM, r"\bTAX\s+" + NUM, r"\$([\d,]+\.\d{2}) sales tax", r"MA tax\s+" + NUM], t, 0))
    out["total"] = _num(_first([r"Total Due\s*\n?\s*" + NUM, r"AMOUNT DUE\s+" + NUM, r"\bTOT\s+" + NUM, r"\$([\d,]+\.\d{2}) total due", r"=\s*" + NUM], t, 0))
    out["bank_last4"] = _first([r"\*{4}(\d{4})"], t)
    # vendor: first line for layouts that start with it; otherwise the sign-off
    first = t.strip().splitlines()[0].strip()
    if first.upper() in ("BILL",):
        first = t.strip().splitlines()[1].strip()
    if " / TIN" in first:
        first = first.split(" / ")[0]
    if first.lower().startswith(("from:", "subject:")):
        first = _first([r"\n(.+?) billing\s*$", r"--\s*(.+?)\s*$"], t)
    out["vendor_name"] = first
    out["lines"] = _lines(t)
    out["missing"] = [f for f in FIELDS if out.get(f) in (None, [], "")]
    return out


def _lines(t: str) -> list[dict]:
    pats = [r"^\s*(\d+) x (.+?) @ \$([\d,]+\.\d{2})\s*$",                      # email: 22 x Item @ $22.50
            r"^\s*(\d+)\s+(.+?)\s{2,}([\d,]+\.\d{2})\s+[\d,]+\.\d{2}\s*$",      # compact
            r"^(.+?)\s+\((\d+) @ \$([\d,]+\.\d{2})\)",                          # modern
            r"^- (.+?): qty (\d+), \$([\d,]+\.\d{2})/ea",                         # statement email
            r"^(?!Subtotal|Total|Sales Tax)(.+?)\s+(\d+)\s+([\d,]+\.\d{2})\s+[\d,]+\.\d{2}\s*$"]  # classic, pypdf 7 (row on one line)
    out = []
    for i, p in enumerate(pats):
        for m in re.finditer(p, t, re.M):
            g = m.groups()
            if i in (2, 3, 4):
                item, qty, price = g[0], g[1], g[2]
            else:
                qty, item, price = g
            out.append({"item": item.strip(), "qty": int(qty), "unit_price": _num(price)})
        if out:
            return out
    # classic: one cell per line after the header row: item, qty, price, amount
    rows = t.splitlines()
    if "Amount" in rows:
        k = rows.index("Amount") + 1
        while k + 3 < len(rows) and rows[k] != "Subtotal":
            item, q, p = rows[k], rows[k + 1], rows[k + 2]
            if q.strip().isdigit():
                out.append({"item": item.strip(), "qty": int(q), "unit_price": _num(p)})
            k += 4
    return out
