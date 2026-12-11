"""Run every invoice through extract -> validate -> decide, writing an append-only audit log.

Decisions: AUTO_APPROVE, ROUTE_TO_AP_CLERK (with reasons), HOLD_FOR_FRAUD_REVIEW. Nothing is paid here: the output
is a queue for people and a log an auditor can replay. Every log line carries the document's SHA-256, the extractor
used, the rule that fired, its evidence and the config version.
Usage: python -m apdesk.pipeline [--invoices DIR] [--extractions path.jsonl] [--name NAME]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib

import yaml

from .extract import extract_rules, read_text
from .validate import dedupe_key, match_vendor, validate

ROOT = pathlib.Path(__file__).resolve().parents[1]
D = ROOT / "data"


def load_world():
    return (json.loads((D / "vendors.json").read_text()), json.loads((D / "purchase_orders.json").read_text()),
            json.loads((D / "receipts.json").read_text()))


def decide(exc_codes: list[str], inv: dict, cfg: dict) -> str:
    if any(c in cfg["decisions"]["hold_for_fraud_review"] for c in exc_codes):
        return "HOLD_FOR_FRAUD_REVIEW"
    if exc_codes or (inv.get("total") or 0) > cfg["auto_approve_max_total"]:
        return "ROUTE_TO_AP_CLERK"
    return "AUTO_APPROVE"


def run(extractions: dict | None = None, name: str = "rules", invoices: pathlib.Path | None = None,
        fallback_only: bool = False) -> list[dict]:
    """fallback_only: use the supplied (Claude) extraction only when the free regex extractor missed a required field."""
    cfg_text = (ROOT / "config.yaml").read_text()
    cfg = yaml.safe_load(cfg_text)
    cfg_ver = hashlib.sha256(cfg_text.encode()).hexdigest()[:12]
    vendors, pos, receipts = load_world()
    out_dir = D / f"run_{name}"
    out_dir.mkdir(exist_ok=True)
    audit = (out_dir / "audit_log.jsonl").open("w")
    seen, results = set(), []
    now = dt.datetime(2026, 12, 11, 9, 0)

    def log(doc, step, **kw):
        audit.write(json.dumps({"ts": now.isoformat(), "doc_id": doc, "step": step, "config_version": cfg_ver, **kw}) + "\n")

    for f in sorted((invoices or D / "invoices").iterdir()):
        doc = f.stem
        raw = f.read_bytes()
        log(doc, "received", sha256=hashlib.sha256(raw).hexdigest(), file=f.name)
        text = read_text(f)
        rules_inv = extract_rules(text)
        rules_ok = not [k for k in cfg["required_fields"] if k in rules_inv["missing"]]
        if extractions and doc in extractions and not (fallback_only and rules_ok):
            inv, extractor = dict(extractions[doc]), name
            inv.setdefault("missing", [k for k in cfg["required_fields"] if inv.get(k) in (None, [], "")])
        else:
            inv, extractor = rules_inv, "rules"
        log(doc, "extracted", extractor=extractor, fields={k: inv.get(k) for k in ("vendor_name", "invoice_no", "po", "total")},
            missing=inv["missing"])
        missing_req = [k for k in cfg["required_fields"] if k in inv["missing"]]
        exc = validate(inv, vendors, pos, receipts, seen, cfg)
        if missing_req:
            # we cannot tell "no PO on the invoice" from "PO not read", so say what we could not read instead
            exc = [e for e in exc if e["code"] != "MISSING_PO" or "po" not in inv["missing"]]
            exc.append({"code": "EXTRACTION_INCOMPLETE", "evidence": f"Could not read: {', '.join(missing_req)}"})
        for e in exc:
            log(doc, "rule_fired", code=e["code"], evidence=e["evidence"])
        codes = [e["code"] for e in exc]
        decision = decide(codes, inv, cfg)
        log(doc, "decided", decision=decision, reasons=codes)
        v, _ = match_vendor(inv, vendors)
        if inv.get("invoice_no"):
            seen.add(dedupe_key(inv, v))
        results.append({"doc_id": doc, "extractor": extractor, "extracted": inv, "exceptions": codes, "evidence": exc, "decision": decision})
        now += dt.timedelta(seconds=7)
    audit.close()
    (out_dir / "decisions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results))
    return results


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractions", default=None, help="path.jsonl of per-document extracted fields (e.g. from Claude)")
    ap.add_argument("--invoices", default=None, help="folder of invoices (default data/invoices)")
    ap.add_argument("--fallback-only", action="store_true", help="hybrid: call the LLM only where regex missed a field")
    ap.add_argument("--name", default="rules", help="run name; output goes to data/run_<name>")
    a = ap.parse_args(argv)
    ex = None
    if a.extractions:
        ex = {r["doc_id"]: r for r in (json.loads(l) for l in pathlib.Path(a.extractions).read_text().splitlines() if l.strip())}
    res = run(ex, a.name, pathlib.Path(a.invoices) if a.invoices else None, a.fallback_only)
    import collections
    print(collections.Counter(r["decision"] for r in res), "| extractor used:",
          collections.Counter(r["extractor"] for r in res))


if __name__ == "__main__":
    main()
