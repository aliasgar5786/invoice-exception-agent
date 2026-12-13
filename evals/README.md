# Results

- **Headline:** on 30 invoices in formats it had never seen, the agent caught **15 of 15** problem invoices and approved all 15 clean ones, with **zero** bad invoices paid.
- **What it means:** the AI reads the messy document, fixed rules decide what gets paid, so the safety logic never depends on the model.
- **Compared with:** a rules-only reader caught 3 of 15 on those new formats, but still paid nothing wrong: everything it could not read went to a person.
- **Caveat:** synthetic invoices; the Claude reader is a preview run.

Full write-up: [README](../README.md#results-in-plain-english).
[Detailed results](RESULTS.md) The files in this folder are the raw outputs behind these numbers.
