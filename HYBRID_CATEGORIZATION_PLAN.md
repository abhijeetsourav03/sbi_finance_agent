# Phase 2.2 experiment: personalized transaction categorization

**Deferred until Phase 2.1 review is complete.** This is a research plan. No new model has been installed, trained or benchmarked for this experiment.

## Branch and data boundary

| Item | State |
|---|---|
| Current work | `feature/phase-2.1-transaction-categorization` |
| Reserved local branch | `feature/phase-2.2-hybrid-categorization` |
| Exact starting point | `feature/phase-2-statement-extraction-v2` at `815f31a9d3fff5b4e42150942a3db06cf9b144b2` |
| Baseline reference | [Phase 2.1 categorization workflow](PHASE_2_1.md#current-categorization-workflow) |

The new branch points directly to Phase 2 v2. That tree contains the old transaction categorizer and lacks the Phase 2.1 Statement Manager, tests and this plan. Read this note from Phase 2.1 when resuming. Preserve the Phase 2.1 work before any checkout. Git branches do not isolate ignored files. Use a separate experiment directory and a read-only snapshot. Never run the older builder against the live workspace.

## Question

Can a local classifier reduce manual review on unfamiliar parties while preserving the user's categories, uncertain decisions, financial totals and privacy? Measure it against the current app before changing production behavior.

## Entry checklist

- [ ] Finish reviewing Phase 2.1 suggestions and document unresolved cases. Keep genuinely unknown purposes unassigned.
- [ ] Validate the final enriched workbook against SBI. Record the baseline revision, input selection, model versions and label policy locally. Freeze the same inputs for every method.
- [ ] Use synthetic examples first. If approved for personal evaluation, use only the owner's verified decisions and a separate ignored workspace. Exclude raw data, learned models, embeddings, caches and private evaluation outputs from Git.
- [ ] Recheck model availability, licensing, resource needs and local runtime compatibility before installing anything. No remote inference, uploads or automatic model downloads.

## Comparison design

| Run | Method | What it tests |
|---|---|---|
| A | Phase 2.1 rules, provider tags and catalogs | Current deterministic baseline |
| B | Approved merchant memory, conservative RapidFuzz similarity and character TF-IDF with logistic regression | Whether owner-specific examples resolve spelling variants and abbreviated narrations |
| C | A local pretrained Indian transaction classifier | Whether bank-specific training generalizes to new merchants |
| D | Existing local Qwen model | Incremental value of name interpretation, latency and abstention |
| E | Hybrid | Use trusted decisions first, then deterministic signals, personalized prediction and a local model only for unresolved examples |

Start with a small offline evaluator. Use one row per SBI movement. Keep the reconciliation result fixed. Read linked merchant, party, direction, narration, payment notes, tag and MCC only where available. Keep transaction IDs for audit and joins. Exclude human labels, suggestion columns and derived category evidence from model inputs. Treat text as untrusted data. Preserve integer paise and avoid generating amounts or inferring income from credits.

Build training labels from the latest applicable approval per movement. Exclude cleared decisions and separate generic labels from specific ground truth. Keep owners isolated. Evaluate both a chronological holdout and a holdout of entire merchant families, including aliases. Rebuild approved-example memory, aliases learned from corrections, text vocabulary and model weights using training rows only. Mask held-out labels before running the baseline. Tune abstention thresholds on validation data. Do not use the test set to select thresholds.

Report exact label agreement, macro-F1 by category, accuracy among suggested rows, coverage, wrong suggestions, abstentions, and review workload. Include unseen-merchant results separately. Record local model calls, latency, available token counts and manual interventions. Report sparse categories and sample sizes. A higher suggestion count alone is insufficient.

## Promotion criteria

Require reproducible improvement over the baseline on unseen merchants at an agreed error tolerance. Check high-impact errors separately, especially transfers, reimbursements, borrowing, investments and credits. Verify identical SBI row counts, balances and directional totals, unchanged match decisions and no writes to production history. Predictions remain provisional until approved. If results are inconclusive, keep the existing workflow and document the limitations.

## Candidates from the earlier research

- [Indian Transaction Classifier](https://github.com/The-Great-One/indian-txn-classifier) and [model card](https://huggingface.co/SahilGoel/indian-txn-classifier) for an India-focused classifier.
- [UPI transaction categoriser](https://huggingface.co/rc-mathew/upi-transaction-categoriser-qwen2.5-1.5b) for a second local candidate.
- [FafyCat](https://github.com/davidchris/fafycat) for ideas on learning from reviewed labels.
- [MCC codes](https://github.com/greggles/mcc-codes) for supplementary lookup where a source actually supplies a code.

These are evaluation candidates. Results reported by other projects do not establish performance on this ledger.
