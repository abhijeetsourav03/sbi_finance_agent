# SBI Financial Agent — project handover

## Phase 4 audit, 28 December 2026

The starting checkout was `feature/phase-4-adaptive-financial-agent` at `e035af7`. Both Git diffs were empty. The 15 untracked files comprised four analyst modules (including the second Streamlit UI), one synthetic test module, nine handover/setup files and a Cursor rule. The original Streamlit UI, desktop and terminal clients, service, adapter and backup were already tracked.

The existing `.venv_phase4` passed 20 agent tests and 18 analyst tests. The 28-test update is absent. See `src/EXPERIMENT_LOG.md` for the rerun and limitations. Preserve the AutoGen reproduction. Pause analyst changes while preparing the separate Phase 5 collector branch.

- Local repository: `D:\sbi_finance_agent`.
- Last-known development branch: `feature/phase-4-adaptive-financial-agent` (confirm with Git; do not switch branches automatically).
- Upstream AutoGen reference checkout: `D:\autogen`, upstream origin reported as `https://github.com/microsoft/autogen.git`.
- Project goal: a local-first personal financial systems pipeline for SBI bank statements, with an agent that prepares reliable financial datasets and a separate conversational agent that analyzes them.
- Raw statements, private transaction rows, account identifiers, monetary balances, credentials and live SQLite files are deliberately not included in this handover. Keep them out of cloud coding-agent context.

Read `SPEC.md`, `TASKS.md`, `ARCHITECTURE.md` and `DATA_DICTIONARY.md` as companion documents. The persistent Cursor rule in this bundle defines the working constraints.

## Development history

### A. Statement ingestion and financial data preparation (preceding the Phase 4 agent)
The project began with a local SBI statement pipeline: Gmail retrieval, statement handling/parsing and normalized Excel outputs. Source snippets/attachments in the conversation included Gmail client, PDF reader, statement parser, integration tests and Phase 2 parser bundle. Exact current filenames, implementation and end-to-end coverage must be audited locally, not inferred from earlier uploads.

The user verified four processed workbooks under `data/processed/` and successfully loaded the master ledger. At that checkpoint the master contained 857 transactions, zero duplicate transaction IDs, and covered April–November 2026. The source coverage worksheet listed seven rows; duplicate review listed five candidates. Unique IDs do not prove complete ingestion, no economic duplicates, or running-balance reconciliation. The detailed schema inventory is in DATA_DICTIONARY.md; timestamps and sensitive monetary totals are intentionally omitted.

The historical categorization workbook included 132 records needing review. The Enriched Transactions worksheet had financial classification fields populated with missing values (pandas reported several as float64, consistent with missing values, not proof of their semantics). Exact classification completeness and correctness are not certified. We deliberately distinguish raw debit/credit from true income/expense and do not make unsupported classifications.

### B. Phase 4: original financial agent
An original local prototype existed before the later AutoGen UI investigation. Its source, `src/financial_agent/agent.py`, was supplied in full during the conversation. It is not a complete AutoGen agent, and there is no verified external source repository from which the original finance-specific logic was adapted.

Key modules:
- `agent.py`: synthetic fixture or explicit read-only master Excel loader; Decimal-to-integer-paise conversion with precision checks; local Ollama HTTP call; restricted AST expression interpreter with period/contains/equal/total/count/group/rows. Never evaluates generated Python using eval/exec. Classification starts Unclassified; approved rules later override earlier matches. Local SQLite Memory records rules, exact-question/rule-fingerprint skills and execution events.
- `experiment_tracker.py`: SQLite experiment event journal, summary.csv and report.md; optional raw capture only for synthetic mode in the original service; records metrics and Git/source provenance. Default nonraw tracker omits raw question/prompt/code/result/error/rule fields as designed, but Memory itself stores rule/skill/execution payloads. Treat memory and experiment outputs as private.
- `test_agent.py`: tests of totals, periods, rules, rejection of unsafe expressions and memory. `test_tracker.py` exists; both tracker tests passed.
- `service.py`: FinancialAgentService extracts reusable asynchronous question processing, preserves original PROMPT and repair behavior, calls local model via asyncio.to_thread, validates proposed rules, requires explicit approval callback (prompt, payload), supports exact skill reuse, closes SQLite connections. Both package and direct agent.py import modes were corrected and tested.
- `ui/financial_agent_adapter.py`: small bridge from AutoGen TextMessage to service.process_question and back. Its constructor requires a service and does not own service lifecycle. The adapter itself is not a LangGraph/AutoGen multi-agent orchestrator.

The user saved `agent_pre_adapter_backup.py` before refactor. The backup, service and tests were tracked at the audit commit. Do not commit duplicate scratch backups or real-data logs.

### C. AutoGen research and intentional reproduction
The user vendored AutoGen packages under `third_party/autogen/` and wanted to reproduce an input-synchronization issue without fixing it. They copied Console/UserInputManager into `src/financial_agent/ui/_console.py` byte-for-byte; the user reported matching SHA256 for original and copied files:
`AB97639BCABE27A4D4DE3566DC87DD82AB02CC89510B982A14297C991C7557F0`.

