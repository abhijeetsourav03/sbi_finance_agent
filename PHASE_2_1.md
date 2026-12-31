# Phase 2.1 technical record

Original snapshot through 820899d on feature/phase-2.1-transaction-categorization, 30 December 2026. The branch started at 815f31a on feature/phase-2-statement-extraction-v2 under the temporary v3 name. The 15 implementation commits below cover 43 changed files. Gmail and the legacy SBI pipeline already existed at the branch point.

[Windows user guide](STATEMENT_MANAGER_GUIDE.md) | [README](README.md) | [Architecture](ARCHITECTURE.md) | [Data dictionary](DATA_DICTIONARY.md) | [Tasks](TASKS.md)

## Implementation history

Read this table chronologically. The [current workflow](#current-categorization-workflow) supersedes older milestone descriptions.

| Commit | Change |
|---|---|
| 6946844 | Added Streamlit uploads, provider and historical profile selection, original archive, validation, normalized observations and SQLite history. |
| b3aeb75 | Separated Gmail SBI downloads from manual imports and retained manifest links. |
| e94d153 | Added approved header layout reuse and optional local model suggestions for unknown labels. |
| 9d4b11d | Added folder discovery and adapters for observed Paytm XLSX, PhonePe CSV, Google Pay activity HTML and Navi PDF formats. |
| b305920 | Added rupee display, SBI matching, local review and reconciliation output. |
| aab5c51 | Recognized reproducible spreadsheet precision artifacts and wrote exact numeric amount tokens. |
| 04e82fe | Restricted the ledger and match review to SBI movements. Extra UPI rows remain source evidence. |
| 75fbcea | Added column explanations, multi-column filters, search and ledger pagination. |
| a36fc50 | Added local Qwen interpretation of masked PDF payment blocks and checks against printed sent and received totals. |
| a1f1f0c | Recognized a known Google Pay PDF format directly and added an inline local model retry. |
| e639ede | Reused verified payment workbooks by source digest. |
| 1c3bbe0 | Moved document extracts under provider folders and cached folder-only tabular comparisons in SQLite. |
| f113a20 | Added generic structural inspection, validated versioned plans, Python extraction, adaptive memory and normalized Excel for confirmed imports including CSV and XLSX. |
| a15dc3c | Exposed adaptive preview, corrections, schema history, validation and downloads in Statement Manager. |
| 820899d | Incorporated explicit statement titles into layout matching, tested signed interpretations against independent totals and added an unseen-provider experiment. |

## Execution path

The entry point is statement_manager.py. Modules below live in src/statement_manager. The app exposes Statement Manager, SBI enrichment and Learned schemas. Python performs financial calculations. Ollama is optional and runs on loopback.

1. **Intake.** storage.py and inbox.py register originals using SHA-256. The same bytes under another filename in the same owner database resolve to the existing import, even if a different profile is selected. Folder discovery skips managed outputs. Gmail downloads in data/statement_manager/banks/sbi/gmail/ use data/manifest.json and do not automatically populate imports.
2. **Inspection.** formats.py, providers.py, exports.py and pdf_layout.py handle tabular files and recognized provider exports. Generic input includes UTF-8 CSV, XLSX, simple HTML tables, flat JSON arrays and regular PDF grids. Limited local OCR needs English Tesseract data and a recoverable table. Dedicated BHIM and CRED layouts still need representative validation.
3. **Discovery.** schema.py supports header suggestions. discovery.py describes header candidates, typed samples, summary positions and repeated rows. The structure fingerprint is separate from the file hash. The latest approved compatible plan is tried and validated before a new model request. The user can request local discovery or clarify the layout. The default model is qwen2.5-coder:3b, configurable via STATEMENT_MODEL. Treat labels and clarifications as sensitive. Prompts use structural samples and can include header text, titles and user input.
4. **Execution.** Pydantic DocumentPlan and TablePlan constrain roles, currency, dates, sign conventions, status maps and literal transformations. extraction.py and normalize.py parse in Python. No generated code runs. Amounts are integer paise internally. Identifiers stay strings. Missing optional evidence stays absent. Adaptive checks include duplicate identifiers, dates, precision, row counts, totals and balances where present. Failed validation blocks import. Limited evidence requires inspection. Verification of sums cannot establish merchant purpose.
5. **Approval.** workflow.py records preview and review results, rereads the source on approval, versions changed configurations and replaces active observations for the digest in a SQLite transaction. processed.py publishes the same normalized records to Excel. Prior outputs remain available. A schema correction requires a fresh comparison and report.
6. **Enrichment.** ui/review_ui.py loads the prepared SBI workbook and processed.collect gathers the selected UPI evidence. enrichment.py calculates the links. ui/ledger_ui.py displays a filtered view. report.py builds and reads back the complete output ledger. Filters never remove rows from that export.

## Storage and recovery

Paths below assume the default local owner and project data directory. STATEMENT_ROOT changes the manager root. STATEMENT_OWNER selects a separate owner database. Short hashed folder names are identifiers, not encryption. Protect the files using local access controls.

| Location | Contents and lifetime |
|---|---|
| data/processed/sbi_master_transactions.xlsx | Existing SBI input. Reads Master Transactions. An uploaded override applies to the comparison. Enrichment never rewrites the master. |
| data/statement_manager/&lt;owner hash&gt;.sqlite3 | Persistent import history, normalized observations, templates, processing metrics, cached folder tables and human decisions. |
| data/statement_manager/&lt;provider path&gt;/&lt;owner key&gt;/&lt;profile key&gt;/&lt;file hash&gt;/&lt;original name&gt; | Archived source bytes. Provider paths include upi/paytm, upi/google_pay, banks/sbi, banks/other and other. |
| data/statement_manager/&lt;provider path&gt;/processed/&lt;owner key&gt;/&lt;profile key&gt;/ | Per-statement normalized workbooks. Look for Normalized payments, Extraction and, where supplied, Source fields. The app can download CSV separately. |
| Streamlit session | The current comparison inputs and preview. Automatic matches are recomputed. SQLite does not maintain a separate final enriched ledger table. |
| data/processed/sbi_enriched_transactions.xlsx | Optional local report. The default owner can request exclusive creation. An existing file prevents replacement. No automatic dated versions. |
| Browser download location | Independent snapshot from Download enriched workbook. Save each revision with a distinct name. Later confirmations do not update existing Excel files. |
| data/adaptive_demo/ | Isolated synthetic experiment workspaces. No production dependency. |

**Folder comparison differs from import.** A folder-only CSV or XLSX can be compared from a SQLite cache without generating a workbook. PDF and HTML extraction can create provider workbooks during comparison. A confirmed import produces its own normalized workbook. A normalized payment workbook represents one source. The enriched report represents the entire selected SBI master.

### SQLite tables

| Table | Role |
|---|---|
| imports | Original digest, filename, provider, profile, current state, configuration, errors, date range and count |
| source_rows, observations | Original row cells and active normalized payments with provenance |
| layouts, document_schemas | Basic or provider templates and versioned adaptive plans by provider, profile, format and structure |
| processing_runs | Proposal, review and processing history, version, metrics, validation statistics and output references |
| folder_tables, processed_statements | Cached tabular payloads and verified workbook metadata including checksums |
| match_events | Confirmation and undo events for the comparison scope |

A comparison scope incorporates the SBI workbook bytes, selected source labels and digests, optional account suffix and relevant adaptive configurations within the owner workspace. Reselect the same inputs to recover decisions. Even resaving a workbook can change its bytes. If the selection changes, review the new comparison before exporting. Back up the entire manager directory while the app is closed, plus original folder sources, the SBI master, any override workbook and downloaded reports. Git excludes private data.

## Matching and workbook checks

SBI supplies every movement and amount. Python groups eligible UPI observations by date, amount in paise and direction. It groups repeated identified observations and excludes incompatible instruments, incompatible account suffixes and recognized held statuses or instruments. Missing status can still be eligible. Account filtering cannot identify unlabelled instruments. The implementation uses heuristics for other-bank and wallet text. Refund wording alone does not exclude a credit.

A unique remaining one-to-one pair links automatically, even with different references. Only ties trigger reference comparison and then supporting name, VPA or time checks. Unresolved ties are ambiguous. A manual confirmation consumes one available observation. Only exact or confirmed links populate UPI detail columns. An unresolved row can still be exported with review required. Extra UPI observations never create SBI rows.

| Report worksheet | Meaning |
|---|---|
| Enriched Transactions | Original SBI columns plus match status, evidence, review flag and linked UPI details including source identifiers |
| Exact Matches | Automatically linked evidence |
| Confirmed Matches | User-approved evidence |
| Probable Matches | Unconfirmed one-to-one candidates |
| Ambiguous Matches | Competing possibilities. Multiple rows may refer to one SBI transaction. |
| Unmatched SBI Transactions | SBI rows with no remaining candidate |
| Reconciliation Summary | SBI counts, match counts, derived opening balance, debits, credits and closing balance |
| Validation Report | Preserved row count, source balance discontinuities and reproducible Excel precision corrections |

Use Enriched Transactions for ledger totals. Adding the evidence tabs would double count payments. The opening balance is derived from the first row. Source balance gaps are reported and remain for review. An older workbook containing only Enriched Transactions and Overview predates this report format. Check the newly downloaded workbook if those are the only tabs you see.

## Synthetic experiments and verification

adaptive_experiment.py creates a fresh workspace per run under data/adaptive_demo. The original run uses temporary directories for shifted SBI and signed UPI fixtures. The run_orbit function uses orbit-prefixed directories and two fictional Orbit CSVs. Each workspace uses the synthetic owner and can contain CSV originals, SQLite files, learned configurations and normalized Excel workbooks. The default app reads data/statement_manager. Demo approvals do not train a model or populate a personal workspace. Leave demo files separate. The normal UI requires no demo run.

The implementation milestone recorded 132 passing tests including the sign approval UI. The [baseline audit](ADAPTIVE_BASELINE.md) and [live Ollama results](ADAPTIVE_EXPERIMENT.md) distinguish mocked tests from measured calls. In the Orbit run the model reversed both signs. Python checked the opposite convention using the printed count and both totals. Two scripted approvals yielded four correct fixture rows across two files with one model call. The second file reused the configuration. This small sample does not establish accuracy for every provider.

Run the following from the repository root for a synthetic regression check. The separate live experiment requires local Ollama and writes demo artifacts.

~~~
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -c "from adaptive_experiment import run_orbit; run_orbit()"
~~~

## Current categorization workflow

Updated 1 January 2027. See the [current categorization architecture](CATEGORIZATION.md). The original history ends at `820899d`. Documentation checkpoint `6388629` was followed by these changes on Phase 2.1.

| Change | Commits | Result |
|---|---|---|
| Grouped review | `4d2ba4f`, `33a560f`, `0c5599d` | Combined linked observations, replaced the legacy keyword CLI, introduced provisional labels, saved corrections and amount splits. |
| Payment descriptions and SBI fields | `b70a70b`, `92ff74b`, `85a0a57` | Used Paytm transaction details for grouping, removed special refund matching and exposed SBI narration fields. |
| Reconciliation and money | `6df2f71`, `ab97e23`, `bc02805` | Restricted tie-breaks to competition, recovered qualifying unsigned self-transfers and kept ledger calculations in integer paise. |
| Review display | `f88ad6c`, `339f0d8`, `667ff9c`, `c2cda2a` | Added matching explanations and a full worksheet view. The brief refund-pairing feature was reverted. |

### Working changes after c2cda2a

* **Comparison.** A missing sign in a recognized Paytm self-transfer can use the direction of a unique SBI movement sharing its date, amount and reference. This happens only during comparison. Other unsigned rows stay held. Ordinary unique eligible pairs can link despite different references. A match is evidence for enrichment, never proof of purpose.
* **Review.** The group and split tables now include original SBI and linked UPI descriptions, plain-language SBI meanings, broker names and evidence, source details and category guidance. Date and amount stay pinned in the main table. Search saved labels and enter new ones in one field. Focus moves to Save category after a valid choice with selected rows.
* **Decisions.** Review by party or proposed category. Split selected payments at a rupee threshold, choose where equality goes and save both sets together. Filter by saved category to reclassify specific transactions. Labels may be a single name or `Subcategory | Main category`. Clearing appends a new event. No standing rule is created.
* **Storage.** The latest `category_events` entry for each SBI movement controls the saved label. The identity uses the SBI ID, date, original details, reference, debit, credit and balance in paise. Changing UPI selections can change proposals but leaves unchanged SBI movement identities intact. Match confirmations use a separate comparison scope.

### How suggestions are chosen

1. Keep the existing saved decision. Hold ambiguous links, conflicting specific tags and relevant source discrepancies for review.
2. Compare consistent approved examples in the group with the direct provider tag. A conflicting main category prompts review. A generic tag such as Miscellaneous is retained as source data and skipped for inference. Generic saved labels do not spread.
3. Check consistent approved decisions for the same normalized party and direction across groups. Check explicit direction-compatible transaction wording in bank text, linked descriptions and notes. Unclear or contradictory wording may leave a row unresolved.
4. For debits, check merchant category codes, merchant aliases and business endings. Disagreement between the code and recognized business calls for review. A consistent specific tag from another debit to the same party can help if these checks yield nothing.
5. Optional local Ollama assistance checks eligible unresolved debit names in batches of ten. The default is `qwen3:4b`, configured with `STATEMENT_PARTY_MODEL`. Approvals alone write category history. The app does not train a personal model.

The [merchant catalog](src/statement_manager/merchant_categories.json) and [transaction catalog](src/statement_manager/transaction_categories.json) currently cover 932 normalized names, 197 business endings, 257 merchant codes and 349 distinct phrases or standalone terms across 108 labels. These are coverage counts, not measured accuracy. See [architecture](ARCHITECTURE.md), [field definitions](DATA_DICTIONARY.md) and [review instructions](STATEMENT_MANAGER_GUIDE.md#5-categorize-similar-transactions).

### Category export and validation, 1 January 2027

The first categorized workbook was built and checked against the local master and owner history. The [offline audit](CATEGORY_AUDIT.md) compares the exact SBI rows and amounts, match counts, running balances and saved labels before generating a private workbook. It identifies potential label variants, parent inconsistencies, source conflicts and transfers requiring financial interpretation. Keep the results private. The next step is to decide which variants to unify, review material flags and agree the treatment rules. The regression suite passed 290 tests, including synthetic stale exports, balance gaps, duplicate rows and mismatched summaries.

### Limitations and next step

The legacy raw SBI loader still lacks `extract_sheet` and `validate_statement`. Use the existing validated master. BHIM and CRED layouts still require verification against supplied exports. Natural-language standing rules, anomaly queues, a personal classifier and gated analysis-ready publication remain pending. The eight-sheet enrichment workbook is available now. The Android and AutoGen workstreams remain separate.

Check the [category quality audit](CATEGORIZATION.md#quality-audit) before beginning the [deferred model comparison](HYBRID_CATEGORIZATION_PLAN.md).
