# Local financial data preparation

The Statement Manager stores source observations before reconciliation. The available providers are SBI, Other bank, Google Pay, PhonePe, Paytm, Navi, BHIM, CRED and Other. A provider selection identifies provenance. Only locally verified layouts qualify for provider adapters.

The user chooses a local profile alias, uploads one or more files, checks suggested or manual mappings and confirms each file. Preserve filenames, original bytes and source records. Reject duplicates by SHA-256 within the owner's workspace. Block partial imports and show row errors. Preserve unknown fields as null. Keep currencies limited to INR and integer paise.

The existing Gmail pipeline and original SBI workbooks remain separate. No live model, reconciliation, categorization or publication runs at intake. See [TASKS.md](TASKS.md) for later acceptance criteria.


## Adaptive schema recognition

Default to zero model calls. Reuse only explicitly approved layouts. Revalidate every row and require confirmation for every file. Optional local help can suggest mappings for user-selected unfamiliar labels. No provider-specific claims follow from a template match.


## Folder workflow

For the local workspace, discover provider files including nested export folders. Require explicit profile selection and separate preview and import steps. Keep unclear payment directions, non-payment activity and supplementary exports out of directional totals. Never execute uploaded HTML or infer transaction success from missing status.

## SBI enrichment and review

Enrichment is explicitly initiated after intake. Preserve every SBI movement and never add observations to its totals. Require equal date, exact amount and direction before considering references. Only SBI rows can initiate match review. Ignore extra, duplicate, conflicting and non-final UPI records during enrichment. Preserve the originals at intake. Only linked details can inform categorization. Present money in rupees while retaining exact arithmetic.

## Repeated payment PDFs

Allow explicit local schema assistance for repeated payment PDFs. Supply only masked field types. Reject incomplete blocks, invalid positions, conflicting directions and unbalanced totals. Reuse a template only after approval. Keep the SBI ledger authoritative.

## Processed statement reuse

Reuse validated UPI data by source hash. Keep CSV and Excel records in SQLite and generate extracted workbooks only for PDF and HTML sources. Store extracts under the provider, isolate owners and profiles and exclude processed folders from input discovery. Preserve original statements and consolidate SBI results in the outer processed directory.
