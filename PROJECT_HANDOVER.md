# Phase 2.1 handover

Work began from 815f31a on `feature/phase-2.1-transaction-categorization`. See [audit](TASKS.md), [local setup and demo](README.md), [architecture](ARCHITECTURE.md) and [schema](DATA_DICTIONARY.md).

## Resume here, 1 January 2027

Phase 2.1 has reached a categorized export and its first read-only quality audit. Start with [quick operation](README.md), [current categorization architecture](CATEGORIZATION.md) and [audit instructions](CATEGORY_AUDIT.md). The private results are under `data/category_audits/`. No private results should be copied into tracked documentation.

The full synthetic regression suite passed 290 tests on 1 January 2027. Reproduce with `.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider` from the repository root.

The next human decisions are whether similar labels should be unified and how to treat flagged transfers, broker movements, reimbursements and refunds. Review disagreements between linked sources separately. Use the app to save changes and rerun the audit against a new download. Full coverage alone does not settle financial treatment. Keep the existing master, database and previous exports. The separate model experiment is pending.

## Historical checkpoint, 31 December 2026

Stay on `feature/phase-2.1-transaction-categorization`. The current milestone is human review of the SBI ledger. The last code commit before this working snapshot was `c2cda2a`. The [technical record](PHASE_2_1.md#current-categorization-workflow) describes subsequent local changes. Earlier handover sections below are historical.

1. Start the app using the [Windows guide](STATEMENT_MANAGER_GUIDE.md). Choose the same owner, SBI master, UPI exports and account settings. Run **Compare transactions**. Approvals persist in the owner's SQLite database. Unsubmitted form edits and session-only AI suggestions can disappear when a session ends.
2. In **Review transaction groups**, check suggestions and select only the rows to approve. Use **Include previously categorized transactions** and **Filter by current category** for corrections across merchants. A generic payment app tag no longer ends the search. A generic label the user already saved stays on that movement.
3. Investigate open matches separately. Do not infer a refund from two similar amounts or count a UPI entry as another SBI movement. Unknown purposes may remain unassigned.
4. Rebuild and download the workbook. Check row counts, both directional totals, balance discontinuities and outstanding review items. The report is a snapshot. Previously downloaded copies do not change.

The last local regression run passed 267 tests. A separate read-only comparison rebuilt the report in memory and verified the SBI row count and debit and credit totals. These checks do not establish classification accuracy. No private ledger counts or examples belong in Git.

**Later experiment.** [Hybrid categorization plan](HYBRID_CATEGORIZATION_PLAN.md) records the proposed comparison and when to start. Local branch `feature/phase-2.2-hybrid-categorization` starts at Phase 2 v2, `815f31a`. It has no Phase 2.1 code or experiment implementation. Finish this review before switching.

## Initial intake verification


* Windows, existing `.venv`, Streamlit 1.67.0, Pydantic 2.14.4, openpyxl 3.1.5 and PyMuPDF 2.1. No dependency changes to the environment.
* `.\.venv\Scripts\python.exe -m pytest tests/test_statement_manager.py -q -p no:cacheprovider --tb=short` passed 34 tests in 8.59 seconds with normal temporary storage. Sandbox temporary-directory permissions blocked the first run. No pre-existing tests were tracked on this branch.
* Generated CSV, XLSX and text-table PDF inputs covered mapping, invalid data, precision, provenance, duplicates, owner isolation, overlaps, gaps, file integrity and profile selection. AppTest uploaded two different files under one old profile and saved four source observations. A separate repeated-file test retained only two rows.
* The Streamlit runtime returned ready on localhost with an isolated temporary root, including after changing from SBI to PhonePe. Test server stopped. No visual browser or assistive-technology verification or static type checker run.
* Created the provider folders in `data/statement_manager/`. Git ignores the full data tree. The app recreates folders at startup on new checkouts. No existing financial files were moved or opened.

## Original intake backlog (historical)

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
