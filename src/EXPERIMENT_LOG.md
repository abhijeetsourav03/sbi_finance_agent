# Financial Agent — Experiment and development journal

This journal explains what we tried and what we learned in simple language. Detailed run metrics remain in the local experiment tracker. Dates below are recorded only where known; planned tests are not reported as completed.

| ID | Activity | Result | Status |
|---|---|---|---|
| DEV-001 | Review seven agent frameworks | Identified useful design patterns | Research complete |
| DEV-002 | Build Phase 4 V1 | Synthetic prototype; 5 tests previously reported passing | Prototype built |
| DEV-003 | Install dependencies | Windows blocked pip.exe | Unresolved |
| DEV-004 | Add experiment tracking | 7 tests previously reported passing | Implemented |
| DEV-005 | Run live end-to-end baseline | No measured output supplied yet | Pending |

## DEV-001 — Architecture research

**Goal:** Find ways to generate code, remember instructions, reuse successful code and improve answers.

**What we did:** Reviewed supplied source-code research for Vanna, Voyager, smolagents, AutoGen, DSPy, Letta and PandasAI.

**What we learned:** Useful patterns include memory-assisted generation, reusable skills, restricted execution, error repair, typed workflows and evaluation. The reports do not establish comparative performance on our laptop.

**Decision:** Build a small custom Python prototype first; improve it based on observed results rather than testing every framework in isolation.

## DEV-002 — Initial prototype

**Goal:** Get the full request-to-answer workflow running.

**What we did:** Built a local Ollama-based agent with synthetic data, restricted analytical expressions, rule approval, SQLite memory and exact-question reuse.

**Result:** Five unit tests were previously reported passing in the development environment. Live Ollama inference was not tested there.

**Next:** Run the prototype locally and check answer correctness.

## DEV-003 — Installation issue (6 December 2026)

**Goal:** Install pandas and openpyxl.

**Command:** `pip install -r src\financial_agent\requirements.txt`

**Observed result:** `An Application Control policy has blocked this file`.

**Likely cause:** Windows organizational security policy blocked pip.exe. The precise policy has not been confirmed.

**Next:** Check `python --version` and `python -m pip --version`; obtain IT approval if package installation is restricted. No successful installation has been reported yet.

## DEV-004 — Experiment tracker

**Goal:** Preserve technical results automatically without adding package dependencies.

**What we did:** Added a standard-library SQLite tracker, Git metadata, model metrics, repair events, manual evaluations and CSV/Markdown reports.

**Result:** Seven unit tests were previously reported passing (five agent tests and two tracker tests). Live inference and the user's installation remain unverified.

**Decision:** Use local tracking instead of adding MLflow immediately. Keep private logs outside Git.

**Limitation:** Manual notes are stored in SQLite but not included in the generated summary. Accuracy is not automatically established by successful execution.

## DEV-005 — End-to-end baseline (planned)

**Goal:** Check whether the agent answers basic questions correctly, learns approved rules and reuses code.

| Test | Expected | Actual | Run ID | Status |
|---|---|---|---|---|
| Total credits | ₹50,800 | — | — | Pending |
| October debits | ₹2,000 | — | — | Pending |
| FOOD search | 2 rows | — | — | Pending |
| October count | 3 | — | — | Pending |
| Repeat approved question | Same answer, 0 model calls | — | — | Pending |
| Salary rule and income | ₹50,000 | — | — | Pending |
| Food rule and expense grouping | ₹5,000 | — | — | Pending |
| Restart and recall rules | Rules retained | — | — | Pending |

Run in the order given in README.md. Record observed results, not expected values, in the actual column. Use tracker IDs to link to detailed local records.

## Template for each new experiment

Copy this section for each meaningful change or investigation. Use DEV-006, DEV-007, etc. for journal entries; preserve automatically generated EXP IDs separately.

### DEV-___ — Short title

- Date:
- Goal: What are we trying to improve?
- Hypothesis: What do we think will happen?
- Change: What did we change, and why?
- Setup: Model, Git commit, dataset, relevant settings.
- Steps: Commands and questions used, in order.
- Expected result:
- Actual result:
- Tracker run IDs:
- Metrics: Accuracy, model calls, tokens, latency (if measured).
- Problem and likely cause:
- Conclusion: What did we learn? Keep, change or reject?
- Next action:
- Status: Planned / Running / Passed / Failed / Blocked.

Keep failed experiments. Mark unknown values as not measured. Do not include bank details or secrets in a shared journal. Compare changes against the same dataset and test questions; distinguish model inference time from total time including approvals.


### Phase 4 — Component 01: UserProxyAgent Validation

**Date:** 2026-12-12

**Objective:** Validate original AutoGen user interaction and message-handling functionality in the local financial agent environment.

**Source:** Microsoft AutoGen — Core and AgentChat v0.7.5.

**Environment:**
- Windows
- Python 3.13.12
- pytest 9.2.0
- pytest-asyncio 1.5.0
- Isolated Phase 4 virtual environment
- Editable installation of original repository source

**Results:**

| Metric | Result |
|---|---:|
| Total tests | 14 |
| Passed | 14 |
| Failed | 0 |
| Pass rate | 100% |
| Combined test duration | 0.74 seconds |
| Dependency conflicts | 0 |
| Collection warnings | 2 |
| LLM calls required | 0 |

**Conclusion:** Original UserProxyAgent and message infrastructure passed all selected upstream tests without source-code modifications.

**Limitations:** Actual terminal interaction, Console rendering, input synchronization and financial agent integration remain unverified. Unit test duration does not represent end-to-end agent latency.

**Next action:** Validate original Console and UserInputManager functionality.

## DEV-006 - M1 synthetic baseline, 28 December 2026

Phase 4 at `e035af7` plus the untracked analyst files. Windows, Python 3.13.12, pytest 9.2.0, pytest-asyncio 1.5.0.

```powershell
$env:PYTHONPATH="$PWD\src"
.\.venv_phase4\Scripts\python.exe -m pytest -p no:cacheprovider -q src/financial_agent/test_agent.py src/financial_agent/test_service.py src/financial_agent/test_tracker.py src/financial_agent/ui/test_financial_agent_adapter.py
.\.venv_phase4\Scripts\python.exe -m pytest -p no:cacheprovider -q tests/test_analysis_pipeline.py
```

The first run hit Windows sandbox access errors in temporary fixture directories. The same commands with normal temporary storage passed 20 agent tests in 5.01s and 18 analyst tests (six subtests) in 2.42s. pytest-asyncio warned that its default fixture loop scope is unset. The local and vendored Console SHA-256 hashes matched the handover. No live model, ingestion, UI, private workbook or timeout reproduction was run.
