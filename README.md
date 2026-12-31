# SBI Finance Agent

## Use Statement Manager on Windows

Open PowerShell, paste these two lines and keep that window open.

~~~powershell
Set-Location D:\sbi_finance_agent
.\.venv\Scripts\python.exe -m streamlit run statement_manager.py --server.address 127.0.0.1 --browser.gatherUsageStats=false
~~~

Open [Statement Manager](http://127.0.0.1:8501) or the address shown in PowerShell. Use your usual owner profile to recover saved decisions.

1. **Add statements if needed.** In **Statement Manager**, choose a provider and payment profile. Upload the files, check the preview and import. Skip files already imported. Have your prepared SBI master ready.
2. **Compare.** In **SBI enrichment**, choose the UPI exports for your account, confirm the selection and click **Compare transactions**. The local workspace offers the prepared SBI master automatically. Use the same sources and filters to recover confirmed matches.
3. **Review.** Check possible matches. Open **Review transaction groups**, compare the SBI and UPI descriptions and remove exceptions under **Apply to these SBI rows**. Approve a suggestion or start typing in **Category**. Choose a saved label or enter a new one such as `Metro | Travel`. Press Enter when **Save category** has focus. Use **Split by amount** for two different labels.
4. **Correct a label.** Turn on **Include previously categorized transactions**, filter by current category, select the rows and save a replacement or clear them. If every row already has a category, skip straight to export.
5. **Export.** Click **Validate and build workbook**, then **Download enriched workbook**. Keep a dated copy. The optional local copy in `data/processed/` never overwrites a file. Use **Enriched Transactions** for totals and check **Reconciliation Summary** and **Validation Report**.

Saved labels stay on this computer. Rebuild Excel after changes. Press Ctrl+C in PowerShell to stop the app.

[Check your exported categories](CATEGORY_AUDIT.md) / [First-time setup](SETUP_AND_IMPORT.md#startup-and-import) / [Operating guide and backup](STATEMENT_MANAGER_GUIDE.md) / [Categorization architecture](CATEGORIZATION.md) / [Phase history](PHASE_2_1.md) / [Legacy pipeline](SETUP_AND_IMPORT.md#legacy-gmail-and-sbi-pipeline)
