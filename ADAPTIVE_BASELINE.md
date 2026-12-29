# Statement Manager baseline

Audited commit 1c3bbe0 on feature/phase-2.1-transaction-categorization. The working tree was clean. All 108 synthetic tests passed before changes (25.05 seconds of pytest execution). Suites covered intake, exact money, Gmail storage, layouts, PDF positions, provider fixtures and SBI enrichment.

## Experiments before changes

The synthetic SBI CSV had a cover row then Posting day, Money out, Money in, Running funds. The unknown CSV had Settlement day, Signed INR movement, Recipient label, Trace code. Each held a debit of INR 12.25 and credit of INR 5.05. Neither matched a provider adapter. detect_header chose row zero for both, missing the shifted SBI header. defaults_for returned an empty mapping twice. Zero automatic rows, zero model calls. The generic manual mapper could handle split values after correction but could not decode signed amounts.

## Architecture and gaps

* formats.py reads CSV, XLSX and one consistent PDF grid. providers.py checks exact Paytm XLSX, PhonePe CSV, Navi PDF and Google Pay Takeout HTML headers. exports.py handles HTML activity and Navi geometry. pdf_layout.py supports six repeated payment fields including a known Google Pay order. No generic HTML or JSON tables.
* schema.py uses aliases and approved header fingerprints. Ollama receives selected unresolved labels or masked payment block shapes. Qwen can propose new column associations or position permutations within those constraints. It cannot discover general document boundaries, strategies or validation rules. Calls and token use were not recorded.
* Owner SQLite imports use SHA-256. layouts stores versioned provider/profile/suffix templates. observations links to source_rows. Folder CSV/XLSX data uses folder_tables. Only PDF/HTML extracts get workbooks through processed.publish. No multi-sheet mapping, correction history or normalized artifacts for tabular imports.
* processed.collect supplies normalized observations to enrichment.reconcile. The SBI master determines all financial movements. Retain the existing date, amount, direction, reference and manual decision logic.
* The legacy SBI master builder expects date, details, reference, debit, credit and balance and converts monetary columns to float. The imported extract_sheet and validate_statement definitions are absent from this checkout. Raw layout flexibility there cannot be established. Statement Manager accepts mapped SBI files independently. The master reader requires named fields. Do not change legacy generation during discovery work.

## Follow-up audit at a15dc3c

The first adaptive milestone added generic tables, typed local discovery, revision history and normalized exports. The legacy SBI builder remains separate. All 125 baseline tests passed.

For a synthetic Orbit UPI CSV with Booked on, Account delta INR and Transfer reference, the provider adapter returned no match and the alias mapper suggested no fields. Local qwen2.5-coder:3b mapped all three roles but chose a bank statement and positive debits. The model used 326 input tokens and 88 output tokens in 15,635 ms. Both directions were wrong. Python blocked the proposal because both printed totals disagreed. The single-cell title was missing from structural inspection and had no effect on reuse.
