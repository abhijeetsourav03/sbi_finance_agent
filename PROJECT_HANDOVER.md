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
