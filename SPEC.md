# Project specification — SBI Financial Agent
Status: Phase 4 synthetic baseline verified on 28 December 2026. Broader requirements remain targets. The existing repository and user-approved changes supersede unverified assumptions here.

## Product objective

Build a local-first financial data pipeline for SBI statements and a conversational analyst that answers questions about trustworthy, analysis-ready datasets. Reduce manual classification through reusable, explicitly approved rules. Present findings with source, time scope, units, evidence and limitations.

## Architecture boundaries

1. Deterministic ingestion and reconciliation: parse statements, normalize dates and amounts, preserve provenance, identify duplicate candidates, assert balance continuity where ordering and opening/closing balance are known. Fail closed or flag unresolved data. Never claim balance validation alone guarantees completeness.
2. Preparation agent: use deterministic parsing/rules first. Send only locally deduplicated unknown descriptions, with necessary context and as little personally identifiable information as possible, to local model if approved. Structured outputs, schema checks, explicit ambiguity handling and human review, persistent rule memory and provenance. Identify refunds, transfers, loans, investments rather than treating every bank movement as income/expense.
3. Deterministic analytics: Python/Pandas/SQL generates canonical ledger, daily/monthly aggregates, category totals, recurring obligation candidates, verified loan and investment tables. Reconcile against master and log input snapshot/schema versions. Queryable SQLite is target MVP storage; Excel exports remain supported.
4. Analyst agent: read-only, authorized selected data only. LLM interprets natural language, selects pre-defined analytical tools, and may explain computed evidence. Python/SQL performs arithmetic; no unrestricted code, SQL, file access or guessed results. If source unavailable, say which dataset/definition is missing. Avoid double-counting overlapping ledger/rollup sheets.

See ARCHITECTURE.md and DATA_DICTIONARY.md for boundaries and contracts.

## Non-negotiable behaviors

- Preserve original raw statements and master worksheets. Writes go to explicit outputs; reconcile and review before replacing outputs.
- Use integer paise or Decimal for financial arithmetic; validate source precision/units. Never sum running balances, percentages, nonadditive snapshots, duplicate sources or review subsets.
- Credit != income; debit != expense. Unknown classification remains unknown. Preserve refunds/reimbursements, loan principal/interest, transfers and investments separately when evidence supports it.
- Keep historical/current periods explicit. Never silently add a date filter; report partial months, coverage gaps, and all-date versus filtered scope.
- Retain inputs, transaction provenance/IDs and validated aggregate lineage. No invented columns, merchant names, loan details or portfolio gain figures.
- Human approval for saved categorization/skill rules. Rule conflicts and precedence explicitly defined, reviewable and reversible. LLM confidence is only a heuristic, not calibrated proof.
- No autonomous account actions, transfers, investment orders or changes to real records.
- Local models by default (Ollama on 127.0.0.1). No sending bank rows, personally identifying metadata, account secrets or balances to external model providers. Cursor coding context must contain only sanitized schemas, synthetic fixtures and source code; prefer local or approved model for real-data analysis.
- Retain original AutoGen synchronization reproduction unchanged; do not fix vendor copy nor wrapper experiment unless user explicitly authorizes a separate task.
- No unrestricted eval/exec or shell execution from model outputs. No automatic data upload or network changes.

## User experience

- Existing Streamlit chat is usable prototype. Multi-workbook + multi-sheet selection, clear source names, evidence tables and charts, local model selector.
- In final UX: user chooses scope; show selected sources and units; missing-data response names relevant prepared source and why; support follow-up within clear period/source context; never silently read unselected workbook rows.
- Analyst answers general financial questions using reusable semantic capabilities, not a growing set of literal question templates. The proposed intent templates and recommended preset remain deferred.
- UI may later offer dashboards, review queue, approved rules, audit trail and safe downloads. Start with correct data rather than UI expansions.

## Data requirements and metric semantics

- Master transaction identity, normalized date, provenance, raw narration, debit, credit, balance; ledger schema already observed in DATA_DICTIONARY.
- Confirmed income: approved financial treatment income. Confirmed expense: approved expense treatment, with explicitly documented policy for reimbursements/refunds.
- Cash inflow: sum of credits for authorized ledger and time scope. Cash outflow: sum of debits. Net cash flow = inflow minus outflow; this is not automatically net savings.
- Daily rollup grain Date × Category × Payment Mode (include treatment and currency as needed; ensure one defined unique key).
- Monthly summary: income, fixed/discretionary recognized spend, unknown outflows, cash flow, savings rate only with a defined positive income denominator and approved numerator; label undefined when denominator zero or missing. Do not fill missing categories with zeros without policy.
- Fixed obligations: recurring counterparties/mandates and amount/day periodicity are candidates until reviewed; handle drift, bill variations and missing dates.
- Loan details: separate repayments, principal, interest and outstanding only when loan evidence supports them; bank narration alone is insufficient. Do not invent amortization.
- Portfolio gains: require holdings, quantities, cost basis, prices/valuation date and transaction history (corporate actions/taxes/fees as applicable); bank transfers alone are not realized or unrealized gains. Deferred until authorized inputs exist.

## Technology decisions

Retain existing local Python/Pandas/Decimal/OpenPyXL, SQLite prototype memory/tracker, Streamlit, Ollama, Git and AutoGen experiment. Evaluate Pydantic structured outputs and read-only SQL tools; choose orchestration framework (AutoGen or LangGraph) based on audited needs and compatibility. PostgreSQL, Plotly refinements, Next.js and Linear/GitHub Projects are options, not mandated. Do not add a new dependency or cloud model without user agreement and recorded license/security/compatibility checks.

## Definition of done

A milestone is complete only when code is present on intended branch, deterministic tests pass, real-data acceptance is independently reconciled locally (when relevant and user-authorized), data contracts/docs are updated, and known limitations are disclosed. Passing tests using synthetic inputs is not proof of correctness on live data. Maintain an experiment/decision record and update TASKS.md at the end of each approved milestone.
