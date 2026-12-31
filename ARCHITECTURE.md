# Phase 2.1 architecture

See [categorization internals](CATEGORIZATION.md) for the decision order, broker dictionary, UI, storage, audit and export contract.

`statement_manager.py` is a local Streamlit application. It delegates to `src/statement_manager/`.

* `formats.py` reads UTF-8 CSV, unlocked XLSX, simple HTML, flat JSON and text PDF grids. The reader boundary accepts bytes and returns named tables. Add a verified adapter to ADAPTERS by provider and extension after inspecting a redacted layout and writing regression fixtures. No external model receives uploaded data.
* `normalize.py` suggests explicit header aliases, validates the selected mapping and emits strict Pydantic observations. Unmapped details survive in the original file and source rows. XLSX numeric values come from the cell XML to avoid float rounding. Date cells use openpyxl's typed date interpretation.
* `storage.py` keeps a SQLite database for each trusted owner and immutable file copies under data/statement_manager. A provider directory contains hashed owner and profile folders, then the full SHA-256 digest and the original filename. The database uses the digest as its import key. Each file is archived once per owner, including across profiles. Failure to decode leaves the file available for review.
* At confirmation, the service checks the archived file hash and parses again. A SQLite transaction inserts original logical rows, normalized observations and file status together. Changes to the original are rejected. Filesystem writes and SQLite commits are separate operations. A complete orphan copy can be reused on retry if its checksum matches.
* The UI keeps the selected table in local session state. No shared financial data cache. SQLite and files are unencrypted. Separate owner labels isolate workspaces, without authenticating people sharing one computer. Use a dedicated OS account and loopback only.

The next stage must link observations to authoritative bank movements with reviewed evidence. Never aggregate all observations as settled payments.


## Streamlit UI

The root `statement_manager.py` launcher calls `src/statement_manager/ui/app.py` on each rerun. The UI package contains navigation and intake in `app.py`, adaptive review in `discovery_ui.py`, comparison and export controls in `review_ui.py`, ledger filters in `ledger_ui.py` and category review in `category_ui.py`. Keep parsing, persistence, calculations and workbook generation in the parent `src/statement_manager/` package. New screens should go under `ui/` and call those services.

## Gmail archive

Gmail downloads use a dedicated gmail subdirectory under data/statement_manager/banks/sbi and the existing data/manifest.json. This is separate from the hashed manual upload folders and owner databases. The fetcher and legacy Excel consumers use the same path resolver. Only the manual upload workflow creates Statement Manager observations.


## Schema recognition

`schema.py` checks the first 30 logical rows for approved or recognizable headers. Layout identity is the SHA-256 of sorted, case-folded, whitespace-normalized labels. Matching uses names, never the previous column offsets. New, removed or renamed labels fall back to local alias suggestions. Database writes for new versions share the successful import transaction.

For unfamiliar layouts only, a user action can send up to 16 selected, filtered heading strings with zero-based column indexes and allowed field names to the fixed Ollama loopback endpoint. Up to three aligned example rows preserve payment wording, sign, type and repeated placeholders for the selected columns. The app omits raw cell values, profile, filenames and credentials. Verify that selected strings are actual headings before sharing. Validate response fields and indexes. Model output is displayed as advice only and never executed. Unsupported values still fail normal row validation.


## Local UPI exports

`inbox.py` enumerates only the selected UPI drop folder for the default owner. It excludes managed hash directories and symlinks. A confirmed selection goes through Archive.receive, sharing the existing upload hash and profile rules.

`exports.py` extracts Google activity cells and Navi page rows. `providers.py` recognizes supported table signatures and creates a row-aligned projection for the same strict normalizer. Missing status remains null. Recognized layouts use deterministic parsing without model calls. Metadata, held events and extra worksheets are retained in the archived originals. Unexpected transaction formats block the file. The original generic mapping workflow remains available for other tabular layouts.

## SBI enrichment and review

For Paytm XLSX comparisons, collect reads held self-transfers from the verified original, including on SQLite cache hits. The tuple of date, integer paise and payment reference must identify exactly one SBI movement before its direction is available. The derived observation carries the SBI ID and cannot link to another movement. Its direction and evidence are specific to this comparison and never written into the independent import cache.

