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

folder_tables stores folder CSV/XLSX records as normalized JSON with integer paise. Its key combines source digest, provider and version in the local owner's database. It records filename, count, payload checksum and creation time. Imported tabular statements use observations. processed_statements registers PDF/HTML workbook names and checksums per original digest, provider, profile, origin kind and version. Extracted workbooks display rupees.
