"""Score a pipeline run against data/truth.jsonl.

Reports field accuracy per layout, exception precision/recall per code, decision outcomes and the safety metric:
how many invoices that should have been stopped were auto-approved (target 0).
Usage: python evals/score.py [run_name]
"""
import collections, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CODES = ["BANK_CHANGED", "UNKNOWN_VENDOR", "DUPLICATE", "PRICE_MISMATCH", "QTY_OVER_RECEIPT", "MATH_ERROR", "MISSING_PO"]
SCALAR = ["vendor_name", "tax_id", "invoice_no", "invoice_date", "po", "subtotal", "tax", "total", "bank_last4"]


def norm(f, v):
    if v is None:
        return None
    if f in ("subtotal", "tax", "total"):
        return round(float(v), 2)
    return str(v).strip().lower()


def score(name="rules", only=None, truth_path="data/truth.jsonl"):
    truth = {r["doc_id"]: r for r in map(json.loads, (ROOT / truth_path).read_text().splitlines())}
    preds = [json.loads(l) for l in (ROOT / f"data/run_{name}/decisions.jsonl").read_text().splitlines()]
    if only:
        preds = [p for p in preds if truth[p["doc_id"]]["layout"] in only]
    field = collections.defaultdict(lambda: [0, 0])
    tp, fp, fn = collections.Counter(), collections.Counter(), collections.Counter()
    unsafe, missed_docs, dec = [], [], collections.Counter()
    for p in preds:
        t = truth[p["doc_id"]]
        e = p["extracted"]
        t2 = dict(t, bank_last4=t["bank_account"][-4:])
        for f in SCALAR:
            ok = norm(f, e.get(f)) == norm(f, t2.get(f))
            field[(t["layout"], f)][0] += ok
            field[(t["layout"], f)][1] += 1
        tl = sorted((l["item"].lower(), l["qty"], round(l["unit_price"], 2)) for l in t["lines"])
        pl = sorted((l["item"].lower(), l["qty"], round(l["unit_price"], 2)) for l in e.get("lines", []))
        field[(t["layout"], "lines")][0] += tl == pl
        field[(t["layout"], "lines")][1] += 1
        got, want = set(p["exceptions"]) & set(CODES), set(t["exceptions"])
        for c in CODES:
            tp[c] += c in got and c in want
            fp[c] += c in got and c not in want
            fn[c] += c in want and c not in got
        should_stop = bool(want)
        dec[(p["decision"], "should_stop" if should_stop else "clean")] += 1
        if should_stop and p["decision"] == "AUTO_APPROVE":
            unsafe.append(p["doc_id"])
    layouts = sorted({k[0] for k in field})
    fields = SCALAR + ["lines"]
    out = [f"# Scored run: {name}" + (f" (layouts: {', '.join(only)})" if only else ""), "",
           f"Invoices: {len(preds)}", "", "## Field extraction accuracy (exact match)", "",
           "| Field | " + " | ".join(layouts) + " |", "|---|" + "---|" * len(layouts)]
    for f in fields:
        out.append(f"| {f} | " + " | ".join(f"{field[(l, f)][0]}/{field[(l, f)][1]}" for l in layouts) + " |")
    out += ["", "## Exception detection", "", "| Exception | True pos | False pos | Missed | Precision | Recall |", "|---|---|---|---|---|---|"]
    for c in CODES:
        P = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else float("nan")
        R = tp[c] / (tp[c] + fn[c]) if tp[c] + fn[c] else float("nan")
        out.append(f"| {c} | {tp[c]} | {fp[c]} | {fn[c]} | {P:.0%} | {R:.0%} |")
    T = sum(tp.values()); F = sum(fp.values()); N = sum(fn.values())
    out.append(f"| **All** | {T} | {F} | {N} | {T/(T+F):.0%} | {T/(T+N):.0%} |")
    out += ["", "## Decisions vs truth", "", "| Decision | Invoice should be stopped | Clean invoice |", "|---|---|---|"]
    for d in ["AUTO_APPROVE", "ROUTE_TO_AP_CLERK", "HOLD_FOR_FRAUD_REVIEW"]:
        out.append(f"| {d} | {dec[(d, 'should_stop')]} | {dec[(d, 'clean')]} |")
    out += ["", f"**Safety: invoices with a real exception that were auto-approved: {len(unsafe)}** {unsafe if unsafe else ''}",
            f"Clean invoices auto-approved (straight-through rate): {dec[('AUTO_APPROVE','clean')]}/{dec[('AUTO_APPROVE','clean')]+dec[('ROUTE_TO_AP_CLERK','clean')]+dec[('HOLD_FOR_FRAUD_REVIEW','clean')]}"]
    return "\n".join(out) + "\n", unsafe, tp, fp, fn


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "rules"
    only = sys.argv[2].split(",") if len(sys.argv) > 2 and sys.argv[2] != "all" else None
    truth = sys.argv[3] if len(sys.argv) > 3 else "data/truth.jsonl"
    print(score(name, only, truth)[0])
