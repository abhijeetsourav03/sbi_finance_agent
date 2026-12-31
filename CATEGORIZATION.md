# Phase 2.1 categorization architecture

Updated 1 January 2027. [Quick start](README.md) / [Operating guide](STATEMENT_MANAGER_GUIDE.md) / [Intake and discovery](ARCHITECTURE.md) / [History and recovery](PHASE_2_1.md) / [Fields](DATA_DICTIONARY.md).

## Data flow and boundaries

~~~text
Prepared SBI master ------------------------> one ledger row per SBI movement
Imported or folder UPI files -> observations -> reconcile -> links or candidates
Owner SQLite match_events --------------------^
Owner SQLite category_events -> approved labels -> proposals -> review -> append decisions
                                                   |              |
                                           optional Ollama     rebuild workbook
                                                                  |
                                              private audit <- Excel snapshot
~~~

The entry point is `statement_manager.py`. Paths below refer to `src/statement_manager/`. Python handles validation, matching and integer paise. Excel presents rupees. No Android notifications, Gmail session, cloud AI or chatting agent are needed during categorization.

1. **Intake.** `storage.py` keeps owner-specific source files, hashes and SQLite records. `normalize.py` validates observations. `discovery.py` and the adaptive UI handle unfamiliar tables using bounded structural examples and local model proposals. Approved extraction configurations and party suggestions have separate lifecycles. See [schema memory and processed files](ARCHITECTURE.md#adaptive-extraction). Comparing a folder export does not automatically import it.
2. **Selection.** `ui/review_ui.py` reads a prepared `Master Transactions` sheet. The default local path is `data/processed/sbi_master_transactions.xlsx`. An uploaded master overrides it. Select only UPI exports for this account. The four-digit suffix helps where identifiable. Empty selection permits SBI-only review. Changing sources invalidates the in-session comparison. Existing imports and original workbooks remain intact.
3. **Eligibility.** `enrichment.py` checks dates, amounts, unique IDs, balances and a single positive side. Legacy numeric precision artifacts require exact writer reproduction and are reported. Unknown statuses may pass if blank. Unsupported statuses, other instruments and identified other banks can be held. A qualifying unsigned Paytm self-transfer may take direction from one SBI row agreeing on date, amount and reference during comparison.
4. **Reconciliation.** Group compatible sources sharing a single 12-digit identifier, date, amount and direction. Match on date, paise and direction. A unique eligible pair can link with different references. Only ties require additional reference and payment evidence. Probable and ambiguous possibilities remain separate until confirmed. Extra UPI payments never add SBI rows. A linked group supplies complementary values, with differing values separated by ` | `. Individual observations remain on the match sheets. Exact means the matching rule succeeded. It cannot prove transaction purpose.
5. **Replay.** Match confirmations and undo events use `match_events` keyed by comparison scope and bank ID. The scope depends on workbook bytes, source selection and hashes, account suffix and relevant adaptive plans. Category replay uses a different, movement-level identity described below.

## Grouping and decisions

`categories.py` separates debits and credits, then groups by the first usable key. Disagreements in merchant, counterparty, VPA or distinct Paytm descriptions isolate a row. Otherwise try meaningful Paytm Transaction Details, VPA, merchant, counterparty, SBI UPI name, meaningful app description and finally meaningful bank narration. Numeric references are stripped from grouping text. A reference-bearing fallback or empty boilerplate stays individual. Groups sort by descending size and then key. Grouping changes selection convenience only.

### Suggestion precedence

| Step | Evidence and stop conditions |
|---|---|
| 1 | Replay the latest saved category. Leave probable or ambiguous matches for human review. |
| 2 | Check direct tags across linked sources. Malformed tags, multiple distinct specific tags or non-tag differences block suggestions. Ignore generic fallback tags when seeking a better label. |
| 3 | Compare approved non-generic examples in the same group. Several labels or a main category disagreeing with the direct tag require review. Otherwise use the consistent example, then a direct tag. |
| 4 | `party.py` prefers merchant, counterparty, named recipient or sender from linked wording, then SBI party text. Seek a single approved example for the normalized party and direction across groups in this comparison. Conflicting approvals require review. |
| 5 | Check broker identity conflicts, then `transaction_types.py` reads explicit direction-compatible phrases from SBI text, linked descriptions and notes. Structured UPI rows contribute SBI remarks. Payee-only descriptions are skipped. Longest complete token sequences win. Single words must fill the field. Uncertain, conflicting or opposite-direction wording may block inference. |
| 6 | For debits, compare four-digit merchant codes against the merchant or broker dictionary. Disagreement requires review. Use a recognized code or business, then a consistent direct tag observed on another debit to this party. Inferred suggestions cannot train further suggestions. |
| 7 | Optional local party recognition proposes labels for eligible remaining debit names. Unrecognized rows can remain open. |

`merchant_categories.json` stores exact aliases and complete business endings, longest ending first. Unicode, capitalization, whitespace and common company suffixes are normalized. `transaction_categories.json` stores code mappings and phrases by direction. `brokers.json` associates 29 platforms with entities, aliases, selected truncated names and source URLs. A shortened match is tentative. Review **Broker evidence** and the actual broker ledger. Neither funding a trading account nor withdrawing cash establishes a particular trade or return.

`sbi_details.py` preserves original narration alongside parsed party, operation, reference, bank, address, remarks, trailing identifier, branch and residual text. REF alone cannot establish a refund. CBDC LOAD and REDM explanations depend on the movement direction. Verify wallet ownership independently. These hints never assign categories.

### Local AI

`STATEMENT_PARTY_MODEL` defaults to `qwen3:4b`. `schema.local_json` calls Ollama on loopback port 11434 with a constrained JSON response and no remote fallback. Party checks use at most ten distinct eligible names per request. Names can be sensitive. Amounts, notes and saved histories are excluded from this prompt. Invalid outputs are rejected, generic answers suppressed and results cached in the Streamlit session by scope and model. Closing the session can discard proposals. A saved label does not retrain a model.

## Review and persistence

`ui/category_ui.py` builds the main and split previews from `report.enriched_row` plus match reasons, party, explanatory text and UPI movement details. Only linked observations populate UPI fields. The selected SBI IDs control writes. The main table pins date and amount. Prior decisions are excluded from default selection. Filtering by current category groups across parties by direction. Explicitly select rows before replacing or clearing.

* Accept a shared suggestion or use the searchable category control. A label contains 1 to 100 printable characters. `Metro | Travel` means subcategory Metro and main category Travel. A single label is the main category. Use only one separator. Changing a valid field with rows selected moves focus to Save. An explicit save is still required.
* Split by a positive rupee cutoff. Equality defaults to the lower group and can be moved to the higher group. Both groups must be nonempty and disjoint with different labels. Both sets save in one transaction. No recurring threshold rule is created.
* `categories.movement` hashes the JSON array of SBI transaction ID, normalized date, details, reference, debit or zero, credit or zero and balance, using integer paise. An unchanged SBI movement survives a different UPI selection or appended history. A changed identity needs renewed review.
* `_save` uses `BEGIN IMMEDIATE`, compares the latest decision to the displayed value and appends one `category_events` record per selected movement. A stale conflicting update aborts the batch. Highest event ID wins. Clearing appends NULL. Restore a prior label by selecting and saving it again. History stores event, movement hash, category and timestamp. It does not capture the full suggestion rationale or a durable reusable rule.
* The owner database is under `data/statement_manager/`. Back up the entire folder while the app is closed, the master, source exports and reports. Owner separation is local file separation. Keep private files outside Git.

## Export contract

`report.workbook` builds a new eight-sheet snapshot and rereads the original SBI fields. The output column count depends on the master. With twelve original columns the current enriched sheet has 62 columns. Only **Enriched Transactions** counts toward ledger totals. [Worksheet descriptions](PHASE_2_1.md#matching-and-workbook-checks) explain the other seven. A match sheet can contain multiple observations per movement. **Review required** covers outstanding candidate links or differences between linked sources. Full category coverage can coexist with these flags and unmatched SBI movements.

The original SBI data and earlier exports remain in place. The optional local copy uses exclusive creation. After corrections download a new dated file. Suggestions and evidence are recomputed and may be blank after approval. The workbook contains labels, not a financial treatment model. No automatic expense, income, profit or savings classification follows from direction alone.

## Quality audit

Use the separate read-only [audit procedure](CATEGORY_AUDIT.md) after each export. Resolve material differences and document treatment decisions before producing analytical summaries. The [hybrid experiment](HYBRID_CATEGORIZATION_PLAN.md) remains separate. No personal model has been trained.
