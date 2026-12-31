# Local financial data preparation

The Statement Manager stores source observations before reconciliation. The available providers are SBI, Other bank, Google Pay, PhonePe, Paytm, Navi, BHIM, CRED and Other. A provider selection identifies provenance. Only locally verified layouts qualify for provider adapters.

The user chooses a local profile alias, uploads one or more files, checks suggested or manual mappings and confirms each file. Preserve filenames, original bytes and source records. Reject duplicates by SHA-256 within the owner's workspace. Block partial imports and show row errors. Preserve unknown fields as null. Keep currencies limited to INR and integer paise.

The existing Gmail pipeline and original SBI workbooks remain separate. Only explicit user action invokes local discovery. Reconciliation and categorization are separate from import. See [TASKS.md](TASKS.md) for later acceptance criteria.


## Adaptive schema recognition

Default to zero model calls. Reuse only explicitly approved layouts. Revalidate every row and require confirmation for every file. Optional local help can suggest mappings for user-selected unfamiliar labels. No provider-specific claims follow from a template match.


## Folder workflow

For the local workspace, discover provider files including nested export folders. Require explicit profile selection and separate preview and import steps. Keep unclear payment directions, non-payment activity and supplementary exports out of directional totals. Never execute uploaded HTML or infer transaction success from missing status.

## SBI enrichment and review

Enrichment is explicitly initiated after intake. Preserve every SBI movement and never add observations to its totals. Require equal date, exact amount and direction before considering references. Only SBI rows can initiate match review. Link a unique eligible pair even when references differ. Use reference and payment details only to resolve ties on either side. Leave unresolved ties for review. Ignore extra, duplicate and non-final UPI records during enrichment. Preserve the originals at intake. Only linked details can inform categorization. Present money in rupees while retaining exact arithmetic.

## Repeated payment PDFs

Allow explicit local schema assistance for repeated payment PDFs. Supply only masked field types. Reject incomplete blocks, invalid positions, conflicting directions and unbalanced totals. Reuse a template only after approval. Keep the SBI ledger authoritative.

## Processed statement reuse

Reuse validated UPI data by source hash. Keep active records in SQLite. Generate an independent normalized workbook for every approved statement, including CSV and Excel. Store extracts under the provider, isolate owners and profiles and exclude processed folders from input discovery. Preserve original statements and consolidate SBI results in the outer processed directory.

## Adaptive document processing

Inspect generic tables, find compatible approved configurations and validate all proposed fields and transformations. Require review before activation, especially for date, signed amount, direction and counterparty semantics. Preserve prior versions and the previous active observations on failure. Restrict executable operations to deterministic Python validators. Distinguish limited evidence from independent financial validation. Preserve unknown values, original source cells and file provenance. Support direct uploads for simple HTML and flat JSON in addition to CSV, XLSX and searchable PDF.

## Signed document review

For a new single-table proposal, Python may suggest the opposite sign convention only when the printed count agrees, both directional totals disagree and the alternate interpretation passes full verification. Display the change and require explicit sign confirmation. Preserve manual choices. Equal totals provide limited sign evidence.

## Grouped category review

Allow users to label selected SBI movements even without UPI evidence. Grouping helps selection and never assigns a label by itself. Preserve unassigned rows, exclude already assigned rows from the default selection and support corrections. Show the count, date range, total in rupees and individual movements before saving. Include the current human label in the ledger and report.

For the same movement, retain complementary observations from multiple sources when a single shared 12-digit identifier, date, paise and direction agree. Conflicting recognized account endings require review. A source group may enrich at most one SBI movement.

## Current categorization contract

Keep provisional suggestions separate from approved labels. Use specific provider tags, compatible approved examples, explicit direction-aware wording and merchant evidence. Preserve generic source tags but continue checking for a meaningful suggestion. Never automatically reuse a generic saved label on another payment. Conflicts and unsupported purposes can remain open. Only explicit user actions save, replace or clear decisions.

Show SBI narration, linked UPI descriptions, code meanings, broker evidence, party, notes, match reason, categories and source fields directly in group review. Use one searchable category input per group. Support filtering by existing label, direction and selected rows. Keep the full enriched workbook independent of UI column order. The optional local name check is for unresolved debit parties. The [personalized model comparison](HYBRID_CATEGORIZATION_PLAN.md) is a future experiment.

## Post-export quality check

Compare the local snapshot against every original master row, latest category decisions, hierarchy, summary counts, amounts and running balances. Report possible label variants and treatment questions separately. Do not mutate the master, owner history or exported snapshot. Keep private outputs under the ignored data directory. See [audit procedure](CATEGORY_AUDIT.md).
