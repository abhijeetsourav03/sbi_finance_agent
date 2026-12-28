# Project tasks and acceptance gates

This is a handover backlog, not a claim of full local completion. Maintain with the repository and update only after evidence. Status: DONE (reported/tested at historical checkpoint), PARTIAL, VERIFY, TODO, DEFERRED. Every task gets an ID and acceptance criteria. Move to Done only after relevant checks, including authorized real-data checks where necessary.

## M1 baseline audit and remaining backlog

M1 requires a reviewed Phase 4 checkpoint, both synthetic suites passing, a clean tree and a new `feature/phase-5-android-upi-collector` branch at that checkpoint. M2 requires separate approval.

| ID | Task | Status | Acceptance |
|---|---|---|---|
| P0-01 | Audit checkout and Git status | DONE | Current branch, commit, staged/unstaged/untracked summary, tree, existing docs, installed features, no unsolicited edits |
| P0-02 | Reconcile docs with actual source | PARTIAL | Identify implemented/partial/planned with file/test evidence; approve revised SPEC/data dictionary |
| P0-03 | Establish privacy boundaries | PARTIAL | Review Git ignores, Cursor exclusions, env/token/log/db/raw workbook handling. No private assets in agent context or Git. |
| P0-04 | Baseline offline tests and record versions | DONE | Commands and results in experiment log, failures reported honestly; isolated synthetic data |
| P0-05 | Check query update | DONE | No analysis_intents module, recommended preset or extra test file. Leave absent. |
| P0-06 | Check open-source candidates | TODO | Verify source/license/tests, compare specific capabilities and dependencies against existing code before adopting anything |
| P0-07 | Confirm next milestone with user | TODO | Approved bounded scope and acceptance criteria; do not begin wholesale rewrite |

## Phase 1 — deterministic ingestion and validation

| ID | Task | Status | Acceptance |
|---|---|---|---|
| P1-01 | Local SBI statement ingestion / master export | PARTIAL | Audit existing Gmail/statement parsers, supported inputs, header/footer detection, source coverage |
| P1-02 | Transaction identity and duplicate review | PARTIAL | Stable unique ID policy; distinguish duplicate economic records from repeated same-day transactions |
| P1-03 | Running balance checks | VERIFY | Per ordered source and canonical ledger where valid, previous - debit + credit = current, using integer paise; explicit discontinuity cases |
| P1-04 | Missing/overlap coverage audit | TODO | Reconcile per-source included/excluded rows and dates; investigate review candidates. No certainty from unique IDs alone. |
| P1-05 | Structured narration parser | TODO | Local regex/parser for UPI, UPI VPA, directions, NEFT/ACH/ECS/SI/mandates; sanitized realistic fixture tests and unknown cases |
| P1-06 | Read-only real-data acceptance | TODO | User-authorized local run, only sanitized pass/fail/count evidence; raw files unchanged |

## Phase 2 — preparation agent and hybrid tagging (priority implementation after audit)

| ID | Task | Status | Acceptance |
|---|---|---|---|
| P2-01 | Classification taxonomy | TODO | Approved category/subcategory/treatment definitions; clear income/expense/transfer/loan/investment/reimbursement/other/unknown |
| P2-02 | Rule memory and precedence | PARTIAL | Reuse Memory/classify where appropriate; stable rule keys, versioning, explicit override order, audit/rollback |
| P2-03 | Deterministic merchant and mandate tagging | PARTIAL | Approved rules first, correct direction/period filters, ambiguity and no forced classification |
| P2-04 | Batched local fallback classifier | TODO | Pydantic strict structured output; deduplicate unknown descriptions; local-only; no guessed tags; validate schema and units |
| P2-05 | Review queue and approval | PARTIAL | Use/extend existing Needs Review and approval callback; configurable confidence heuristic (proposed 0.8, not calibrated), explicit save/reject, correction reuse |
| P2-06 | Reconciliation and audit of classified ledger | TODO | No added/dropped transactions; amounts unchanged; coverage and unknown/error counts; replay persisted approved rule deterministically |
| P2-07 | SQLite canonical ledger/rule store | TODO | Versioned migrations, read-only analyst access, private backups, reproducible output snapshot |

## Phase 3 — deterministic analytics and preparation outputs

