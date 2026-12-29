# Local Ollama experiment

Run from the repository root with the project interpreter and adaptive_experiment.py. This explicit benchmark uses two artificial CSV layouts twice with different dates. It creates a new disposable owner database and separate artifacts under ignored data/adaptive_demo. BHIM is a test destination, not a claim about a real BHIM format. No private input is needed. The script simulates review using the fixture answer key. Unit tests mock Ollama.

## Recorded run

Loopback qwen2.5-coder:3b, temperature zero. Times below are measured milliseconds for proposal and validation, excluding approval and export. Tokens come from the Ollama response.

| Source | Calls | Input / output tokens | Model ms | Proposal ms | Correct date, direction and amount |
|---|---:|---:|---:|---:|---:|
| SBI April | 1 | 326 / 92 | 6849 | 6865 | 2/2 |
| SBI May | 0 | n/a | n/a | 11 | 2/2 |
| Synthetic UPI April | 1 | 337 / 96 | 8224 | 8233 | 2/2 |
| Synthetic UPI May | 0 | n/a | n/a | 11 | 2/2 |

The April bank layout had a shifted header, two sparse money columns and a balance. The approved plan required no mapping correction. Running balances and independent count and totals agreed. The lack of independent opening and closing balances kept validation limited.

The April UPI proposal mislabeled the document as bank and the recipient as notes. Its sign convention was correct on this run. A scripted reviewer supplied the expected UPI type and recipient mapping and reaffirmed the sign convention. Both names and zero-padded references were checked on both approved UPI imports. Both May statements reused the approved configurations. Every approved workbook was read back against SQLite.

All four fixtures independently reported two rows, INR 12.25 debit and INR 5.05 credit each. Reuse was 2/4 overall and 2/2 eligible follow-ups. Numeric failures were 0/4 in this run. One proposal required semantic correction affecting two records. Four approvals were scripted, with no live human decisions. These figures measure a tiny fixture set, not general accuracy.

## Negative results

An earlier live run reversed both UPI signs. The two printed debit and credit totals failed and blocked approval. Earlier prompt experiments also yielded incompatible split strategies and invalid mappings with qwen2.5-coder:3b and qwen3:4b. Constraining choices with masked value types helped. Even with zero temperature, results varied. The baseline automatic provider and alias paths found neither example. Fixed adapters remain preferable for supported layouts. Financial checks cannot verify semantic roles, so a reviewer still needs to inspect them.

## Final repeat after UI integration

The SBI trial consumed 326 input and 92 output tokens in 17,507 ms (17,524 ms including the proposal checks). Both records passed. The synthetic UPI trial consumed 337 input and 97 output tokens in 11,236 ms (11,245 ms including proposal checks). It again reversed the signs, labelled the recipient as notes and chose bank instead of UPI. The printed debit and credit comparisons both failed. A scripted fixture correction supplied the expected roles, type and direction. Both May proposals reused the approved versions in 12 ms each without a model call.

Before scripted corrections, 2/4 first-document rows had the correct date, direction and amount. One of two live proposals failed numeric validation. Across four documents including the two reuses, 6/8 rows were correct before correction and 8/8 after. All four workbooks were checked against SQLite. Reuse was 2/2 on eligible second imports. The two synthetic layouts demonstrate a workflow and cannot establish reliability on arbitrary real statements.
