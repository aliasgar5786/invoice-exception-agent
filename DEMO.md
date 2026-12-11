# Two-minute demo script

1. **The problem (15 s).** "AP teams spend their day on the 10 to 20% of invoices that do not match. The risk is a fraudulent bank change slipping through. I built an agent that reads invoices, does the 3-way match and only lets clean ones through, with an audit trail."
2. **The queue (30 s).** `make demo`. Point at INV002: held because the bank account on the invoice differs from the vendor master. Point at a PRICE_MISMATCH line: the clerk sees "invoiced 71.18, PO 64.00".
3. **The audit trail (20 s).** `python -m apdesk.cli explain INV002`: received with a hash, extracted, rule fired with evidence, decision, config version. Then `verify`.
4. **The honest part (40 s).** Open evals/RESULTS.md. "On formats it had seen, the regex is fine. On 30 formats it had never seen, it read almost nothing, but it paid nothing either: every one went to a person. Swapping Claude in as the reader caught 15 of 15 problems and passed 15 of 15 clean invoices, with the same rules. The model reads; the rules decide."
5. **How I would deploy it (15 s).** Shadow mode two weeks, zero-unsafe-approval gate, low auto-approve limit, finance owns the config.
