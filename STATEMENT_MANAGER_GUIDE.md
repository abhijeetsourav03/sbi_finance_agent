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

Keep that window open. If a browser tab does not open, visit [Statement Manager](http://127.0.0.1:8501) or use the address shown in PowerShell. Expand the left sidebar to switch screens. For first-time installation, see [setup](SETUP_AND_IMPORT.md#startup-and-import).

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
| Exact | One eligible SBI row and one payment agree on date, amount and direction. References can differ. If either side has several candidates, the app checks references first, then payment details. Use **Inspect SBI ledger and linked evidence** for details. |
| Probable or Ambiguous | Open **Review possible matches**. Compare the references and original statement. Choose **Verified observation** and **Confirm match** only when certain. Leave unresolved choices open. |
| Confirmed | You approved the link. Use **Undo last confirmation** if necessary. |
| Unmatched | The SBI payment remains in the report without added details. |

For example, if two payments of INR 500 occurred on the same day, compare their reference numbers before linking them. A payment app entry with no SBI movement adds no money to the ledger. A payment processor name alone cannot tell you what you bought.

If the same payment appears in multiple apps, expand **Inspect combined sources** when available. A vertical bar separates different values in the ledger. Check the original records for the source of each detail. Two different account endings require a decision. You can leave the export selection empty to work from SBI alone.

### Review the payment details

The group table and amount-split previews show the original **SBI description**, linked **UPI description** and **SBI meaning** side by side. **Party** uses the linked merchant or counterparty when available, then SBI party text. **UPI description** stays blank without a linked description. See **Review possible matches** for unconfirmed candidates.

## 5. Categorize similar transactions

After comparing transactions, open **Review automatically categorized transactions**. The app checks payment tags and your approved examples. For rows that still need a category, it also looks for the same party across groups in the current comparison. It keeps credits separate from debits. A consistent tag on another debit can suggest a category. Check the reason and description. A tag can be too broad, even when the payment match is exact.

Recognized debit merchants receive a provisional category automatically during comparison. The [merchant dictionary](src/statement_manager/merchant_categories.json) covers 48 categories. It checks complete names first, then business endings such as Pharmacy, Supermarket or Veterinary Clinic. Specific provider tags and your approved decisions take priority. Generic tags such as Miscellaneous, Other or Uncategorized stay in the source data while the app checks for a more specific suggestion. If no evidence is available, the row stays open for review. A category you saved as Miscellaneous stays on that transaction and is never copied to other payments. For example, Zepto, Blinkit and Swiggy Instamart suggest **Groceries**, Swiggy suggests **Food delivery**, Uber suggests **Transportation** and Netflix suggests **Entertainment**. Look for **Merchant dictionary** in the suggestion reason. A recognized SBI party can supply a suggestion even when **UPI description** is blank. This leaves the match status unchanged. Review and approve the category or enter your own.

The app can also suggest categories for merchants outside the dictionary. It checks [transaction wording and merchant codes](src/statement_manager/transaction_categories.json) when those fields are available. For example, a linked debit with merchant code 5912 can suggest Pharmacy even if the shop name is unfamiliar. An explicit salary credit, cash withdrawal, credit card payment or loan repayment can receive a suggestion without a UPI match. The **Reason** column identifies the evidence. A category is a review label. A cash withdrawal does not say what the money was spent on, and a loan disbursement does not establish income.

For unfamiliar businesses, select **Check unfamiliar debit parties with local AI**. This option appears only when there are eligible names. It runs the installed Ollama model on distinct names in batches. It can take several minutes on a large comparison. The model sees names only. A name might be abbreviated or refer to more than one business. Verify every suggestion before saving. Unclear names may stay blank. To choose a different installed model, set the STATEMENT_PARTY_MODEL environment variable before starting the app. The default is qwen3:4b.

1. Turn on **Review transaction groups** under **Categorize similar transactions**. The largest groups appear first. Money received and money sent appear separately.
2. Pick a group. To review suggestions across payees, turn on **Group suggestions by category**. Turn it off to see groups without suggestions. Check the date range, total and **UPI description**. Linked Paytm payments use the original Paytm wording for grouping, ignoring differences in spacing and capitalization. Other apps show the linked UPI description. A familiar name may cover several purposes.
3. Only uncategorized rows start selected. For example, if nine of ten payments were for groceries and one was a gift, remove the gift from **Apply to these SBI rows**. Check the selected amount.
4. If every selected row has the same suggestion, click **Approve suggested category** to accept it. Start typing in **Category** to filter your saved labels. Pick a suggestion or enter a new label such as Groceries and press Enter. The amount split uses the same searchable field for each group. When a valid category and at least one row are selected, keyboard focus moves to **Save category**. Press Enter again or click the button to save. The gift stays available for separate review. You can leave uncertain groups blank.
5. To change a decision, enable **Include previously categorized transactions** and use **Filter by current category**. Type part of the old label, such as **misc**, then select its exact spelling. Choose **Payment direction** to see credits or debits across merchants. No rows start selected in this filtered view. Under **Apply to these SBI rows**, select only the payments to change. In **Category**, choose a saved label or enter a new one and click **Save category**. You can overwrite the old category directly. **Clear selected categories** removes the label instead.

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

### Recognizing stock brokers

In **Review transaction groups**, look beside **Party** for **Broker platform**, **Associated broker entity** and **Broker evidence**. The same fields appear in newly built **Enriched Transactions** workbooks. The original descriptions stay intact.

For example, [Groww's investor charter](https://resources.groww.in/wp-assets/documents/Investor_charter_Jun_2025.pdf) identifies Nextbillion Technology as the former name of Groww Invest Tech. A statement showing Next Billion Tech Pvt Ltd can therefore point to Groww. A shortened name such as GROWW IN appears as a possible match. Check your broker ledger or contract note to distinguish funding, purchases, charges and withdrawals. A broker credit alone cannot establish investment profit.

The [broker dictionary](src/statement_manager/brokers.json) lists 29 platforms, associated companies, aliases and public sources. Its coverage is limited to the listed names and spelling variants. Conflicting broker names are flagged for review. Platform identification leaves saved categories unchanged.

### Reading SBI abbreviations

In **SBI enrichment**, turn on **Review transaction groups**. Read **SBI meaning** for the expanded codes and **Review guidance** for clues and uncertainties. Scroll right for SBI and UPI references, payment details, branch and source information, category evidence and matching reasons. Date and amount stay visible in the main table. Double-click a cell to read long text. Only **Apply to these SBI rows** controls which rows receive your category.

After **Compare transactions**, open **Inspect SBI ledger and linked evidence**. Add **SBI narration reference** under **Filter columns** to see entries carrying the same reference. The original **SBI reference** field can be empty even when a number appears in the narration. Compare dates, amounts and directions before interpreting any relationship. The payment app can show a different number.

Use **Column guide** for meanings. The ledger shows SBI party text, narration reference and remarks. Rebuild and download the workbook to include the new columns. Existing reports stay unchanged.

| Code | How to read it |
|---|---|
| WDL TFR / DEP TFR | Withdrawal by transfer / deposit by transfer |
| DR / CR | Debit / credit |
| UPI | Unified Payments Interface |
| NEFT / IMPS | National Electronic Funds Transfer / Immediate Payment Service |
| CBDC | Central Bank Digital Currency, the RBI's Digital Rupee. |
| CBDC LOAD / REDM | A debit with LOAD suggests funding a wallet. A credit with REDM suggests redeeming wallet funds. Check your [Digital Rupee wallet](https://rbi.org.in/SCRIPTs/FAQDisplay.aspx?Id=169) history and confirm ownership before choosing an internal transfer. |
| ATM WDL | Automated teller machine withdrawal |
| REF/CR | Credit carrying REF. Verify the purpose independently. |
| DRC / CEMTEX | Exact SBI meaning unverified. Retain the source wording. |

SBI can shorten names, addresses and remarks. Treat them as clues. The branch printed after AT does not establish where you made a purchase.
