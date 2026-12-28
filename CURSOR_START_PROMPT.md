# Paste into a fresh Cursor Agent chat

Continue my existing SBI Financial Agent project in this Windows repository. This is a transfer of project context, not a request to recreate the project.

Read @PROJECT_HANDOVER.md @SPEC.md @TASKS.md @ARCHITECTURE.md @DATA_DICTIONARY.md and the persistent project rule. Follow those constraints.

For a fresh read-only review, use the M1 audit as a baseline and check for changes.
1. Confirm Git branch, commit, uncommitted work, file tree, existing documentation and installed analysis feature version.
2. Map implementation status to the four-stage target pipeline using file/test evidence. Identify existing parser, validation, categorization, memory, analytics and UI modules that we can reuse.
3. Inspect only code, sanitized schemas and synthetic test fixtures. No raw personal financial data, credentials, bank balances, live memory DBs, actual logs or Gmail access in coding-agent context.
4. Propose a safe offline test baseline, missing data contracts, and prioritized next tasks with acceptance criteria. Ask before running commands that access private data, change state/install packages or invoke live models.
5. Preserve the AutoGen Console input synchronization reproduction intentionally unfixed. Do not modify vendored packages.
6. Report which handover claims are verified, partial, unverified or stale. Do not add more question-specific fixes or migrate to LangGraph yet.

Do not edit code, overwrite docs, change Git state, install dependencies, start ingesting bank statements, or implement new features until I approve the audit result and next task.

Our target: deterministic processing and reconciliation → rule-first preparation agent with local LLM fallback and human review → deterministic analysis-ready data → read-only conversational analyst → Streamlit. Python/SQL computes financial numbers; the LLM plans/categorizes/explains within validated source and capability boundaries.
