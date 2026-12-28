# Phase 2.1 handover

Work began from 815f31a on `feature/phase-2.1-transaction-categorization`. See [audit](TASKS.md), [local setup and demo](README.md), [architecture](ARCHITECTURE.md) and [schema](DATA_DICTIONARY.md).

## Verified locally

* Windows, existing `.venv`, Streamlit 1.67.0, Pydantic 2.14.4, openpyxl 3.1.5 and PyMuPDF 2.1. No dependency changes to the environment.
* `.\.venv\Scripts\python.exe -m pytest tests/test_statement_manager.py -q -p no:cacheprovider --tb=short` passed 34 tests in 8.59 seconds with normal temporary storage. Sandbox temporary-directory permissions blocked the first run. No pre-existing tests were tracked on this branch.
* Generated CSV, XLSX and text-table PDF inputs covered mapping, invalid data, precision, provenance, duplicates, owner isolation, overlaps, gaps, file integrity and profile selection. AppTest uploaded two different files under one old profile and saved four source observations. A separate repeated-file test retained only two rows.
* The Streamlit runtime returned ready on localhost with an isolated temporary root, including after changing from SBI to PhonePe. Test server stopped. No visual browser or assistive-technology verification or static type checker run.
* Created the provider folders in `data/statement_manager/`. Git ignores the full data tree. The app recreates folders at startup on new checkouts. No existing financial files were moved or opened.

## Pending

Request locally available redacted exports for each real provider before building adapters. Prefer schema-only examples including headers, non-sensitive sample rows and date, amount and status conventions. Do not send private records to cloud services. Test unsupported layouts and preserve rejected rows before claiming compatibility. The current reader handles simple unlocked files only. The next milestone is bank reconciliation, subject to review. No model, rules, review center, dataset publication or chat integration was implemented.


## Gmail storage follow-up

Moved the manifest-listed Gmail files from data/raw_statements into data/statement_manager/banks/sbi/gmail. Verified file identities, sizes, modification times, unchanged attachment metadata and a zero-change repeat run. The local data tree is shared between Git branches. Older branches may still expect the original location.

The combined synthetic suite passed 39 tests. No live Gmail call, financial parsing, automatic SQLite import or processed workbook changes were performed during relocation.


## Local schema learning

Approved layouts now persist in each owner's SQLite archive. Choose Remember before a valid import. Reordered columns are remapped by label and every file still requires confirmation. New layouts receive local suggestions with optional, manual Ollama assistance. No existing imports were used for automatic training.

51 synthetic tests passed across tests/test_schema.py, tests/test_statement_manager.py and tests/test_gmail_storage.py. A temporary local Streamlit server matched a reordered statement with a shifted header. Two live qwen2.5-coder:3b checks used only synthetic labels. One returned three suggestions, another returned none. No real statement layouts have been verified. Changes to value conventions with unchanged headers still require human review.


## UPI folder ingestion, 29 December 2026

Verified the local previews for Google Pay activity HTML, Paytm transaction XLSX, PhonePe transaction CSV and Navi text PDF. This was a read-only validation of provider layouts. No personal rows, paths, balances or live SQLite database are included in the commit. The user confirms profile assignment and import in Streamlit. BHIM and CRED remain unverified.

The combined suite passed 60 synthetic tests. A temporary loopback Streamlit instance displayed the folder picker and retained layout suggestions. An AppTest confirmed folder intake with a synthetic file and a separate import action. No bank reconciliation, automatic categorization or remote calls were performed.

## SBI enrichment and review

The sidebar now includes SBI enrichment. Automated coverage uses synthetic fixtures, including exact, ambiguous and duplicate links, human approval, SQLite isolation, undo, rupee display and workbook readback. The original workbook is read only. No live data validation or categorization was performed for this milestone. The report preserves field values without copying workbook formatting or formulas. It uses the existing workbook reader size limits. See README for the run and export workflow.
