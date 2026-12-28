# Phase 4 — Multi-sheet financial analyst

This is an additive feature for the existing Windows repository. It does not replace
agent.py, service.py, financial_agent_adapter.py, streamlit_app.py, or any vendored
AutoGen code. It does not implement the data-preparation agent.

## Install/run (PowerShell)

Run from the repository root using the existing checkout. The first command after setting PYTHONPATH runs synthetic tests. Launch Streamlit only with permission to discover local workbooks.

```powershell
$env:PYTHONPATH = "$PWD\src"
.\.venv_phase4\Scripts\python.exe -m unittest discover -s .\tests -p test_analysis_pipeline.py -v
.\.venv_phase4\Scripts\python.exe -m streamlit run .\src\financial_agent\ui\analysis_chat.py --server.address 127.0.0.1
```

Use the existing phase 4 virtual environment (pandas, openpyxl, Streamlit, AutoGen
AgentChat). The existing adapter accepts the new service because both implement
the asynchronous `process_question(question, approval_callback=None)` method.
If Streamlit is already running, stop the old instance with Ctrl+C first.
Keep the local Ollama server running. The default model is qwen2.5-coder:3b;
qwen3:4b is also selectable. The UI deliberately listens on localhost.

## Workflow

- All discovered approved workbooks are visible by default. Use **Available
  workbooks** to filter the dropdown, then **Select sheets** to select sheets
  across workbooks. Monthly Summary is the default sheet if available; choosing
  a workbook does not load its rows. Only selected sheets are loaded.
- The four approved files in `data/processed/` are:
  - `sbi_monthly_analytics.xlsx`: Monthly Summary, Category Breakdown, Daily
    Spending, Monthly Trends, Classification Coverage.
  - `sbi_master_transactions.xlsx`: Master Transactions, Source Coverage,
    Duplicate Review.
  - `sbi_categorized_transactions.xlsx`: Categorized Transactions, Monthly
    Categories, Needs Review, Overview.
  - `sbi_enriched_transactions.xlsx`: Enriched Transactions, Overview.
- Identical names such as Overview are distinguished by workbook path. The
  audit/overview sheets are for inspection, not an extra source of transaction
  totals. Running balances cannot be summed. Missing workbooks/sheets are not
  invented. New loan/fixed expense sheets are discovered under analysis_ready.
- Questions are converted locally to structured JSON plans. Only selected sheets
  are loaded, with read-only access. Only declared operations and fields are
  permitted. The executor uses pandas and Decimal, not arbitrary model code.
- Results show the source, row count, filters, value or table, group extrema
  when applicable, and a chart for simple grouped results. Inspect the plan
  and model metrics under the expander.
- Up to three previous successfully executed questions/plans are provided as
  short follow-up context within the same selection and model. Changing the
  selection switches conversation scope. Chat history is temporary in the
  Streamlit session, not persisted in SQLite or experiment logs.
- If the model's plan fails validation, there is one repair attempt.
- Workbook rows are not sent to Ollama. The prompt includes schema metadata,
  a bounded set of categorical values (month, category, spending_type), and
  the user's own questions and recent plans. The API is localhost-only.

## Try these examples

| Select | Ask |
| --- | --- |
| Monthly Summary | What is the total cash inflow across all months? |
| Monthly Summary | Which month recorded the highest recognized spending? |
| Daily Spending | Show the top five spending dates. |
| Category Breakdown | Show spending by category for a given month. |
| Monthly Trends | Which months had a spending spike? |
| Classification Coverage | Group debit amounts by spending type. |
| Monthly Summary + Daily Spending | Show monthly recognized spending and the highest five daily spending dates. |
| Monthly Summary + Master Transactions | Compare total cash inflow in each sheet separately. |
| Master Transactions + Enriched Transactions | Show the transaction row count in each workbook. |

The last question produces separate sourced analyses. The same transaction may
be represented in both sheets; adding those totals is prohibited. A follow-up
such as "Show only February 2026" is meaningful only if those dates exist in the
selected data; use months actually present in your local files.

## Contract for the future preparation agent

Publish analysis-ready Excel workbooks to `data/analysis_ready/`. A new workbook's
sheet names appear on the next refresh. Do NOT place raw bank statements there.
For safe financial aggregations, publish a sidecar with the same stem, for
example `loans.xlsx` plus `loans.schema.json`. Example sidecar (schema only,
no real loan figures):

```json
{
  "sheets": {
    "Loan Details": {
      "grain": "one row per loan at the same snapshot date",
      "description": "Verified outstanding principal by loan; same currency and snapshot",
      "columns": {
        "loan_name": {"unit": "text", "aggregations": []},
        "outstanding_principal": {"unit": "INR", "aggregations": ["sum", "min", "max"]},
        "interest_rate_pct": {"unit": "percent", "aggregations": ["min", "max"]}
      }
    }
  }
}
```

Supported units: INR, paise, count, percent, number, date, text, boolean,
unknown. Supported numeric aggregates: sum, mean, min, max. Percent cannot be
summed. Only declare sum when the grain and period make it additive. E.g. loan
snapshots with multiple dates must not be freely summed. Prepared worksheets
without a schema sidecar are still selectable, but only row counts and
filtered record listings are permitted. The preparation agent will be
responsible for consistent units, non-overlapping grains, valid keys and
reconciled totals. No workbook is created or altered by this feature.

## Limitations and checks

- The built-in metadata assumes the named monetary columns in the existing
  processed workbooks are INR, as expected from the existing transaction
  pipeline. Confirm that assumption against its generator before relying on
  real-data totals. The meaning of excluded_outflows was not provided, so
  numeric aggregation is disabled for it.
- Inflow is not income. Unclassified and excluded outflows are not necessarily
  expense. Income and loan/fixed expense facts require the relevant prepared
  data. The app cannot manufacture such findings.
- Multi-source questions yield separate figures; joins, arbitrary formulas,
  forecasting and cross-sheet reconciliation are not implemented.
- This is a prototype: maximum 16 selected sheets, 100,000 rows/100 columns per
  sheet, six queries per plan and 60 returned rows/groups per query. Select only
  relevant sheets if the local model cannot handle the combined schema.
- The model can still misunderstand wording; inspect the evidence and filters.
  Clarifying text is model-generated, while calculated values and highlights
  are deterministic. There is no automatic classification/skill approval.
- Tests use generated temporary workbooks and mock planner responses, not
  your bank data. No live Streamlit or Ollama session was available in the
  build environment. Run the supplied test and app locally for end-to-end
  acceptance.
