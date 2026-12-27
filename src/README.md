# SBI Finance Agent — Phase 4 quick start

A local financial assistant that turns plain-English questions into restricted Python analytical expressions, remembers approved rules and records experiments. This guide covers the current Phase 4.1 prototype, not the complete future application.

## 1. Requirements

- Python, Git, Ollama and a terminal. Commands below use Windows PowerShell.
- The Phase 4.1 source files under `src/financial_agent/`.
- Python packages: pandas and openpyxl. The experiment tracker needs no extra packages.
- Permission to install and run software on your computer.

## 2. Set up (once)

Open a terminal in the repository root. If you do not have the repository, clone it first and obtain the Phase 4.1 source files; their availability on the remote branch has not been confirmed.

```powershell
git clone https://github.com/abhijeetsourav03/sbi_finance_agent.git
cd sbi_finance_agent
```

For an existing checkout, skip cloning and open its root. Create a virtual environment only if one does not already exist:

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r src\financial_agent\requirements.txt
python -m pip check
```

If Windows Application Control blocks installation, ask your administrator for approval. Do not disable organizational controls.

## 3. Prepare the local model

Start Ollama if it is not already running (use a separate terminal for `ollama serve` if needed). Then run:

```powershell
ollama pull qwen2.5-coder:3b
ollama list
```

The agent connects to `http://127.0.0.1:11434/api/chat`. No paid API key is needed for this prototype.

## 4. Run tests

From the repository root:

```powershell
Push-Location src\financial_agent
python -m unittest -v
Pop-Location
```

Expected: 7 tests pass. These tests do not require live model inference.

## 5. Run the application

From the repository root:

```powershell
python src\financial_agent\agent.py --capture-raw
```

This starts the synthetic demo and records detailed experiment events locally. Do not enter private financial information in this mode.

The demo contains four transactions: October salary credit ₹50,000, October food debit ₹2,000, October friend credit ₹800, and November food debit ₹3,000. No Gmail or Excel file is read in demo mode.

### Try these questions in order

| Step | Enter at `You>` | Expected result |
|---|---|---|
| 1 | Calculate my total credits | 5080000 paise |
| 2 | Calculate my total debits for October 2026 | 200000 paise |
| 3 | Show transactions containing FOOD | 2 rows |
| 4 | How many transactions occurred in October 2026? | 3 |
| 5 | Calculate my total credits | Same as step 1; no model call if its expression was approved and rules are unchanged |
| 6 | /rule Classify incoming transactions containing SALARY as Salary and treat them as income | Review and approve the proposed rule |
| 7 | Calculate my total income | 5000000 paise |
| 8 | /rule Classify outgoing transactions containing FOOD as Food and treat them as expenses | Review and approve the proposed rule |
| 9 | Show total expenses grouped by category | Food: 500000 paise |
| 10 | /rules | Display approved rules |
| 11 | /quit | Exit; restart and repeat step 7 to check persistence |

These are expected results, not measured live model outputs. Review the generated expression and answer before entering `y` to save it. Enter `n` to decline. Monetary output is in paise (divide by 100 for rupees). Later approved rules override earlier matching rules. Reimbursement matching is not implemented.

## 6. Record and review experiments

Copy the experiment ID printed by the agent. After exiting the agent, use the same repository root:

```powershell
python src\financial_agent\experiment_tracker.py evaluate EXP-ID --expected 5080000 --actual 5080000
python src\financial_agent\experiment_tracker.py note EXP-ID 'Total credit test; checked against demo data.'
python src\financial_agent\experiment_tracker.py report
```

Replace EXP-ID and actual value with the real run ID and observed value. The example evaluates only the amount, not the entire result object. Never copy the expected value into actual without checking. Evaluation is manual; it does not automatically read the recorded output.

Open `experiment_logs/summary.csv` in Excel or preview `experiment_logs/report.md` in Cursor. The full event history is in `experiment_logs/experiments.sqlite`. Notes are stored in SQLite, not included in the summary report. Record plain-language conclusions in `EXPERIMENT_LOG.md`.

## 7. Files and privacy

```text
src/financial_agent/agent.py              Application
src/financial_agent/experiment_tracker.py Experiment logger and report CLI
src/financial_agent/test_agent.py         Agent tests
src/financial_agent/test_tracker.py       Tracker tests
.phase4_demo.sqlite                      Local demo rules and skills
experiment_logs/                         Local run history and reports
```

Merge these entries into your existing `.gitignore`:

```gitignore
experiment_logs/
agent_memory/
*.sqlite
*.sqlite-wal
*.sqlite-shm
*.sqlite-journal
```

Never commit credentials, actual statements, private questions or raw logs. The agent memory stores questions and code even without raw tracking. Use separate memory and tracking directories for independent experiments when needed (`--memory`, `--tracking-dir`); the report CLI uses `--root` to select a nondefault tracking directory.

## 8. Real transactions (not ready for general use)

The only intended real transaction source is `data/processed/sbi_master_transactions.xlsx`, sheet `Master Transactions`. The loader exists, but financial verification and execution isolation are incomplete. Continue with synthetic data until these gates are met. The previous categorized workbook is not used by Phase 4. Earlier Gmail and extraction phases are documented separately.

## 9. Troubleshooting

| Problem | What to check |
|---|---|
| pip.exe blocked | Check Python and permitted installation methods with IT |
| Cannot connect to Ollama | Check that Ollama is running and the model is installed |
| Invalid generated expression | Record the error; the agent attempts one repair |
| Wrong result | Decline skill approval, record expected and actual values |
| No new model call | An approved exact-question skill may have been reused |

Current limitations: no semantic skill retrieval, parameterized reuse, independent financial oracle, automatic model routing or full monthly reimbursement analysis. Total run time includes user approval time. Live inference on the target laptop remains unverified.
