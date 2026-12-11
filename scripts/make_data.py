"""Generate the synthetic accounts-payable world: vendor master, purchase orders, goods receipts and 180 invoices.

Everything is fictional (company "Harborline Logistics"). Exceptions are injected on purpose, and the ground truth
for each invoice (its fields and the exceptions it carries) is written to data/truth.jsonl.
Invoices come in three PDF layouts plus a fourth "email" form (free text, no layout) to test messy input.
Seeded: rerunning gives the same files.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import random

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

ROOT = pathlib.Path(__file__).resolve().parents[1]
D = ROOT / "data"
R = random.Random(42)

ITEMS = [("Brake pad set", 84.0), ("Hydraulic hose 3/4in", 22.5), ("LED headlamp assembly", 139.0), ("Air filter, heavy duty", 31.75),
         ("Wiper blade 24in", 9.4), ("Alternator 24V", 412.0), ("Tire 295/75R22.5", 389.0), ("Coolant, 1 gal", 14.2),
         ("Wheel seal kit", 57.3), ("Fuel filter", 18.9), ("Battery, group 31", 176.0), ("Mirror arm, left", 64.0)]
NAMES = ["Atlas Fleet Parts", "Bayview Truck Supply", "Cobalt Hydraulics", "Delmar Tire Co", "Eastgate Electrical",
         "Fairway Filters", "Granite Brake Works", "Harbor Lights LLC", "Ironbridge Batteries", "Juniper Fluids",
         "Keystone Seals", "Lakeshore Mirrors", "Meridian Auto Glass", "Northfield Parts", "Oakridge Wipers",
         "Pioneer Alternators", "Quarry Road Supply", "Redwood Fasteners", "Summit Coolants", "Tidewater Hoses"]
EXC = ["PRICE_MISMATCH", "QTY_OVER_RECEIPT", "DUPLICATE", "UNKNOWN_VENDOR", "BANK_CHANGED", "MATH_ERROR", "MISSING_PO"]


def money(x):
    return f"{x:,.2f}"


def main():
    D.mkdir(exist_ok=True)
    (D / "invoices").mkdir(exist_ok=True)
    vendors = {}
    for i, n in enumerate(NAMES):
        vid = f"V{100 + i}"
        vendors[vid] = {"vendor_id": vid, "name": n, "tax_id": f"{R.randint(10, 99)}-{R.randint(1000000, 9999999)}",
                        "bank_account": f"****{R.randint(1000, 9999)}", "terms_days": R.choice([30, 45, 60])}
    pos, receipts = {}, {}
    for p in range(150):
        po = f"PO-{24000 + p}"
        vid = R.choice(list(vendors))
        lines = []
        for it, price in R.sample(ITEMS, R.randint(1, 4)):
            q = R.randint(2, 40)
            lines.append({"item": it, "qty": q, "unit_price": price})
        pos[po] = {"po": po, "vendor_id": vid, "lines": lines}
        receipts[po] = {"po": po, "received": {l["item"]: (l["qty"] if R.random() > .1 else l["qty"] - R.randint(1, max(1, l["qty"] // 3))) for l in lines}}
    json.dump(vendors, open(D / "vendors.json", "w"), indent=1)
    json.dump(pos, open(D / "purchase_orders.json", "w"), indent=1)
    json.dump(receipts, open(D / "receipts.json", "w"), indent=1)

    truth, issued = [], []
    po_list = list(pos)
    R.shuffle(po_list)
    for n in range(180):
        po = po_list[n % len(po_list)]
        v = dict(vendors[pos[po]["vendor_id"]])
        lines = [dict(l, qty=receipts[po]["received"][l["item"]]) for l in pos[po]["lines"]]
        exc = []
        roll = R.random()
        inv_no = f"{v['name'].split()[0][:3].upper()}-{R.randint(1000, 9999)}"
        po_on_doc = po
        if roll < .07:
            exc.append("PRICE_MISMATCH"); k = R.randrange(len(lines)); lines[k]["unit_price"] = round(lines[k]["unit_price"] * R.uniform(1.06, 1.25), 2)
        elif roll < .14:
            exc.append("QTY_OVER_RECEIPT"); k = R.randrange(len(lines)); lines[k]["qty"] += R.randint(2, 6)
        elif roll < .20 and issued:
            prev = R.choice(issued); v, inv_no, po_on_doc, lines = prev["v"], prev["inv"], prev["po"], prev["lines"]
            # a resubmitted invoice carries the original's problems too (bank, vendor, PO, price, qty)
            exc += ["DUPLICATE"] + [e for e in prev["exc"] if e != "MATH_ERROR"]
        elif roll < .25:
            exc.append("UNKNOWN_VENDOR"); v = {"vendor_id": None, "name": R.choice(["Silverline Parts Depot", "Crescent Fleet Supply", "Westbrook Industrial"]),
                                              "tax_id": f"{R.randint(10, 99)}-{R.randint(1000000, 9999999)}", "bank_account": f"****{R.randint(1000, 9999)}", "terms_days": 30}
        elif roll < .30:
            exc.append("BANK_CHANGED"); v = dict(v, bank_account=f"****{R.randint(1000, 9999)}")
        elif roll < .35:
            exc.append("MISSING_PO"); po_on_doc = None
        subtotal = round(sum(l["qty"] * l["unit_price"] for l in lines), 2)
        tax = round(subtotal * .0625, 2)
        total = round(subtotal + tax, 2)
        if roll >= .35 and roll < .40:
            exc.append("MATH_ERROR"); total = round(total + R.choice([-1, 1]) * R.uniform(10, 200), 2)
        date = dt.date(2026, 10, 1) + dt.timedelta(days=R.randint(0, 60))
        layout = ["classic", "modern", "compact", "email"][n % 4]
        doc_id = f"INV{n:03d}"
        rec = {"doc_id": doc_id, "layout": layout, "vendor_name": v["name"], "tax_id": v["tax_id"], "bank_account": v["bank_account"],
               "invoice_no": inv_no, "invoice_date": date.isoformat(), "po": po_on_doc, "lines": lines, "subtotal": subtotal,
               "tax": tax, "total": total, "exceptions": exc}
        truth.append(rec)
        if "DUPLICATE" not in exc:
            issued.append({"v": v, "inv": inv_no, "po": po_on_doc, "lines": lines, "exc": list(exc)})
        render(rec)
    (D / "truth.jsonl").write_text("".join(json.dumps(t) + "\n" for t in truth))
    import collections
    print(len(truth), collections.Counter(e for t in truth for e in t["exceptions"]), collections.Counter(t["layout"] for t in truth))


def render(r):
    if r["layout"] == "email":
        v = int(r["doc_id"][3:]) // 4 % 3
        if v == 1:
            items = "; ".join(f"{l['item'].lower()} - {l['qty']} units at {money(l['unit_price'])} each" for l in r["lines"])
            po = f"(your purchase order {r['po'].split('-')[1]})" if r["po"] else "(no PO on our side, sorry)"
            body = (f"Subject: Re: parts order {po}\n\nhey, following up on the parts we dropped off. bill #{r['invoice_no']}, "
                    f"{dt.date.fromisoformat(r['invoice_date']):%m/%d}. items: {items}. total with tax is {money(r['total'])} "
                    f"(tax {money(r['tax'])}). wire/ACH to acct ending {r['bank_account'][-4:]}. TIN {r['tax_id']}.\n-- {r['vendor_name']}")
            (D / "invoices" / f"{r['doc_id']}.txt").write_text(body)
            return
        if v == 2:
            items = "\n".join(f"- {l['item']}: qty {l['qty']}, ${money(l['unit_price'])}/ea, line ${money(l['qty'] * l['unit_price'])}" for l in r["lines"])
            po = f"Ref PO: {r['po']}" if r["po"] else "Ref PO: (not provided)"
            body = (f"{r['vendor_name']}\nStatement / invoice {r['invoice_no']} - {dt.date.fromisoformat(r['invoice_date']):%d.%m.%Y}\n{po}\n{items}\n"
                    f"Goods ${money(r['subtotal'])} + MA tax ${money(r['tax'])} = ${money(r['total'])}\nOur bank details have not changed: acct {r['bank_account']} | EIN {r['tax_id']}")
            (D / "invoices" / f"{r['doc_id']}.txt").write_text(body)
            return
        lines = "\n".join(f"  {l['qty']} x {l['item']} @ ${money(l['unit_price'])}" for l in r["lines"])
        po = f"This is against our PO {r['po']}." if r["po"] else "We didn't get a PO number from your team for this one."
        body = (f"From: billing@{r['vendor_name'].split()[0].lower()}.example\nSubject: invoice {r['invoice_no']}\n\n"
                f"Hi Harborline AP team,\n\nPlease find our invoice {r['invoice_no']} dated {dt.date.fromisoformat(r['invoice_date']):%B %d, %Y} below. {po}\n\n"
                f"{lines}\n\nThat comes to ${money(r['subtotal'])} before tax, ${money(r['tax'])} sales tax, so ${money(r['total'])} total due.\n"
                f"Please pay to account {r['bank_account']} as usual. Our EIN is {r['tax_id']}.\n\nThanks,\n{r['vendor_name']} billing")
        (D / "invoices" / f"{r['doc_id']}.txt").write_text(body)
        return
    c = canvas.Canvas(str(D / "invoices" / f"{r['doc_id']}.pdf"), pagesize=letter)
    y = 740
    def w(x, t, size=10):
        nonlocal y
        c.setFont("Helvetica", size); c.drawString(x, y, t)
    if r["layout"] == "classic":
        w(50, r["vendor_name"], 16); y -= 18; w(50, f"Tax ID: {r['tax_id']}"); y -= 30
        w(50, "INVOICE", 14); y -= 20
        w(50, f"Invoice Number: {r['invoice_no']}"); y -= 14; w(50, f"Invoice Date: {r['invoice_date']}"); y -= 14
        w(50, f"PO Number: {r['po'] or ''}"); y -= 24
        w(50, "Description"); w(300, "Qty"); w(360, "Unit Price"); w(460, "Amount"); y -= 16
        for l in r["lines"]:
            w(50, l["item"]); w(300, str(l["qty"])); w(360, money(l["unit_price"])); w(460, money(l["qty"] * l["unit_price"])); y -= 14
        y -= 10; w(360, "Subtotal"); w(460, money(r["subtotal"])); y -= 14; w(360, "Sales Tax"); w(460, money(r["tax"])); y -= 14
        w(360, "Total Due"); w(460, money(r["total"])); y -= 30; w(50, f"Remit to bank account {r['bank_account']}")
    elif r["layout"] == "modern":
        w(50, "BILL", 22); w(350, r["vendor_name"], 12); y -= 16; w(350, f"EIN {r['tax_id']}"); y -= 30
        w(50, f"No. {r['invoice_no']}   |   Issued {dt.date.fromisoformat(r['invoice_date']):%d %b %Y}   |   Your ref: {r['po'] or 'n/a'}"); y -= 26
        for l in r["lines"]:
            w(50, f"{l['item']}  ({l['qty']} @ ${money(l['unit_price'])})"); w(460, f"${money(l['qty'] * l['unit_price'])}"); y -= 14
        y -= 10; w(300, f"Net ${money(r['subtotal'])}   Tax ${money(r['tax'])}"); y -= 16; w(300, f"AMOUNT DUE ${money(r['total'])}", 12)
        y -= 26; w(50, f"Payment: ACH to {r['bank_account']}")
    else:
        w(50, f"{r['vendor_name']} / TIN {r['tax_id']} / Inv#{r['invoice_no']} / {dt.date.fromisoformat(r['invoice_date']):%m/%d/%Y} / PO#{r['po'] or 'NONE'}"); y -= 20
        for l in r["lines"]:
            w(50, f"{l['qty']:>4} {l['item']:<28} {money(l['unit_price']):>10} {money(l['qty'] * l['unit_price']):>12}"); y -= 13
        y -= 6; w(50, f"SUB {money(r['subtotal'])} TAX {money(r['tax'])} TOT {money(r['total'])} ACCT {r['bank_account']}")
    c.save()


if __name__ == "__main__":
    main()