Statement Manager converts INR to integer paise at intake. The SBI master reader normalizes debit, credit and balance once. Matching, review groups, thresholds, category identity and totals use these integers directly. Excel and the UI render rupees at the output boundary. The legacy master builder also converts validated INR records to nullable integer paise before comparing duplicates. Its raw SBI loader still requires the missing extract_sheet and validate_statement functions.

The separate SBI enrichment workspace reads the master and selected archived observations or preview-only folder exports. The matcher indexes by date then exact amount and direction. Saved confirmations consume their pairs first. A sole remaining pair links automatically even with different references. For competing rows on either side, resolve mutually unique shared 12-digit references first, then check VPA, merchant, counterparty and time for unresolved ties. Recheck the remaining pool after each pass. Unresolved competition stays open. Missing status remains unknown. Checks for other instruments and accounts are partial. The user verifies the file selection.

The report writer builds a new workbook, checks that each evidence group links to one movement and rereads original SBI columns, including every debit, credit and balance. Only SBI rows contribute to totals. No AI calls are needed for matching.

## Repeated payment PDFs

The repeated-block PDF reader stores source page numbers and builds a masked sequence of field types. After checking saved mappings, the verified Google Pay field order is recognised locally. Unfamiliar orders prompt for approval in the current workspace. On request local Qwen proposes a permutation of six allowed positions. Python validates the permutation, parses source text, checks direction against the instrument and reconciles integer paise to both printed totals. Model output never supplies financial values. Archive approval stores positions under a versioned signature scoped to owner, provider, profile and PDF extension. A direct folder comparison is ephemeral.

## Processed statement reuse

Use the source SHA-256 and the owner's database to locate results. Approved imports take precedence. For CSV and XLSX, read approved observations directly or reuse a checksummed folder_tables entry. For every confirmed import and for folder-only PDF and HTML extracts, processed_statements identifies a verified workbook in the provider's processed directory under owner and profile subdirectories. Existing verified document extracts can be recovered from the former outer cache. Ignore processed directories during discovery. Folder comparison does not approve reusable layouts or create import history.

## Adaptive extraction

discovery.py collects bounded structural descriptions with masked sample types. Only filtered labels, positions, the selected provider, selected model and optional user clarification enter the loopback request. The configuration language uses strict Pydantic models and a fixed set of roles. It cannot execute expressions. Local models can be wrong even on a valid plan.

extraction.py resolves tables in source order. Header indices define section starts and the next header ends each section. Blank lines, repeated headings, preambles and supported summaries have explicit dispositions. Unmapped payments and unfamiliar summaries fail closed. Supported independent checks include labelled count, debit and credit totals, opening and closing balance and successive running balances in chronological order. Image-only OCR requires local Tesseract data and stays limited.

workflow.py re-reads immutable bytes at approval. It commits schema versions, positional source keys, active observations, workbook registration and import audit together. On reprocessing the previous active rows are replaced transactionally. The published files use separate content-based paths. Only an explicitly approved configuration is reusable. The legacy provider adapters keep their separate fast path. Recognition is limited to structures the underlying readers expose.

Adaptive discovery and the older UI suggestion actions record loopback usage when invoked through Statement Manager. Folder-only operations are separate from import metrics. Raw prompts, model responses and private fixture contents do not belong in diagnostics.

## Discovery safeguards

Inspection recognizes short standalone provider titles ending in UPI statement or bank statement within the first ten pre-header rows. A unique title constrains discovery under Other. Title-bearing layouts have distinct fingerprints and may require fresh approval. Existing versions are retained. The title is an untrusted hint.

For fresh discovery without clarification, workflow tests an opposite signed interpretation only for one table on one sheet with both directions present and exactly two directional summary mismatches. The extraction engine reruns every check. Limited evidence, including OCR or equal directional totals, cannot justify the change. The preview shows a warning. Approval still revalidates the selected plan.

## Multiple sources and human categories

Reconciliation groups compatible sources before matching. A representative observation ID preserves the existing confirmation interface. Member IDs resolve to the group on replay. Without a shared reference records compete independently. Only linked groups supply merged details to the ledger and category review. Distinct values appear side by side. The match sheets retain individual records and their provenance. A difference in payee identity isolates the SBI movement from bulk groups.

