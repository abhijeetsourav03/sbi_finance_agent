# Statement Manager data dictionary

| Table | Grain and fields |
|---|---|
| imports | One file per owner and SHA-256 digest. Provider, account/profile alias, original filename, UTC creation, state, detected schema, confirmed mapping, validation errors, saved count and first/last observed dates. |
| source_rows | One logical row in the confirmed table, including the header and metadata. JSON cells preserve text and unselected columns. The archived file preserves original bytes and other sheets. |
| observations | One validated nonblank transaction row. ID hashes file digest, sheet and logical row number. Points to source_rows. Stored fields include explicit day, positive integer amount_paise and debit or credit columns. Full validated record stored as JSON. |

Observation JSON includes file, provider, profile, SHA-256, sheet and 1-based logical row number. Date is ISO, time optional including offset if supplied. Source status, source record ID, narration, bank reference, UPI transaction ID and reference, counterparty, merchant, VPA, payment method, MCC and notes are optional strings. Preserve IDs with leading zeros by storing them as text in the export. A canonical transaction ID remains null pending reconciliation.

An import count measures observations, including any pending and failed rows. Dates are observed bounds only. Gaps are reported between nonadjacent spans for the same provider and profile. Overlaps do not prove duplicate payments. There is no inference of income, expense, success or statement completeness.


## layouts

One approved version per owner database, provider, profile, file extension and header-set signature. The config stores field-to-header names, source units and date order. Version, approval time and approving import digest provide history. Latest version wins within this scope. No example transaction values enter the layout template.


## Provider imports

Provider-v1 config stores the selected table, header index, metadata count and review reasons keyed by 1-based source row. Held rows are accessible through source_rows without creating directional observations. Supporting Google CSVs stay at file level, outside observations.

Paytm uses explicit signs and preserves the supplied UPI reference. PhonePe supplies direction, provider ID, instrument and UPI reference. Navi logical rows carry a PDF page number and the labelled UPI transaction ID. Google activity stores the reported status if recognized and the explicit IST timestamp. Activity descriptions are evidence, not verified merchant identities.

## SBI enrichment and review

Normalized displays use rupees with two decimals. Storage retains amount_paise as an integer. Original previews and source units remain unchanged. The enriched ledger preserves SBI column values and order, appending Match, Evidence, Review required and UPI fields. Match values are Exact, Confirmed, Probable, Ambiguous and Unmatched. Only Exact and Confirmed carry linked source data. Review required indicates open candidate links. The main sheet omits redundant UPI amount, date and direction columns. Enriched SBI transactions counts exact and confirmed links. Unmatched refers only to SBI rows. UPI-only records have no report sheets or review tasks.

The owner database records match_events in event order. Scope binds the bank workbook hash, source labels and hashes and optional account suffix. A null observation ID undoes a confirmation.

## Repeated payment PDFs

The UPI payment blocks table retains the timestamp, amount in INR, direction, original activity, UPI reference as text, instrument, counterparty and one-based PDF page. Status and merchant remain unknown unless separately supplied. Source row numbers count logical rows in this table including its header.

## Processed statement reuse

folder_tables stores folder CSV/XLSX records as normalized JSON with integer paise. Its key combines source digest, provider and version in the local owner's database. It records filename, count, payload checksum and creation time. Imported tabular statements use observations. processed_statements registers normalized import and PDF/HTML extraction workbook names and checksums per original digest, provider, profile, origin kind and version. Extracted workbooks display rupees.

## Adaptive imports

- document_schemas stores each approved plan by provider, profile, suffix, structure signature and revision. The plan contains schema_version, document_type, provider, source_format, currency, tables and ambiguities. The revision increases when approved settings change. The grammar version is independent. Creation, last use and validation statistics are recorded.
- processing_runs records source digest, event, plan, metrics, statistics, version and workbook name. Preview, review, approval, import and reprocess events preserve the history of corrections. Calls, latency and Ollama token counts apply to discovery where available. Review counts are validation issues, which can include summary mismatches.
- Multi-table imports use contiguous internal source keys. Observation JSON keeps the source sheet and one-based row within that sheet. Source fields in Excel retains original cells, table and row, including unmapped metadata, plus page numbers for PDF grids. Provider-specific payment blocks retain the page in their original projected fields.
- Normalized payments stores decimal rupees, references as text and original SHA-256. Extraction carries revision and validation status. CSV contains the standard fields, rupee amount and revision. Excel preserves auxiliary metadata.