| ID | Task | Status | Acceptance |
|---|---|---|---|
| P3-01 | Master / daily / monthly baseline outputs | PARTIAL | Existing four workbooks and 14 sheets; verify generators and units, reconcile sums and complete/partial period coverage |
| P3-02 | Daily rollup by category and payment mode | TODO | Unique declared grain incl treatment/currency as necessary; totals reconcile |
| P3-03 | Monthly recognized metrics | PARTIAL | Confirmed income, fixed/discretionary expenses, unknown flows, cash flow, savings only when authorized definitions and evidence exist |
| P3-04 | Recurring obligations | TODO | Candidate detection from recurring dates/amounts/merchant/mandates; false-positive review, approved recurring status |
| P3-05 | Loan and investment tables | TODO | Separate clearly evidenced loan/transfer/investment flows; mark principal/interest/holdings unavailable without source |
| P3-06 | Analysis-ready schema publishing | PARTIAL | Current catalog accepts approved sidecars; actual generator, schema checks, output atomics and reconciliation not complete |
| P3-07 | Dashboard metrics and charts | PARTIAL | Correct dates, units, filters and provenance; charts match evidence; no new charts until reliable outputs |
| P3-08 | Portfolio gains | DEFERRED | Requires authorized holdings/cost basis/market values and relevant transaction history |

## Phase 4 — conversational analyst / orchestration

| ID | Task | Status | Acceptance |
|---|---|---|---|
| P4-01 | Original agent suite | DONE | 5 core, 8 service, 2 tracker and 5 adapter tests passed |
| P4-02 | AutoGen synchronization reproduction | DONE | Intentional 5s timeout baseline retained; keep unfixed per user request |
| P4-03 | Local model and Streamlit prototype | DONE | Ollama API demonstrated, original UI works; synthetic mode default |
| P4-04 | Multi-workbook analyst | PARTIAL | 18 tests passed. Live UI unverified. |
| P4-05 | Hover scrolling UI | VERIFY | Simulated animation logic passed; real browser visual not verified |
| P4-06 | Query update | DEFERRED | Separate 28-test package absent. Keep question-specific work paused. |
| P4-07 | Semantic capability registry and reusable tools | TODO | General tool selection with authoritative source/gain/coverage semantics, no arbitrary SQL/code, safe failure, no growing list of question patterns |
| P4-08 | Stateful orchestration and persistent chat | TODO | Evaluate AutoGen vs LangGraph vs lightweight state machine; opt-in persistence, source scope and human review; do not migrate without decision |
| P4-09 | Evidence-grounded narrative | TODO | Separate computations from narrative, show exact evidence/unit/period and uncertainty; no invented facts |
| P4-10 | Real-data benchmark / agent accuracy | TODO | Independently computed expected outputs stored locally, offline fixtures for regression, record model accuracy, latency, calls, invalid plans, unsafe/missing requests |

## Reported test baseline and first commands

Run only when Windows checkout verified, fixtures safe, local output locations appropriate. These commands are inspection/examples; do not install dependencies, run Gmail, modify workbooks, inspect raw transaction content or start processes without authorization. Keep .venv for original ingestion if separate; .venv_phase4 for phase 4 (reported protobuf/environment separation).

```powershell
Set-Location D:\sbi_finance_agent
git branch --show-current
git rev-parse --short HEAD
git status --short
git diff --stat
git diff --cached --stat
$env:PYTHONPATH="$PWD\src"
.\.venv_phase4\Scripts\python.exe -m pytest -p no:cacheprovider -q src/financial_agent/test_agent.py src/financial_agent/test_service.py src/financial_agent/test_tracker.py src/financial_agent/ui/test_financial_agent_adapter.py
.\.venv_phase4\Scripts\python.exe -m pytest -p no:cacheprovider -q tests/test_analysis_pipeline.py
# Compare hashes without editing:
Get-FileHash .\third_party\autogen\autogen-agentchat\src\autogen_agentchat\ui\_console.py
Get-FileHash .\src\financial_agent\ui\_console.py
```

Intentional reproduction (only with user approval; expected timeout, not fix task):
```powershell
.\.venv_phase4\Scripts\python.exe -m financial_agent.ui.interactive_session --timeout 5
```

Run analyst after user authorization and Ollama local environment readiness:
```powershell
$env:PYTHONPATH = "$PWD\src"
.\.venv_phase4\Scripts\python.exe -m streamlit run .\src\financial_agent\ui\analysis_chat.py --server.address 127.0.0.1
```

For actual financial benchmark, user's earlier question set: total cash inflow across all months; month of highest recognized spending; five highest spending dates; category with highest debit; spending spike months; combined category/spike query. Check source sheets selected; compare to deterministic independent calculations. Keep exact real-data expected values in private local files, not this handover/Git/cloud logs. Also test qualified periods, follow-ups, no matching rows, missing/empty sheets, wrong column, duplicate/overlap safety, income vs inflow, false classifications, denied approval, numeric/boolean/date filters and unsupported intent.

Record tests and changes by task ID; an offline mocked planner pass is not model accuracy certification.
