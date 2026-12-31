# Statement Manager on Windows

Use this guide to add details from payment apps to your SBI transactions. You will finish with a separate Excel report. Your SBI master stays unchanged. You choose the categories. The app groups similar transactions to save you time.

## 1. Get ready

You need the prepared SBI master workbook and, for extra detail, payment history exports for that account. Keep the original downloads. You can select them directly from Downloads. No phone connection or notifications are needed.

If your statements already appear in **Import history** with the status **Imported**, go straight to step 4. If you have only raw bank statements, you still need a prepared workbook containing the **Master Transactions** sheet. Saving a raw file here does not build that workbook.

## 2. Open the app

On the computer where the project is already installed, open Windows PowerShell. Copy both lines below, paste them into PowerShell and press Enter.

~~~
Set-Location D:\sbi_finance_agent
.\.venv\Scripts\python.exe -m streamlit run statement_manager.py --server.address 127.0.0.1 --browser.gatherUsageStats=false
~~~

Keep that window open. If a browser tab does not open, visit [Statement Manager](http://127.0.0.1:8501) or use the address shown in PowerShell. Expand the left sidebar to switch screens. For first-time installation, see [setup](README.md#startup-and-import).

## 3. Add your payment statements

1. Open **Statement Manager**. Choose the payment app under **Provider**. Use **Other** for an unfamiliar app.
2. Choose **Payment profile or account**. Use **+ New profile** for an older number. A nickname such as Old phone is enough. Use separate batches for different profiles.
3. Select one or more files from your computer and choose **Save files for review**. If you already copied them into a provider folder, use **Review folder files** instead. An identical file takes you back to the existing entry, even if renamed.
4. In **Import history**, open each **Archived statement**. Check the date range and number of payments. Compare a payment you sent and one you received against the original. Check that the rupees, dates and reference numbers match.
5. If the preview looks right, click **Import** with the displayed record count. Repeat for each file. Saving a file for review alone does not finish the import.

### If the app cannot read a new layout

Turn on **Adaptive document review**. If the app already knows the layout, inspect the preview. Otherwise choose **Discover with local Ollama** if the local AI is installed. Describe the layout if necessary, for example ?Money out means I paid someone.? Keep names and account details out of this box.

Check the suggested fields and which sign means money left the account. A warning about reversed signs means the first suggestion disagreed with the statement totals. Verify it yourself before ticking the box. **Limited** means the app could not independently check everything. If you are unsure, leave the file in review. If correct, choose **Approve layout and import**. **Learned schemas** lists the layouts saved for future statements.

If a file is rejected, check that you chose the right sheet and date format. Try a CSV or Excel export from the payment app if a PDF is unreadable. An error does not mean the payment has been lost from SBI.

## 4. Compare with SBI

Enter amounts and thresholds in rupees. The app compares integer paise internally, so INR 10.09 and INR 10.10 are one paise apart. A missing payment direction still needs separate evidence.

1. Choose **SBI enrichment**. Check the displayed master file. Normally it is data/processed/sbi_master_transactions.xlsx. To use a different prepared master, upload it here.
2. Under **UPI exports for this SBI account**, select one copy of each relevant statement. Prefer the imported entry with your profile name. Avoid selecting both the folder copy and the imported copy.
3. Optionally enter the last four account digits. This helps only when the payment app identifies the account. Check your selection, tick the confirmation box and click **Compare transactions**.
4. Expand **Inspect SBI ledger and linked evidence**. Read **UPI description** beside the date. Check unconfirmed candidates in **Review possible matches**. The exported **Enriched Transactions** sheet shows **UPI description** immediately after the original SBI columns. Open **Column guide** for definitions. Use **Filter columns** to narrow results by app or match status. **Clear filters** restores all rows. Filters do not change the saved report.

Paytm sometimes lists **Transferred to Self** without a plus or minus sign. These rows stay on hold at import. During **Compare transactions**, the app uses the direction from SBI only when the date, amount and reference identify one SBI row. The **Processed statements** panel reports how many directions were resolved. Look for **Transferred to Self** in **Review transaction groups**. Existing files work without another upload. Blocked and released funds stay on hold.

| Match | What to do |
|---|---|
| Exact | One eligible SBI row and one payment agree on date, amount and direction. References can differ. If either side has several candidates, the app checks references first, then payment details. Check **Transaction evidence** for differences. |
| Probable or Ambiguous | Open **Review possible matches**. Compare the references and original statement. Choose **Verified observation** and **Confirm match** only when certain. Leave unresolved choices open. |
| Confirmed | You approved the link. Use **Undo last confirmation** if necessary. |
| Unmatched | The SBI payment remains in the report without added details. |

For example, if two payments of INR 500 occurred on the same day, compare their reference numbers before linking them. A payment app entry with no SBI movement adds no money to the ledger. A payment processor name alone cannot tell you what you bought.

If the same payment appears in multiple apps, expand **Inspect combined sources** when available. A vertical bar separates different values in the ledger. Check the original records for the source of each detail. Two different account endings require a decision. You can leave the export selection empty to work from SBI alone.

### Inspect the evidence before deciding

Under **Review transaction groups**, choose **Inspect transaction evidence** for a group with multiple payments. For a single payment, its evidence is already selected. Open **Transaction evidence** to see the original SBI narration and complete bank row. The panel opens automatically for unlinked rows.

The group table and amount-split previews show every **Enriched Transactions** column in workbook order. Scroll horizontally or expand the table. The original SBI narration appears in **details**. Linked payment text is in **UPI description**. Check **Match** and **Evidence** for reconciliation and **Category evidence** for the suggestion. Amounts are shown in rupees. Unconfirmed payments stay out of the workbook columns and can be inspected separately under **Transaction evidence**.

Look for **Possible refund** in **Similar transactions**. When a group contains flagged credits, **Review clue** appears before the workbook columns. Select a flagged credit to compare it with earlier SBI debits of the same amount on the same day. The app checks for a shared UPI reference or matching SBI party, bank code and UPI address fragment. The comparison shows every qualifying debit, including previously categorized ones. It can miss partial or later refunds. A clue never confirms a refund, changes the UPI match or adds the debit to the credit selection.

The selected payment's match reason appears below the table. Choose a row under **Inspect transaction evidence** when a group contains several payments. Expand **Transaction evidence** to see how many eligible payments remained after each check. The counts start with normalized payments from the selected statements. Rows held at intake may be absent. The first zero shows where the search stopped. A reference difference can appear in the source comparison even if the payment was unique and required no tie-break.

Read the **Relation** and **Checks** columns. Exact and Confirmed rows supply linked details. Unconfirmed candidates need separate match review. **Context only** rows share a reference or the same date and amount, possibly with different directions, references or statuses. This can include a payment already linked to another movement. Other SBI entries with these overlaps appear separately. Use these records to decide for yourself. They do not change the match, category or totals.

Choose **Inspect UPI source record** for the individual normalized fields, source file, sheet and row. Expand the original cells for imported payments. For a folder comparison use **Read original folder row** while the unchanged file is available. Only records in the current comparison are inspected. A missing source may require checking the original export.

## 5. Categorize similar transactions

After comparing transactions, open **Review automatically categorized transactions**. The proposed labels come from the payment app or from your approved examples in the same group. Check the reason and description. A tag can be too broad, even when the payment match is exact.

1. Turn on **Review transaction groups** under **Categorize similar transactions**. The largest groups appear first. Money received and money sent appear separately.
2. Pick a group. To review suggestions across payees, turn on **Group suggestions by category**. Turn it off to see groups without suggestions. Check the date range, total and **UPI description**. Linked Paytm payments use the original Paytm wording for grouping, ignoring differences in spacing and capitalization. Other apps show the linked UPI description. Use **Transaction evidence** to inspect the payment notes, bank row and UPI records. Inspecting a row leaves the category selection unchanged. A familiar name may cover several purposes.
3. Only uncategorized rows start selected. For example, if nine of ten payments were for groceries and one was a gift, remove the gift from **Apply to these SBI rows**. Check the selected amount.
4. If every selected row has the same suggestion, click **Approve suggested category** to accept it. To replace it, under **What category do these transactions belong to?**, type Groceries and press Enter. If you have already used that label, you can choose it under **Reuse a saved category**. Click **Save category**. The gift stays available for separate review. You can leave uncertain groups blank.
5. To change a decision, enable **Include previously categorized transactions**. Select just the rows to change. Save a replacement label or choose **Clear selected categories**. A label never applies automatically to future payments.

For a group such as **Paid to Bengaluru metro**, type **Metro | Travel**. The name before the bar is the subcategory. The name after it is the main category. Check the preview before saving. Filter **Main category** by Travel for all travel payments or **Subcategory** by Metro for just metro payments. A single label such as Groceries needs no bar.

Look for **Your category** in the ledger and in the newly built Excel report. The app remembers decisions for unchanged SBI rows when you add more payment exports.

### Give smaller and larger payments different categories

1. Select a group under **Review transaction groups**. Remove exceptions in **Apply to these SBI rows**.
2. Turn on **Split by amount**. Enter a rupee amount such as 500 or 500.50.
3. By default, payments up to and including 500 go in the lower group and payments above 500 go in the higher group. Tick **Put payments exactly at the threshold in the higher group** to include 500 with the larger payments instead.
4. Check both lists, counts and totals. Choose a saved category or type a new one for each group. Both groups need at least one payment.
5. Click **Save both categories**. Both decisions are saved together. The cutoff applies only to this selection. It does not create a rule for future payments.

If the amounts are identical, turn off the split and select the intended rows manually. To revise a saved split, enable **Include previously categorized transactions** and explicitly select the rows to change.

## 6. Save and check the result

**Compare transactions** gives you a preview. Take these steps to keep a report.

1. For an optional local copy, tick **Also save a separate copy in data/processed (never overwrite)** before building. This option is available in the default local workspace.
2. Click **Validate and build workbook** and then **Download enriched workbook** before leaving the screen. Find it in your browser downloads. Give it a dated name such as sbi_enriched_2026-12-30.xlsx.
3. If the app says a report already exists, the old file is still there. Use the download button for the new one. Opening the old file will not show the latest changes.
4. Open **Enriched Transactions** for all SBI rows. Compare the row count, debit and credit totals and closing balance in **Reconciliation Summary** against your master. Check **Validation Report** for balance gaps. Resolve differences before relying on the result. If you see only **Enriched Transactions** and **Overview**, open the newly downloaded report instead.

Changes after a download require building and downloading another copy. When finished, return to PowerShell and press Ctrl+C.

## What should I keep?

- **data/processed** holds the SBI master and any separately saved SBI report. Keep your dated downloads too.
- **data/statement_manager** holds original imports, standardized copies, learned layouts and saved decisions. Leave the long folder names alone. Open **Processed statements** after comparison to see which files were used.
- **data/adaptive_demo** is for developer experiments with made-up payments. You do not need to open it or select anything from it.

For a backup, close the app and copy the master, the whole statement_manager folder, original folder-only exports and saved reports to a private location. Keep financial workbooks and backups off shared drives. [Technical storage details](PHASE_2_1.md#storage-and-recovery)

### Reading SBI abbreviations

After **Compare transactions**, open **Inspect SBI ledger and linked evidence**. Add **SBI narration reference** under **Filter columns** to see entries carrying the same reference. The original **SBI reference** field can be empty even when a number appears in the narration. Compare dates, amounts and directions before interpreting any relationship. The payment app can show a different number.

Use **Column guide** for meanings. The category group shows SBI party text, narration reference and remarks. **Transaction evidence** shows the remaining parsed fields alongside the original. Rebuild and download the workbook to include the new columns. Existing reports stay unchanged.

| Code | How to read it |
|---|---|
| WDL TFR / DEP TFR | Withdrawal by transfer / deposit by transfer |
| DR / CR | Debit / credit |
| UPI | Unified Payments Interface |
| NEFT / IMPS | National Electronic Funds Transfer / Immediate Payment Service |
| ATM WDL | Automated teller machine withdrawal |
| REF/CR | Credit carrying REF. Verify the purpose independently. |
| DRC / CEMTEX | Exact SBI meaning unverified. Retain the source wording. |

SBI can shorten names, addresses and remarks. Treat them as clues. The branch printed after AT does not establish where you made a purchase.
