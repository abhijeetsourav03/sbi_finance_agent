# Phase 2.1 plan and audit

Initial branch `feature/phase-2.1-transaction-categorization` was renamed from v3, created from `feature/phase-2-statement-extraction-v2` at 815f31a. Clean working tree, no tracked automated tests. README describes the older Gmail pipeline. The five project memory documents on Phase 4 describe a different checkout. Use their exact money, provenance and sidecar conventions without importing the agent.

## Active checkpoint, 1 January 2027

- [x] Complete first-pass labeling and rebuild the enriched workbook. Preserve historical reports.
- [x] Document group review, searchable labels, focus behavior, broker evidence and category replay in [categorization architecture](CATEGORIZATION.md).
- [x] Compare the local snapshot to the master and saved decisions. Generate a private [quality audit](CATEGORY_AUDIT.md) with category inventory, possible variants and treatment prompts.
- [ ] Review flagged source differences and label variants. Preserve legitimate exceptions. Re-export after corrections.
- [ ] Define financial treatment independently of category, then validate aggregate sheets and publication gates before integration with the financial agent.
- [ ] Keep the [hybrid experiment](HYBRID_CATEGORIZATION_PLAN.md) separate until explicitly resumed.

## Historical checkpoint, 31 December 2026

- [x] Implement the [current Phase 2.1 workflow](PHASE_2_1.md#current-categorization-workflow), including compact review, saved-category filtering, generic tag fallback and provisional merchant and transaction suggestions.
- [x] Verify the synthetic regression suite and read back a local comparison in memory. Keep the original ledger and category history unchanged.
- [ ] Finish human review of pending matches, suggestions and uncertain rows. Leave unknown purposes open where evidence is missing.
- [ ] Validate and retain a dated workbook after review. Check SBI counts, debit and credit sums, balance gaps and saved labels.
- [x] Reserve a local experiment branch directly from Phase 2 v2 without changing the current checkout.
- [ ] After Phase 2.1 review, follow the [hybrid experiment plan](HYBRID_CATEGORIZATION_PLAN.md). No personal model training or classifier comparison has started.

The entries below are chronological. Later updates supersede the earlier descriptions of refund inference and the review interface.

## Audit before implementation

* Gmail downloads allowed attachments with a message/part/name manifest. At audit time the default input was data/raw_statements. This identifies attachments, not identical bytes across downloads.
* The legacy master expects a single sheet from encrypted Email_Statement Excel files. Its extractor is byte-identical to excel_reader and lacks extract_sheet and validate_statement. The conflicts list is commented out. Date and daily sequence can conflate different movements, and float conversion loses exact-money guarantees. Do not run this path for new uploads.
* The categorizer uses static narration rules and produces categorized, monthly, review and overview sheets. It lacks personalized approval, rule versions and cross-source matching. The original CLI was subsequently retired in favor of grouped human review.
* Reuse openpyxl, existing local Python environment, provider-independent master column names and exact IDs where supplied. Isolate uploads from Gmail, credentials, existing files and private statements. No AutoGen changes.

## Milestones and acceptance

1. **Statement Manager** — multi-file upload, isolated owner and profile, SHA-256 duplicate guard, exact normalized records with provenance, mapping, error history, coverage and overlap checks. Exercise synthetic CSV, XLSX, text PDF and Streamlit. Require local redacted samples before claiming provider support.
2. **Reconciliation** — confirm bank ownership and statuses, prove exact matches, flag probable, ambiguous and unmatched cases, reconcile totals without double counting. Preserve original master.
3. **Instructions and initial categorization** — validated declarative proposals, scope preview and approval, versioned rules, deterministic precedence, unknowns and provisional coverage. Test conflicts and exceptions.
4. **Review Center** — resolve grouped and unusual items, corrections, exceptions, audit and undo. Test profile isolation and acknowledged unknowns.
5. **Dataset Builder** — gate on review and reconciliation, reconcile sheet totals with integer paise and publish versioned workbooks plus schema sidecars in data/analysis_ready. No new chatbot.


## Statement Manager result

Implemented and tested generic statement intake on the Phase 2.1 branch. All 34 synthetic tests passed. Provider-specific validation remains open pending local redacted examples. Stop here for review before reconciliation.


## Gmail storage follow-up

Move existing Gmail downloads into data/statement_manager/banks/sbi/gmail, preserve the manifest and leave manual files untouched. Completed with collision, rollback, repeat-run and mocked fetch tests. The previously identified SBI extraction issues remain open.


## Schema recognition follow-up

Verify opt-in persistence across restarts, reordering, scope isolation, changed headers, invalid rows and malformed model output. The manual import path must work without a model. Real provider adapter validation remains pending.


## UPI export follow-up

Implemented folder discovery and deterministic previews for four observed provider layouts. Verified synthetic import and local read-only previews. Pending BHIM and CRED samples, owner confirmation of payment profiles, and later reconciliation of held and overlapping events.

## SBI enrichment and review

Implemented the first SBI reconciliation milestone with rupee display, exact links, per-owner review decisions and a separate verified workbook. Remaining work includes validating real workbook compatibility and match coverage, richer account and identifier recognition, then personalized instructions and provisional categorization.

## Processed statement reuse

Completed provider-local PDF/HTML extraction and SQLite reuse for CSV/XLSX. Regression tests cover prior workbook recovery, changes, restarts, profile isolation and exclusion of generated files. Initial categorization remains a separate milestone.

## Adaptive document milestone

Completed the first iteration with a baseline, provider-independent structural inspection, local proposals, typed execution, approval and reuse, revisioned outputs and Statement Manager review. The mandatory imported-workbook requirement supersedes the earlier CSV/XLSX export policy. See ADAPTIVE_EXPERIMENT.md for live results and limitations. No changes to Android, Gmail, legacy SBI master generation or AutoGen.

Remaining limits include complex scans, free-form PDF boundaries, unsupported summaries and noisy model interpretation. Scanned document support has only simulated coverage. Categorization is a later milestone.

## Adaptive extraction follow-up

- [x] Audit unfamiliar Orbit CSV discovery, constrain title-based reuse and validate alternate signed interpretations against independent totals.
- [x] Exercise local discovery, saved layout reuse, SQLite and workbook agreement, and Streamlit sign confirmation. See ADAPTIVE_EXPERIMENT.md.
- [ ] Validate further real-world layouts with local review. Legacy SBI generation remains separate. Categorization is outside this milestone.

## Grouped human review

Implemented shared-reference evidence aggregation, source differences, per-owner human category decisions, correction and clearing, and Excel export. Retired the keyword categorizer. Reusable automatic rules remain outside this change.

## Example-assisted extraction and provisional category review

Implemented masked row context, provider tag preservation and recovery for recognized Paytm imports, provisional suggestions, grouped approval and hierarchical user labels. Review remains required. No automatic rule activation or cloud classification.

## Amount-based group review

Added a rupee threshold for selected payments, selectable equality handling and preview of both groups. Both labels use existing category events in one SQLite transaction. No standing rule is created.

## Payment details and refund matching

Prioritized Paytm Transaction Details in the review tables and groups. Added manual verification of UPI/REF credits, including partial refunds whose app reference differs from the original debit. Preserved the SBI master, one row per movement and user confirmation requirements.

## Human interpretation during category review

Supersedes the special refund matching path. Removed purpose-specific refund inference and added general evidence inspection with full SBI records, individual UPI source rows, overlap reasons and discrepancies. Contextual rows never create ledger links or suggestions.

## SBI narration visibility

Added filterable SBI narration columns, abbreviated code explanations, source inspection and enriched and unmatched worksheet exports. Reviewed the real master in memory. Synthetic tests cover leading zeros, wrapped text, unknown codes and preservation of original fields.