categories.py separates debit and credit, prioritizes linked VPA, merchant and counterparty, then considers the SBI payee and normalized descriptions. Uninformative rows stay individual. ui/category_ui.py asks for a label and explicit selection. SQLite records one event per selected SBI movement in a transaction, checking for stale decisions. Choices belong to the current owner and remain valid when the UPI selection changes. No keyword categorizer, external service or automatic future rule runs.

## Provisional category review

Basic mapping and adaptive discovery use bounded masked examples. Adaptive plans can map provider_tag. The Paytm XLSX adapter retains Tags and reads historical provider-v1 tags from stored source rows. Older folder-only Paytm caches are rebuilt from their original file. Original normalized workbooks remain untouched.

After comparison, suggest_categories evaluates each unapproved movement using linked provider tags and consistent approved labels within the same direction and similarity group in this comparison. A consistent approved example can refine a matching broad tag. Conflicts and uncertain links remain for manual review. Only a direct provider tag can carry over as tag evidence for another debit to the same party. Inferred labels do not propagate. Only explicit approval or replacement writes category_events. No transaction-level model calls are required.

## Payment descriptions and manual evidence review

Paytm Transaction Details takes precedence over the SBI payee for review grouping when the payment is linked. Normalize whitespace and case for grouping, retain the original description for display and keep directions separate. The group and split tables show the original SBI description beside the linked UPI description and SBI meaning. The workbook preserves all original SBI fields.

The group review and amount-split tables share a full, horizontally scrollable display of SBI movements, linked payment details, categories and matching reasons. Only linked observations supply UPI descriptions and notes. Party falls back to parsed SBI party text. Candidate review remains in reconciliation. The workbook retains the complete enriched schema.

## SBI narration inspection

sbi_details.py parses the local SBI master narration into structured fields. The ledger, category group and workbook use the same parser and definitions. Unknown bank codes remain visible, with no invented expansion. Original bank details stay in the workbook. Parsed party text and remarks can inform suggestions. They never change transaction identity, reconciliation or financial calculations.

## Party-based category suggestions

The party lookup prefers a structured merchant or counterparty, then a named recipient or sender in a linked payment description, then the SBI party field. Text comparisons normalize case and whitespace. Existing group decisions, source conflicts and specific payment tags are evaluated first. Generic labels remain in source data and saved history but do not provide category evidence for other rows. Tag-only differences can yield a suggestion if at most one distinct specific tag remains. Conflicting specific tags require review. Remaining rows can use a consistent approved example from the same party and direction in the current owner's comparison. For remaining debits, party.py checks MERCHANT_CATEGORIES before borrowing a tag from another payment. The editable merchant_categories.json groups names and business endings by category. Lookup normalizes case, punctuation and standard company suffixes, then checks explicit aliases before complete business endings, longest first. Duplicate normalized entries within either index fail validation. An investment platform label identifies the business only and does not infer financial treatment. Unrecognized debits can also use a consistent direct payment tag for the same party. Inferred suggestions never train this lookup.

The optional local Ollama step batches up to ten distinct unresolved debit names per request. User approval is required for persistence. The session cache is scoped by comparison and model. Name-only classification is provisional and must never drive reconciliation, monetary calculations or category writes.

## Transaction type coverage

After saved examples and direct tags, transaction_types.py checks direction-specific phrases in the SBI narration, linked UPI description and linked notes. For structured SBI UPI rows it uses remarks to avoid interpreting reference numbers, addresses or party names as a purpose. Single-word labels require a whole field. Multiword phrases use complete tokens, longest first. Opposing directions, conflicting descriptions or uncertain wording can block a suggestion. There is no inference of refunds based on matching amounts.

The local transaction_categories.json maps selected four-digit merchant category codes to broad app labels. The code meanings were checked against [Stripe's merchant category reference](https://docs.stripe.com/issuing/categories). Codes are strings, including leading zeroes. They are used for debits only. A recognized merchant and a disagreeing code require review. No merchant reference lookup is performed online at runtime. Only a user's approval writes a category event. Generic names, transfers without a stated purpose and unsupported codes can still require manual review.
