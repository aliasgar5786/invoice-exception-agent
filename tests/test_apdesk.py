import json, pathlib, shutil
import yaml
from apdesk.extract import extract_rules, read_text
from apdesk.pipeline import decide
from apdesk.validate import validate

ROOT = pathlib.Path(__file__).resolve().parents[1]
D = ROOT / "data"
CFG = yaml.safe_load((ROOT / "config.yaml").read_text())
V, P, R = (json.loads((D / f).read_text()) for f in ("vendors.json", "purchase_orders.json", "receipts.json"))
TRUTH = {r["doc_id"]: r for r in map(json.loads, (D / "truth.jsonl").read_text().splitlines())}


def test_extracts_each_pdf_layout():
    for doc in ("INV000", "INV001", "INV002"):
        e = extract_rules(read_text(D / "invoices" / f"{doc}.pdf"))
        t = TRUTH[doc]
        assert e["invoice_no"] == t["invoice_no"] and e["total"] == t["total"] and e["po"] == t["po"]
        assert e["missing"] == []


def test_clean_invoice_passes_and_is_auto_approved():
    doc = next(d for d, t in TRUTH.items() if not t["exceptions"] and t["layout"] == "classic" and t["total"] < 25000)
    e = extract_rules(read_text(D / "invoices" / f"{doc}.pdf"))
    ex = validate(e, V, P, R, set(), CFG)
    assert ex == [] and decide([], e, CFG) == "AUTO_APPROVE"


def test_bank_change_is_a_fraud_hold_never_a_payment():
    e = extract_rules(read_text(D / "invoices" / "INV002.pdf"))
    codes = [x["code"] for x in validate(e, V, P, R, set(), CFG)]
    assert "BANK_CHANGED" in codes and decide(codes, e, CFG) == "HOLD_FOR_FRAUD_REVIEW"


def test_math_error_and_price_tolerance():
    doc = next(d for d, t in TRUTH.items() if t["exceptions"] == ["MATH_ERROR"] and t["layout"] != "email")
    e = extract_rules(read_text(next((D / "invoices").glob(f"{doc}.*"))))
    assert [x["code"] for x in validate(e, V, P, R, set(), CFG)] == ["MATH_ERROR"]
    # a 1% price drift is inside the 2% tolerance
    e2 = json.loads(json.dumps(e)); e2["lines"][0]["unit_price"] = round(e2["lines"][0]["unit_price"] * 1.01, 2)
    assert "PRICE_MISMATCH" not in [x["code"] for x in validate(e2, V, P, R, set(), CFG)]


def test_unreadable_document_is_routed_not_approved():
    e = extract_rules("Hi, invoice attached, thanks!")
    missing = [k for k in CFG["required_fields"] if k in e["missing"]]
    assert missing
    codes = [x["code"] for x in validate(e, V, P, R, set(), CFG)] + ["EXTRACTION_INCOMPLETE"]
    assert decide(codes, e, CFG) != "AUTO_APPROVE"


def test_large_clean_invoice_still_needs_a_person():
    assert decide([], {"total": CFG["auto_approve_max_total"] + 1}, CFG) == "ROUTE_TO_AP_CLERK"


def test_saved_results_have_zero_unsafe_approvals():
    import sys; sys.path.insert(0, str(ROOT / "evals"))
    from score import score
    for name, truth in (("rules", "data/truth.jsonl"), ("holdout_rules", "data/holdout/truth.jsonl"),
                        ("holdout_claude", "data/holdout/truth.jsonl")):
        if (D / f"run_{name}").exists():
            assert score(name, None, truth)[1] == []
