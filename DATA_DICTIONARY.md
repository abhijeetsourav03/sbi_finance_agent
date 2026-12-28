# Financial data dictionary — observed schemas and proposed contracts

This is a schema-only handover. Inventory below is from the user's PowerShell output for processed workbooks. It contains no actual transaction rows, balances, merchant data or personal identifiers. Confirm current schemas and types locally; observed pandas types are not authoritative business semantics. Do not print actual rows to a cloud coding agent.

The M1 synthetic suite exercised discovery of all 14 known sheets across four workbooks. No live schema, row count or unit was revalidated.

## Observed sources

All four known processed workbook files are below `data/processed/`. Distinguish a worksheet by relative workbook path plus sheet name; there are two different Overview sheets. Reported counts are historical inventory, not kept in production code.

| Workbook | Sheet | Reported rows | Grain / caveat |
|---|---|---:|---|
| sbi_master_transactions.xlsx | Master Transactions | 857 | One recorded master transaction; balance snapshot |
| | Source Coverage | 7 | Source statement; periods may overlap |
| | Duplicate Review | 5 | Review candidate, not another ledger |
| sbi_categorized_transactions.xlsx | Categorized Transactions | 857 | Existing provisional category labels |
| | Monthly Categories | 14 | Month and category |
| | Needs Review | 132 | Review subset of ledger, not additional transactions |
| | Overview | 5 | Mixed-unit metrics, list only |
| sbi_enriched_transactions.xlsx | Enriched Transactions | 857 | Ledger enrichment; classification incomplete |
| | Overview | 11 | Mixed-unit metadata, list only |
| sbi_monthly_analytics.xlsx | Monthly Summary | 8 | Month, partial coverage possible |
| | Category Breakdown | 62 | Month × spending type × category |
| | Daily Spending | 194 | Recorded spending date, not complete daily calendar |
| | Monthly Trends | 8 | Month and precomputed prior comparisons |
| | Classification Coverage | 20 | Month × spending type |
| **Total** | **14 distinct worksheets** | | Do not sum row counts or totals across overlapping sources |

### sbi_master_transactions.xlsx

- Master Transactions: `sequence, source_file, excel_row, date, details, reference, debit, credit, balance, daily_txn_no, daily_source_count, transaction_id`.
- Source Coverage: `source_file, first_date, last_date, transaction_rows, status`.
- Duplicate Review: `date, daily_txn_no, reason, source_files`.

Master loader in original agent.py requires the twelve listed master columns, selects a copy, normalizes date, checks missing dates/IDs, rejects duplicate IDs/negative credit/debit, then adds `credit_paise, debit_paise, balance_paise` by Decimal conversion. These are derived in-memory fields, not original spreadsheet headers. Monetary fields were observed as float64 in pandas; date originally string; confirm units as INR and conversion precision. Reference/source fields are identifiers or private metadata, not amounts. No aggregation of balance across rows, IDs, sequence, statement totals across overlapping coverage or review candidates. Audit per-source row reconciliation and running balances separately.

### sbi_categorized_transactions.xlsx

- Categorized Transactions: `date, daily_txn, transaction_type, category, credit, debit, balance`.
- Monthly Categories: `month, category, transaction_count, total_spent`.
- Needs Review: `sequence, source_file, excel_row, date, details, reference, debit, credit, balance, daily_txn_no, daily_source_count, transaction_id, transaction_type, category, classification_confidence, month`.
- Overview: `metric, value`.

Existing category names and treatment meanings require audit; category labels do not alone establish income/expense. Observed confidence field is string in the review worksheet; proposed numeric 0–1 score is a new contract, not identical to this field. Needs Review is a subset; inspect/list/count only until validated policy. Overview has mixed units; do not aggregate value.

### sbi_enriched_transactions.xlsx

- Enriched Transactions: `transaction_id, date, daily_txn, details, direction, credit, debit, balance, original_transaction_type, original_category, financial_category, financial_subcategory, financial_treatment, counterparty, payment_mode, applied_rule_id, classification_source, classification_notes, review_status, sequence, source_file, excel_row, reference, daily_source_count`.
- Overview: `metric, value`.

Several financial enrichment fields were reported with float64 dtype and likely missing values. Do not cast missing fields to factual labels; confirm coverage and datatype semantics. Fields such as counterparty, narration, reference, VPA, account IDs and source_file may be identifying or confidential; only local authorized analysis.

### sbi_monthly_analytics.xlsx

- Monthly Summary: `month, total_inflow, total_outflow, transaction_count, recognized_spending, excluded_outflows, unclassified_outflows, net_cash_flow`.
- Category Breakdown: `month, spending_type, category, transactions, debit, credit`.
- Daily Spending: `date, month, spending, transaction_count`.
- Monthly Trends: `month, recognized_spending, previous_month_spending, spending_change, mom_change_pct, spending_spike`.
- Classification Coverage: `month, spending_type, transactions, debit`.

Observed date type datetime on daily data; month string; amounts float64, counts int64, spending_spike bool. `excluded_outflows` int64 but exact unit not established; disallow numeric aggregation until audited. Sum monetary flow columns only within non-overlapping grain. Never sum comparison deltas across disjoint windows without explicit meaning, or sum percentages. Use precomputed spending_spike flags rather than inventing threshold.

## Proposed canonical schema decisions (to approve after audit)

- ledger: transaction_id, normalized txn_date, optional value_date, source_id/row, stable raw fingerprint (define dedupe policy), normalized description, direction, payment_mode, counterparty, VPA when evidence supports, debit_paise/credit_paise/balance_paise, currency, provenance.
- classification: transaction_id, financial_category/subcategory/treatment, fixed-expense candidate or approved flag, rule_id, origin (rule/model/manual), confidence score with method, status and timestamps, versioned audit history. Preserve null/unknown. Define profile-specific rule keys including direction and optional date scope; user-approved correction persists, not model overwrite.
- Rollups: stable period/grain/key, recognized/inferred status, units, source snapshot ID, coverage, generated timestamp; consolidated daily Date × Category × Payment Mode, monthly income/expenses/unclassified/flows/savings, recurring obligations review outputs, separately validated loan/investment facts. Avoid duplicating transaction facts across grains.
- Loan/investment data require new verified sources. Do not infer outstanding principal, interest/principal split, investment returns or holdings market values from available transaction rows alone.

## Current analytics catalog contract for new prepared workbooks

Publish only approved output workbooks under `data/analysis_ready/` with a companion same-stem `.schema.json`. New sheets discovered on refresh; no raw statements in this folder. A missing schema sidecar permits record listings/row counts only. Fields require declared units and allowed aggregations. Example schema (illustrative, not actual user loan figures):

```json
{
  "sheets": {
    "Loan Details": {
      "grain": "one row per loan at a common verified snapshot date",
      "description": "Outstanding principal in INR; only verified same-date balances",
      "columns": {
        "loan_name": {"unit": "text", "aggregations": []},
        "outstanding_principal": {"unit": "INR", "aggregations": ["sum", "min", "max"]},
        "interest_rate_pct": {"unit": "percent", "aggregations": ["min", "max"]}
      }
    }
  }
}
```

Supported units in current catalog: INR, paise, count, percent, number, text, date, boolean, unknown. Allowed numeric ops: sum, mean, min, max. No sum of percent or nonadditive facts. The catalog currently limits workbook and sheet choices to known processed names/declared schemas plus analysis-ready directory; do not expand to arbitrary raw paths.

Future extensions: establish authoritative-source priority and verified period coverage per metric; schema version, content fingerprint, join keys/cardinality, redaction policy and reconciliation report before general cross-sheet operations.
