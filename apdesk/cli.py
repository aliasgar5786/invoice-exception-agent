"""APDesk command line.

  python -m apdesk.cli run                 process data/invoices, print the queue
  python -m apdesk.cli queue               show invoices waiting for a person, with reasons
  python -m apdesk.cli explain INV002      replay the audit trail for one invoice
  python -m apdesk.cli verify              recompute document hashes and check them against the audit log
"""
from __future__ import annotations

import hashlib
import json
import sys

from .pipeline import D, run


def _rows(name="rules"):
    return [json.loads(l) for l in (D / f"run_{name}/decisions.jsonl").read_text().splitlines()]


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    cmd = a[0] if a else "queue"
    name = a[a.index("--run") + 1] if "--run" in a else "rules"
    if cmd == "run":
        res = run(name=name)
        print(f"{len(res)} invoices: " + ", ".join(f"{d} {sum(r['decision'] == d for r in res)}"
                                                for d in ("AUTO_APPROVE", "ROUTE_TO_AP_CLERK", "HOLD_FOR_FRAUD_REVIEW")))
    elif cmd == "queue":
        for r in _rows(name):
            if r["decision"] != "AUTO_APPROVE":
                e = r["extracted"]
                print(f"{r['doc_id']}  {r['decision']:<22} {e.get('vendor_name') or '?':<24} {e.get('total') or 0:>10,.2f}  "
                      + "; ".join(x["evidence"] for x in r["evidence"]))
    elif cmd == "explain":
        doc = a[1]
        for l in (D / f"run_{name}/audit_log.jsonl").read_text().splitlines():
            r = json.loads(l)
            if r["doc_id"] == doc:
                extra = {k: v for k, v in r.items() if k not in ("ts", "doc_id", "step", "config_version")}
                print(f"{r['ts']}  {r['step']:<10} {json.dumps(extra)}")
    elif cmd == "verify":
        bad = 0
        for l in (D / f"run_{name}/audit_log.jsonl").read_text().splitlines():
            r = json.loads(l)
            if r["step"] == "received":
                f = next((p for p in (D / "invoices", D / "holdout/invoices") if (p / r["file"]).exists()), None)
                if f is None or hashlib.sha256((f / r["file"]).read_bytes()).hexdigest() != r["sha256"]:
                    bad += 1
                    print("CHANGED OR MISSING:", r["file"])
        print("audit log verified: every document matches its recorded hash" if not bad else f"{bad} documents do not match")
        return 1 if bad else 0
    else:
        print(__doc__)


if __name__ == "__main__":
    sys.exit(main())
