# Check a categorized workbook

Run this after exporting from the **local** workspace. It reads the prepared master, local owner's SQLite decisions and exported workbook. It works offline and writes a separate report. The app and previously generated exports do not update when this check runs.

From PowerShell in the project folder, run the following for the default `data/processed/sbi_enriched_transactions.xlsx` file.

~~~powershell
.\.venv\Scripts\python.exe -m src.statement_manager.category_audit
~~~

If you downloaded a newer copy, specify its path. Replace the example filename with yours.

~~~powershell
.\.venv\Scripts\python.exe -m src.statement_manager.category_audit "$HOME\Downloads\my-latest-export.xlsx"
~~~

Open the printed path in `data/category_audits/`. The dated files contain private financial data and stay outside Git. They are separate from the eight-sheet export.

## Read the workbook

| Sheet | What to do |
|---|---|
| Checks | Confirm the snapshot filename and row counts. A successful run checked original SBI values in order, running balances, summary amounts and match counts, category hierarchy and the latest SQLite decisions for those movements. Opening balance is derived from the first movement. |
| Categories | Inspect counts and debit and credit totals in rupees for each original label. Filter Hierarchy check to see the same normalized subcategory under several parents. This can be intentional. |
| Similar labels | Look at punctuation, spacing and case variants first. Longer labels are also compared with Python SequenceMatcher using a minimum similarity of 0.89 after removing separators and case differences. Similarity cannot establish equivalence. |
| Review | Use the original Excel row and SBI ID to find the payment in the audited snapshot. Each movement appears at most once even when it has several reasons. Match differences, missing labels and generic main categories are separate from treatment questions. |

Review checks use explicit wording in labels, bank details, app descriptions, notes and tags plus broker and CBDC indicators. They flag possible own-account transfers, investments, refunds and reimbursements. They can miss unfamiliar wording or flag legitimate spending. Check ownership, original purchase or broker statements when necessary. No flag alone establishes misclassification, fraud, income or expense. No labels are merged or rewritten. The audit does not re-run reconciliation or verify external evidence.

## Correct and repeat

1. In **SBI enrichment** compare with the same sources. Use **Inspect combined sources** for conflicting time or instrument details. Compare the individual records before changing a linkage.
2. For category corrections, open **Review transaction groups**, enable **Include previously categorized transactions**, filter by current category and choose the direction. Select only the affected SBI IDs. Choose the preferred spelling in **Category** and save.
3. Download a fresh export and run the command with its path. A stale snapshot, changed master, invalid category structure, balance gap or inconsistent totals can stop the check. Investigate the cause before using the export for analysis. Do not edit the master to force the check to pass.

Scope is the default local owner and local master. The audit does not accept a different owner's database. A zero balance gap establishes internal arithmetic consistency only. No financial treatment or analysis-ready workbook is published.