Observed behavior: standalone `interactive_session.py` uses UserProxyAgent.on_messages_stream with UserInputManager and Console and a 5-second timeout. It reported UI SESSION TIMED OUT and a pending request ID instead of reaching the input callback. This was reproduced twice. Investigation showed the notification-first branch of notify_event_received creates a new, unset asyncio.Event, while the wrapped callback waits for the corresponding event. This is a plausible lost-notification race; reproduce ordering explicitly before claiming a general AutoGen defect. Existing Console group-chat tests do not establish full UserInputManager coverage.

Important user decision: **do not fix, monkey-patch or hide this reproduction**, nor change the vendored source. It is an experimental baseline independent of the working terminal/Streamlit paths.

Evidence from user test logs in the phase 4 environment:
- Original missing OpenAI import prevented test_group_chat collection; after dependency installation, pip check clean and 87 tests collected.
- UserProxyAgent tests: 5 passed.
- Message tests: 9 passed, two collection warnings (helper model class names).
- Selected group-chat tests (using substring -k selector): 34 passed, 53 deselected. This is not an all-87 pass.
- Agent core: 5 passed.
- Service: 8 passed, including repairs, model failure and unsupported requests.
- Combined core/service/adapter: 18 passed (5 + 8 + 5).
- pytest-asyncio fixture-loop-scope deprecation warning occurred. No test failure established by that warning.
- Python 3.13.12, pytest 9.2.0, pytest-asyncio 1.5.0 were reported at that time; verify current versions.

### D. Terminal and first Streamlit UI
`ui/terminal_chat.py` connected the service/adapter; early approval callback mismatch (one argument vs service's two) was corrected. Terminal queries showed that even a syntactically valid LLM-generated expression could mislabel October credit/debit as total income/expense or silently restrict dates. The user declined saving those flawed skills. In the Streamlit prototype `ui/streamlit_app.py`, package-absolute imports fixed the relative import problem; service creation/use/closure on the current Streamlit thread avoided cross-thread SQLite use. Initially all approval requests were declined automatically; the UI inspection expander shows them, not a complete interactive approval workflow. This first UI defaults to synthetic data because no master argument is passed.

Local model verified on the user's Windows machine:
- `qwen2.5-coder:3b` installed, default model.
- `qwen3:4b` installed, alternate model.
- `ollama list` and a local API request to localhost port 11434 succeeded. This confirms local API availability at that checkpoint, not accuracy of any financial plan.

### E. Separate read-only multi-sheet analyst
We chose not to overload the original service with arbitrary worksheet schemas. New modules were delivered as an additive package rather than replacing the original agent:
- `analysis_catalog.py`: approved worksheet catalog and future analysis_ready schema-sidecar contract; exact workbook/sheet identities, data grains, declared units and permitted aggregations. Loads only the selected sheets.
- `analysis_engine.py`: checks structured query plans, supported filters/grouping/aggregation/record listing; computes locally via Pandas/Decimal; labels evidence with source, filters, rows, unit and result. No arbitrary execution or unrestricted filesystem queries.
- `analysis_service.py`: requests a JSON plan from local Ollama, validates and runs it, one repair attempt, bounded prior questions/plans. No raw workbook rows passed to Ollama; schema, limited known categorical values and questions/plans passed locally. Use only selected sources.
- `ui/analysis_chat.py`: newer Streamlit chat, multi-workbook and multi-sheet selection, source-labeled results, limited charts, evidence/plan inspector, model selector. Context isolated by selection/model. History is in-memory Streamlit session, not persistent.
- `tests/test_analysis_pipeline.py`: offline synthetic workbook and mocked-planner tests.

The installed analyst supports four approved workbooks and fourteen known sheets. Hover scrolling is present in source. Browser behavior remains unverified. The separate query update with analysis_intents.py, recommended selection and ten extra tests is absent and deferred.

Only selected sheets supply rows. Limits are 16 selected sheets, 100,000 rows and 100 columns per sheet, six queries per plan and 60 returned rows or groups per query. No cross-sheet joins. Actual units and coverage require independent verification.

### F. Architecture decision after the proposal review
The user's new roadmap centers on four stages: deterministic ingestion, hybrid classification, deterministic analytics, and a read-only conversational advisor. Our qualitative estimates were ~80% architectural alignment and ~53% functional progress (stage estimates 75%, 35%, 55%, 45%); these are subjective planning aids, not audited metrics. The biggest missing deliverable is a trusted data preparation agent. Do not replace functioning ingestion or agent/UI code simply to match a proposed framework.

Potential projects mentioned by user for module evaluation (not independently verified; verify existence, licensing, maintenance, format handling and tests before using):
- raptar231/indian-bank-statement-parser
- juneja-varun/expense-analyser
- MalayPalace/Bank-Statement-Utility
- leojg/financial-inteligence-agent
- machulav/accountant24
The proposal referenced FinRobot and LangGraph. We agreed to consider existing open-source components and architecture, not assume these projects' claims or production readiness. Evaluate AutoGen vs LangGraph after auditing actual orchestration needs; no migration decided.
