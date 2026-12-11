.PHONY: data run eval test demo
data:        ## regenerate the synthetic company, POs, receipts and 180 invoices (seed 42)
	python scripts/make_data.py
run:         ## process data/invoices with the free regex extractor
	python -m apdesk.pipeline
eval:        ## all scored runs + evals/RESULTS.md (Claude runs replay saved extractions in evals/preds)
	python -m apdesk.pipeline
	python -m apdesk.pipeline --extractions evals/preds/claude_email.jsonl --name claude_email
	python -m apdesk.pipeline --extractions evals/preds/claude_email.jsonl --fallback-only --name hybrid
	python -m apdesk.pipeline --invoices data/holdout/invoices --name holdout_rules
	python -m apdesk.pipeline --invoices data/holdout/invoices --extractions evals/preds/claude_holdout.jsonl --name holdout_claude
	python evals/make_results.py
test:
	python -m pytest -q
demo:
	python -m apdesk.cli queue | head -15
	python -m apdesk.cli explain INV002
	python -m apdesk.cli verify
