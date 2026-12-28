# Architecture — current and target

## Phase 4 components and intended data flow

```mermaid
flowchart TD
  A[Gmail / local SBI statement ingestion] --> B[Parser and master transaction workbook]
  B --> C[Categorized transactions and review]
  B --> D[Enriched transactions]
  C --> E[Monthly analytics workbook]
  B --> F[Original prototype agent.py]
  F --> G[FinancialAgentService and SQLite memory/tracker]
  G --> H[FinancialAgentAdapter / terminal or first Streamlit UI]
  B --> I[analysis_catalog.py]
  C --> I
  D --> I
  E --> I
  J[Future approved analysis_ready workbooks] -.-> I
  I --> K[AnalysisService]
  L[Local Ollama JSON planner] <--> K
  K --> N[Read-only validated analysis_engine.py]
  N --> O[Streamlit analysis_chat.py: source evidence]
  P[Original AutoGen Console reproduction] --> Q[Known synchronization timeout, isolated experiment]
```

The original prototype and new multi-sheet analyst are distinct interfaces/services. Do not confuse `streamlit_app.py` (synthetic by default, original service) with `analysis_chat.py` (selected workbook data). The new analysis pipeline currently uses AutoGen TextMessage adapter semantics but no actual stateful AutoGen team or LangGraph workflow. It computes with Pandas/Decimal; SQLite memory and experiment tracking live in the original service, not the newer analysis service.

## Target

```mermaid
flowchart TD
  A[Raw SBI statements: immutable local sources] --> B[Deterministic ingest, parse, dedupe, reconcile]
  B --> C[Canonical transaction ledger / SQLite + export]
  C --> D[Preparation agent: regex/declarative rules]
  E[(Approved versioned merchant/rule memory)] <--> D
  D --> F{Known and unambiguous?}
  F -->|yes| H[Validated classified ledger]
  F -->|no| G[Local LLM structured classification]
  G --> I[Human review / explicit approval]
  I --> E
  I --> H
  H --> J[Deterministic metrics, rollups, reconciliations]
  J --> K[Analysis-ready tables / Excel + schema sidecars]
  K --> L[Selected sources and capability registry]
  M[User question / Streamlit] --> N[Analyst agent: semantic tool selection]
  L --> N
  N --> O[Read-only query tools / validated plans]
  O --> P[Evidence and local computed results]
  P --> Q[LLM explanation grounded only in evidence]
  Q --> M
```

## Responsibilities

| Layer | Owns | Must not own |
|---|---|---|
| Parser/validator | Deterministic extraction, IDs, balance continuity, source coverage | Merchant/treatment guessing |
| Preparation agent | Rule-first classification, local fallback, reviewed rule memory, quality flags | Financial arithmetic performed by LLM; unreviewed automatic relabeling |
| Analytics engine | Exact metrics, non-overlapping grains, declared units, reconciled tables | Unsupported classifications or arbitrary user/model code |
| Analyst | Scope, meaning, tool selection, evidence-grounded narrative | Writing ledger/rules, reading beyond selected scope, hallucinating computed values |
| UI | Clear source selection, review/approval, findings, limitations | Invented results, bypassing scope |
| Experiment tracker | Provenance, versions, metrics, sanitized errors | Unnecessary sensitive payloads |

## Existing paths and proposed additions

Source inventory and logical data paths. Private directories were excluded from verification.
```
src/financial_agent/
  agent.py
  experiment_tracker.py
  service.py
  test_agent.py
  test_tracker.py
  test_service.py
  requirements.txt
  ui/
    __init__.py
    _console.py                     # preserve hash
    interactive_session.py          # intentional reproduction
    financial_agent_adapter.py
    test_financial_agent_adapter.py
    terminal_chat.py
    streamlit_app.py                # older prototype
    analysis_chat.py                # newer multi-sheet analyst
  analysis_catalog.py
  analysis_engine.py
  analysis_service.py
tests/
  test_analysis_pipeline.py
third_party/autogen/
  autogen-core/
  autogen-agentchat/
  autogen-ext/
data/
  raw_statements/
  processed/
  analysis_ready/                   # future approved output location
src/EXPERIMENT_LOG.md
src/README.md
README.md
```

Proposed implementation modules only after audit (names not mandated): parser/reconciliation reuse existing code, classification schema/rule store/reviewer, ledger persistence, metric registry and preparation orchestrator. Prefer clear contracts and tests over a wholesale framework migration.

## Tool planning and data contracts

The current structured plan grammar supports sum/mean/min/max/count_rows/list, filters and grouping of selected aliases. The deferred query update would add a not_null filter; alias/source identities are validated before execution. The current semantic coverage is limited, not equivalent to full agentic reasoning.

Target reusable tools can include cash-flow totals, monthly/time rollups, ranked category/date groups, recurring-obligation summaries, loan snapshots with explicit as-of period and investment summary only when evidence exists. Every tool must define source capability, grain, units, required fields, period/window, result provenance, missingness behavior and allowed operations. Limit selections, query size, list rows and model prompt context. Use parameterized read-only SQL if added; never model-produced unrestricted SQL/commands.

Support source lineage across overlapping master/categorized/enriched/aggregated data. Select one appropriate authoritative dataset per metric, or present explicit separate comparisons. Joins only after declared join keys/cardinality/reconciliation tests; none currently implemented.

## Framework decision

Keep AutoGen UI experiment isolated. Evaluate whether an explicit state machine or LangGraph is justified for the review-pause/resume path. Do not add duplicate orchestration just for the label “agentic.” Require clear state transitions, permission boundaries, persistence and deterministic tests. Record tradeoffs before adopting new frameworks.