## Adaptive preview evidence

processing_runs.statistics.mismatches lists failed source summary labels. When Python suggests reversing signs, metrics.original_direction stores the initial signed strategy and metrics.original_validation stores the first validation counts, totals in paise and failed checks. The saved preview plan differs from that proposal only in its direction. The review count measures issues and may include document-level mismatches.

## Category decisions and combined evidence

The owner database stores category_events(event, movement, category, created). Movement is a SHA-256 fingerprint of the SBI transaction ID, normalized date, details, reference, debit, credit and balance. Amounts use integer paise. The latest event wins. A null label clears a decision. Changing identity fields requires fresh review. Names are free text up to 100 printable characters.

Your category is the current user label. A blank is unassigned. UPI source count measures linked source rows. Source differences lists disagreements in merchant, counterparty, VPA, MCC, time or instrument. Review required covers unresolved match candidates and flagged linked differences. Evidence sheets may repeat SBI IDs. Financial totals use each SBI movement once.

The ledger and Excel export retain the full label in Your category. For a two-part label such as Metro | Travel, Main category is Travel and Subcategory is Metro. A single label populates Main category only. The split is derived on display and export without rewriting SQLite history.

provider_tag preserves a provider's category string separately from MCC and user labels. Suggested category is provisional. Category evidence identifies the reason or need for manual review. Your category, Main category and Subcategory stay empty until a decision is saved. Review required continues to describe reconciliation and source conflicts independently of category approval.

## SBI narration columns

The enriched and unmatched worksheets retain the original details and reference columns. Derived columns use the same labels as the ledger.

- **SBI posting**, **SBI posting meaning**, **SBI channel**, **SBI operation**, **SBI operation meaning** preserve codes and distinguish verified expansions from unresolved codes.
- **SBI narration reference** is the identifier in supported UPI, NEFT or IMPS patterns. It is distinct from the original reference column and the app-supplied UPI reference.
- **SBI party text**, **SBI UPI address text** and **SBI remarks** can be fragments. No missing characters are inferred.
- **SBI bank code**, **SBI bank name** and **SBI narration IFSC** describe the institution code supplied in the narration. The name lookup is partial. See the [NPCI bank list](https://www.npci.org.in/PDF/nach/live-members-e-mandates/E-Sign-live-bank-list-9-Apr-2025.pdf) and [RBI NEFT FAQ](https://www.rbi.org.in/CommonPerson/english/scripts/FAQs.aspx?Id=274).
- **SBI trailing ID** preserves a separate numeric token before AT. **SBI branch code** and **SBI branch** preserve the printed branch. **SBI remaining text** shows unparsed material. Codes and identifiers remain text to preserve leading zeroes.

## Money units in reconciliation

The in-memory SBI fields debit, credit and balance contain integer paise or null for an empty cell. A zero balance is valid. UPI and mapped bank observations use positive integer amount_paise and a separate direction. For example, INR 10.09 is 1009 paise. Only the SBI ledger contributes to bank totals. Workbook money cells and review filters use rupees. Original source cells are preserved.

## Provisional classification

The optional mcc field is a source-supplied four-digit merchant category code. Merchant codes describe a business type and cannot establish an individual purchase. Suggested category contains an unsaved proposal. Category evidence identifies its source. Your category holds a saved decision. Merchant names, MCCs and transaction wording are used for interpretation only. They do not change amounts, directions, SBI matching or bank totals.

### Broker details in category review and Enriched Transactions

| Field | Meaning |
|---|---|
| Broker platform | Platform associated with a recognized SBI or linked app name. Blank for unknown or conflicting identities. |
| Associated broker entity | Company listed for the platform in the local broker dictionary. This can differ from the historical counterparty. |
| Broker evidence | Matched wording, a possible match on a known shortened name, or a conflict between platforms. |

These display fields do not participate in reconciliation. Investment platform is a provisional debit label. Check transaction purpose separately.

## Private category audit

The [audit workbook](CATEGORY_AUDIT.md) uses snapshot Excel row numbers and SBI transaction IDs for traceability. Categories contains one row per saved label including any unassigned bucket. Debit and credit amounts are aggregated separately using integer paise and exported in INR. Check flags can overlap. Never sum review reason counts as independent transactions.
