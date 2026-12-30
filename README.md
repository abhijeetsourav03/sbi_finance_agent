# SBI Finance Agent

## Start here

**[How to use Statement Manager on Windows](STATEMENT_MANAGER_GUIDE.md)** walks you through opening the app, adding statements, comparing payments and saving a new Excel report. Start here if you already have your SBI master workbook.

**[Phase 2.1 technical record](PHASE_2_1.md)** covers the branch history, local AI, storage, matching rules, validation and known limits. [Where the data goes](PHASE_2_1.md#storage-and-recovery) explains SQLite, the processed folders and the synthetic demo.

**Save your results before closing the app.** Comparing payments displays a preview. Choose **Validate and build workbook** and then **Download enriched workbook**. Keep a dated copy. The app leaves existing reports untouched.

## Phase 2.1 Statement Manager

### Adaptive document review

Use the [startup command](#startup-and-import) below. Upload a synthetic or local statement, choose the provider and profile and select the file in import history. Use **Other** for an unfamiliar provider. A provider selection supplies provenance. Check the proposed document type and provider against the source.

1. For an unfamiliar table, enable **Adaptive document review**. Inspect the worksheet labels, proposed headers and masked sample shapes. Approved layouts are tried locally first.
2. If needed, choose an installed Ollama model and **Discover with local Ollama**. The default model comes from STATEMENT_MODEL or qwen2.5-coder:3b. Only loopback is supported. Keep clarifications free of personal details. Discovery is explicit and manual settings remain available.
3. Review each column, including positive versus negative amounts, date order, currency unit and the rows outside the table. **Correct extraction settings** accepts versioned JSON. Indices start at zero. Use extra for unmapped columns. Clear ambiguities only after resolving them. Never infer a sign convention from a credit or debit total alone.
4. Compare the preview with the original, confirm the sign convention when applicable and choose **Approve layout and import**. A limited result lacks some independent evidence. An error blocks approval. The original file stays archived.
5. Open **Learned schemas** for versions, validation and usage. Download the normalized Excel or CSV in import history. To correct an active import use **Review or correct the imported configuration**. A successful replacement preserves earlier workbooks and configuration versions.

The [baseline](ADAPTIVE_BASELINE.md) and [live experiment](ADAPTIVE_EXPERIMENT.md) describe measured results. Run the synthetic experiment with .\.venv\Scripts\python.exe adaptive_experiment.py. It simulates a reviewer and never uses your statements.

### Categorize similar payments

Open **SBI enrichment**, confirm the account selection and click **Compare transactions**. You can leave the UPI selection empty to review the master alone. Check **Review automatically categorized transactions** for provisional labels and their evidence. Turn on **Review transaction groups**. Use **Group suggestions by category** to review across payees and **Approve suggested category** to accept a shared suggestion. Select a group, check the total and remove exceptions from the selected SBI rows. Type a new category or pick a previously used one, then choose **Save category**. Enable **Include previously categorized transactions** to correct or clear labels. [Detailed steps](STATEMENT_MANAGER_GUIDE.md#5-categorize-similar-transactions)

For different labels above and below a rupee cutoff, use **Split by amount** in a selected group. [Review and save both categories](STATEMENT_MANAGER_GUIDE.md#give-smaller-and-larger-payments-different-categories).

The same payment can appear in several exports. When the reference, date, direction and amount agree, the app combines complementary details. Check **Source differences** and the individual records under **Inspect combined sources**. Match worksheets show the original evidence rows. Use only **Enriched Transactions** for ledger totals.

### SBI enrichment

Start the app with the command below and select **SBI enrichment** in the sidebar. The local workspace offers data/processed/sbi_master_transactions.xlsx. Other workspaces require an uploaded master. Optionally select one copy of each UPI export for the account. Choose imported files for named profiles or recognized folder files for comparison without creating an import. Skip ancillary Takeout CSVs. Confirm the account selection and click **Compare transactions**.

Review possible matches before confirming them. Account suffix filtering only helps where the payment instrument identifies an account. Existing archived observations retain their original fields. A folder file matching a confirmed import uses the imported profile and records. Confirmations and undo events persist for the same owner, workbook bytes, source selection and account filter.

**Validate and build workbook** creates a downloadable reconciliation report. The default local workspace can also save data/processed/sbi_enriched_transactions.xlsx once without overwriting any existing file. Check the Validation Report for discontinuities in the original running balance. SBI supplies every ledger row and all amounts. Only exact or confirmed links add UPI details for later categorization. Review probable and ambiguous links against their SBI rows. Unmatched SBI transactions stay in the ledger. Extra UPI records, including held and duplicate rows, require no enrichment review and appear only at intake.

If the app reports an invalid amount, check the indicated row and debit, credit or balance column in Master Transactions against the statement. Numeric Excel cells can contain extra digits from the original workbook writer. The reader accepts these only when serializing the exact two-decimal amount with the legacy writer reproduces the stored token. The Validation Report lists each such cell. Text amounts do not receive this exception. The original file stays unchanged.

### Processed statements

Select the original file or its imported entry. **Processed statements** shows the source, storage method, reuse status, record count and any generated workbook path.

- Every confirmed import, including CSV and XLSX, creates a separate normalized Excel workbook under the provider processed folder. A folder-only CSV or XLSX comparison uses SQLite without creating an import.
- PDF and HTML statements produce a verified workbook in the provider's processed folder, for example data/statement_manager/upi/google_pay/processed/. Owner and profile subfolders keep extractions separate. The source picker skips processed folders.
- The application checks the source SHA-256 and reuses validated records across restarts. Changed input is processed again. Missing or edited extracted workbooks are rebuilt from approved records or the original source. The outer data/processed directory is for consolidated SBI outputs.

### Inspect the SBI ledger

After **Compare transactions**, expand **Inspect SBI ledger and linked evidence**. Hover over a header or open **Column guide** for definitions. Use **Filter columns** to add any column. Choose one or more values per dropdown, including **(Blanks)** for missing entries. Multiple values within one column are alternatives. Rows must satisfy every active column filter.

For example, choose **Debit** under Direction and **PhonePe** under UPI app, then enter a minimum amount in rupees. The date and amount limits are inclusive. Search and sorting apply across all pages. Debit and credit totals reflect the filtered view. Each balance remains the original SBI balance. **Clear filters** restores the full view. The workbook always includes all SBI rows.

### Google Pay statement PDFs

Select Google Pay and the payment profile, then upload a text PDF or use **Review folder files**. The verified Google Pay PDF layout opens directly without a model call. For an unfamiliar repeated payment layout, click **Preview PDF with local Qwen**. Run Ollama locally with qwen2.5-coder:3b available. Only masked field types and positions are sent to the loopback model. Review the table, page numbers and column positions. **Download extracted payments** exports a separate Excel table. **Import** approves the layout for the selected owner, provider and profile. Matching subsequent PDFs reuse it without asking Qwen again.

For one-off comparisons select the folder PDF in SBI enrichment and click **Compare transactions**. If the app needs a layout suggestion, choose **Use local Qwen and compare** on the same screen. This saves the validated rows for this file. Approving a template for other files requires an import. Select the imported copy instead to use the approved records.

Supported payment blocks have a Date & time / Transaction details / Amount header, date, time, activity, reference, instrument and INR amount, plus printed Sent and Received totals. Python checks both totals and each row before import. Scans, encrypted PDFs, missing summaries and different payment structures need a supported export or further adapter work.

### Startup and import

From the repository root, start the manager with the existing local Python environment.

```powershell
.\.venv\Scripts\python.exe -m streamlit run statement_manager.py --server.address 127.0.0.1 --browser.gatherUsageStats=false
```

For a fresh environment, install requirements-manager.txt first. The app uses Streamlit, openpyxl, PyMuPDF and Pydantic. SQLite ships with Python. Keep the app on localhost. Only import trusted files. The app lists the selected UPI drop folder in the default local workspace. It does not scan SBI workbooks or require Gmail credentials.

1. Choose a provider and account alias. Select **+ New profile** to name an old account or mobile profile. Avoid typing private account numbers. The provider and profile apply to the whole upload batch.
2. Choose multiple files from any folder. Click **Save files for review**. Originals go into the provider archive automatically. Re-uploading the same bytes under any filename in this workspace shows the original entry.
3. Open each archived statement. Check its sheet, header row, source units, date order and mapped fields. The basic mapper imports one selected table. Use adaptive review to describe multiple transaction tables or export them separately. Unrecognized columns can be assigned manually.
4. Check the normalized records. **Import records** saves the entire selected table after validation. Invalid rows block the whole import. You can save the validation report or adjust mappings. Read failures stay in history.
5. Inspect date spans and overlaps in **Coverage and overlaps**. No financial totals are calculated at this stage.

### Use statements already copied to provider folders

Run the default `local` workspace. Select a provider, then set the intended payment profile, using **+ New profile** for historical accounts. In **Files in this provider folder**, choose a source subfolder and select files for that profile. Click **Review folder files**. Original files stay in place. SHA-256 checks also cover files previously uploaded through the file picker. Select each archived file in **Import history**, review the normalized preview and click **Import** to save observations.

* **Google Pay** - select My Activity HTML in each export folder separately. The app reads payment activity as text locally without rendering the HTML. Product, memo and reward CSVs are supporting files. Their rows are excluded from payment counts. For a flat JSON array, use direct upload.
* **Paytm** - select the XLSX exports. The transaction worksheet is identified by its complete header. Unsigned holds, releases and self-transfers are retained for separate review.
* **PhonePe** - choose the transaction CSV. Source row numbering includes the preamble. Recognized footer text is preserved with the original.
* **Navi** - choose the text statement PDF. This adapter requires the observed headings, positions, transaction ID and payment wording.
* **BHIM and CRED** - use generic readers with adaptive review or manual mapping. Dedicated formats still need real sample validation.

Folder discovery runs only for the default local owner and excludes managed archive folders. Other workspaces can use direct uploads. Review results before importing. Observations may include failed or pending payments, duplicates across statements and missing statuses.

### Reuse an approved layout

The manager checks up to 30 opening rows for a likely header, then matches familiar labels locally. Check the suggested row and mappings. In a valid preview, select **Remember these mappings, units and date order** before importing. The choice is optional, and previous imports are not silently promoted into templates.

For the same owner, provider, profile and file type, a future file with the same headings can reuse this layout even if columns move. New or removed labels require another review. Correct a saved layout by adjusting the mapping on a new file and opting in again. Files with blank or repeated labels remain manual. Always confirm the preview, especially if the provider changed the meaning of a field without renaming it.

**Optional local AI help** appears for eligible unfamiliar labels. Check the header row, select only non-sensitive column names and click **Ask local Ollama once**. Selected labels include up to three aligned masked examples. This uses a locally installed `qwen2.5-coder:3b` on loopback. Review the suggestion and set the fields yourself. There is no automatic AI request, cloud fallback or requirement to install Ollama.

### Try the synthetic example

Set a separate workspace before launching the command above with `$env:STATEMENT_OWNER = "demo"`. Download the synthetic CSV from the sidebar and upload it as a test. Expect two records from 1 to 10 April 2025, a debit of ₹10.09 and a pending credit of ₹3.00. Upload the same file again and verify the count stays at two. Stop the server with Ctrl+C and remove the temporary setting with `Remove-Item Env:STATEMENT_OWNER` before starting your own workspace. The default owner is `local`.

### Accepted formats

UTF-8 CSV, XLSX, simple HTML tables, flat JSON arrays and simple text PDFs with a consistent single table per page. Direct upload is available for JSON. Adaptive review also supports signed amounts. Image-only pages can attempt local English OCR for clearly delimited tables when Tesseract data is installed. Complex scans, encrypted files and unstructured pages need a different export. The generic reader requires a date plus either direction and positive amount or separate debit and credit columns. Date order supports ISO, DMY and MDY with optional 24-hour time. Amounts must be INR with up to two decimals or integer paise. Maximum upload is 20 MB per file, 50,000 rows, 150 columns and one million cells per table. Provider readers cover only the export layouts described above.

Run the synthetic suite with `.\.venv\Scripts\python.exe -m pytest tests -q`. See [the audit and plan](TASKS.md) and [handover](PROJECT_HANDOVER.md).

## Legacy Gmail and SBI pipeline

The original instructions below describe the intended workflow. The current checkout has known extraction and master-builder issues listed in TASKS.md. The Statement Manager runs independently.

Automatically fetch SBI bank statements from Gmail, decrypt and validate Excel files, consolidate transactions, and prepare a master workbook for human review.

## 1. Setup

Activate the virtual environment:

```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
pip install -r requirements.txt
pip install -r requirements-v2.txt
```

Configure `.env`:

```env
GMAIL_QUERY="from:yonobysbi@alerts.sbi.bank.in has:attachment {filename:xlsx filename:xls filename:csv}"

SBI_EXCEL_PASSWORD_1="your_password_1"
SBI_EXCEL_PASSWORD_2="your_password_2"
```

Gmail API credentials must already be configured for the Gmail fetcher. On first use, complete the Google OAuth authorization if prompted.

## 2. Processing Flow

```text
Gmail Inbox
    |
    v
Fetch SBI Statement Attachments
(src/main.py)
    |
    v
Encrypted SBI Excel Statements
(data/statement_manager/banks/sbi/gmail/)
    |
    v
Excel Decryption
(src/excel_reader.py)
    |
    v
Transaction Extraction & Validation
(src/sbi_transaction_extractor.py)
    |
    v
Master Transaction Consolidation
(src/master_transaction_builder.py)
    |
    v
Human category review
(statement_manager.py, SBI enrichment)
    |
    v
Enriched Transactions with your categories
(downloaded workbook)
```

## 3. Run the Pipeline

Run these commands from the project root, in order.

**Step 1 — Fetch SBI statements from Gmail**

```powershell
python -m src.main
```

Downloads matching Gmail attachments into `data/statement_manager/banks/sbi/gmail/`. This dedicated folder is separate from manual Statement Manager imports. Downloading does not automatically parse or insert statements into SQLite. Attachment keys and saved paths remain in `data/manifest.json`.

The old `STATEMENTS_DIR=data/raw_statements` value automatically redirects to the new default. Other custom paths still take precedence. The SBI Excel readers and master builder share this setting.

For older checkouts with manifest-tracked files still in `data/raw_statements/`, stop the fetcher before running `python -m src.gmail_storage` once. This command targets the default path, requires same-volume hard-link support, checks sizes and collisions, and leaves unrelated files alone. The migration is already complete on this workstation.

**Step 2 — Generate master transactions**

```powershell
python -m src.master_transaction_builder
```

Decrypts statements, extracts and validates transactions, and consolidates overlapping statements.

Output: `data/processed/sbi_master_transactions.xlsx`

**Step 3. Review the master and export your decisions**

Use [Statement Manager](STATEMENT_MANAGER_GUIDE.md) to compare payment exports, assign categories to selected groups and download the enriched workbook. The older keyword categorization command has been retired. Existing files remain unchanged.

Keep credentials, original statements, the local database and generated workbooks private.
