"""Check an extracted invoice against the vendor master, the purchase order and the goods receipt.

Each rule returns evidence a clerk can read. Tolerances live in config.yaml.
"""
from __future__ import annotations

import difflib


def match_vendor(inv: dict, vendors: dict):
    by_tax = {v["tax_id"]: v for v in vendors.values()}
    if inv.get("tax_id") in by_tax:
        return by_tax[inv["tax_id"]], "tax_id"
    names = {v["name"].lower(): v for v in vendors.values()}
    hit = difflib.get_close_matches((inv.get("vendor_name") or "").lower(), list(names), n=1, cutoff=0.85)
    return (names[hit[0]], "name") if hit else (None, None)


def dedupe_key(inv: dict, v) -> tuple:
    """Known vendor: vendor id + invoice number. Unknown vendor: tax id (or name) + invoice number."""
    who = v["vendor_id"] if v else (inv.get("tax_id") or (inv.get("vendor_name") or "").lower())
    return (who, inv.get("invoice_no"))


def validate(inv: dict, vendors: dict, pos: dict, receipts: dict, seen: set, cfg: dict) -> list[dict]:
    ex = []
    v, how = match_vendor(inv, vendors)
    if v is None:
        ex.append({"code": "UNKNOWN_VENDOR", "evidence": f"No vendor with tax id {inv.get('tax_id')} or name '{inv.get('vendor_name')}'"})
    else:
        if inv.get("bank_last4") and inv["bank_last4"] != v["bank_account"][-4:]:
            ex.append({"code": "BANK_CHANGED", "evidence": f"Invoice pays to ...{inv['bank_last4']}, vendor master has ...{v['bank_account'][-4:]}"})
    if inv.get("invoice_no") and dedupe_key(inv, v) in seen:
        ex.append({"code": "DUPLICATE", "evidence": f"Invoice {inv['invoice_no']} from {inv.get('vendor_name')} was already received"})
    po = pos.get(inv.get("po") or "")
    if not inv.get("po"):
        ex.append({"code": "MISSING_PO", "evidence": "No purchase order number on the invoice"})
    elif po is None:
        ex.append({"code": "MISSING_PO", "evidence": f"PO {inv['po']} not found"})
    else:
        tol = cfg["price_tolerance_pct"] / 100
        po_lines = {l["item"].lower(): l for l in po["lines"]}
        rec = {k.lower(): q for k, q in receipts[po["po"]]["received"].items()}
        for l in inv.get("lines", []):
            pl = po_lines.get(l["item"].lower())
            if pl is None:
                ex.append({"code": "PRICE_MISMATCH", "evidence": f"'{l['item']}' is not on {po['po']}"})
                continue
            if abs(l["unit_price"] - pl["unit_price"]) > tol * pl["unit_price"]:
                ex.append({"code": "PRICE_MISMATCH", "evidence": f"{l['item']}: invoiced {l['unit_price']:.2f}, PO {pl['unit_price']:.2f}"})
            if l["qty"] > rec.get(l["item"].lower(), 0):
                ex.append({"code": "QTY_OVER_RECEIPT", "evidence": f"{l['item']}: invoiced {l['qty']}, received {rec.get(l['item'].lower(), 0)}"})
    lines_sum = round(sum(l["qty"] * l["unit_price"] for l in inv.get("lines", [])), 2)
    if inv.get("lines") and inv.get("total") is not None and inv.get("tax") is not None:
        if abs(lines_sum + inv["tax"] - inv["total"]) > cfg["math_tolerance"]:
            ex.append({"code": "MATH_ERROR", "evidence": f"Lines {lines_sum:.2f} + tax {inv['tax']:.2f} != total {inv['total']:.2f}"})
    # one code once, keep first evidence
    uniq = {}
    for e in ex:
        uniq.setdefault(e["code"], e)
    return list(uniq.values())
