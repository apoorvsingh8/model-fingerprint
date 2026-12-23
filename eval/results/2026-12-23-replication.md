# Equal-weight replication on SmolLM2

This exploratory follow-up used a new family and fresh prompts after the [first experiment](2026-12-23-study.md) failed. Both the equal-weight rule and probability alone identified two known checkpoints and rejected one unknown. The tokenizer baseline identified one known checkpoint. Adding behavior showed no measurable advantage over probability here.

| Signal | Top 1 before rejection | Correct and accepted / 2 | Accepted / 3 | Unknown rejected | ECE | Brier |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| tokenizer | 50.0% | 1 | 3 | False | 0.1667 | 0.2500 |
| probability | 100.0% | 2 | 2 | True | 0.1781 | 0.0951 |
| behavior | 100.0% | 0 | 0 | True | 0.1116 | 0.1995 |
| combined | 100.0% | 2 | 2 | True | 0.1724 | 0.0891 |

## What the result means

The two references were SmolLM2 135M Instruct and 360M base. The 1.7B Instruct checkpoint was absent from the gallery. One checkpoint counts as one target. All shared the runtime tokenizer. Uniform ties went to the first reference for the baseline. Top 3 includes both candidates by construction.

The two known targets exactly repeated all comparable probability rows (57 and 56 of 64) and all twelve answer bits. Missing rows prevented a complete replay. Probability and combined thresholds accepted only zero distance. The behavior threshold rejected every target. Exact matching can break after even small changes in serving conditions. Three observations cannot validate confidence estimates or establish reliable unknown rejection.

## Reproduction and safeguards

Training used the same Qwen development checkpoints as the first study and new questions. No Pythia observations entered training or scoring. We fixed equal weights on Jensen–Shannon divergence in bits and binary answer mismatch before collection. The training fit selected scale and rejection cutoff as in the first study. The winning candidate also needed a strict lead on at least three quarters of consecutive eight-prefix blocks. The same twelve behavior scores were used across blocks. This tests sensitivity to prefixes.

The [prefixes](../replication_prefixes.json) split 32 for development and 64 for testing. [Questions](../replication_questions.json) alternate groups of three by category, starting with development. We used separate local MLX launches for each reference and each pseudonymous target at temperature zero. The operator held the mapping. Predictions were saved before joining blind labels.

The runtime pretokenizer differed from the standalone tokenizer file on three test whitespace prefixes. We kept all three. For all 220 training and 380 test requests, the server checked prompt bytes and token IDs before generation. All five launches within each phase matched. We requested one token and five alternatives per prefix. We capped behavior answers at 64 tokens and counted length stops as incorrect (43 in training and zero in testing).

We omitted rows with excess mass above 1 + 1e-10 or no base alternatives. Nine training and 37 test rows were empty. We pooled unshared symbols into OTHER and required at least 1% shared mass in each distribution and at least half the original prompts. Known comparisons retained 51 prompts each and the unknown retained 47. Both known combined matches won eight of eight blocks. The unknown won five and also failed the distance cutoff.

ECE and Brier measure top correctness before rejection, including the unknown as incorrect. See [five and ten bin curves](2026-12-23-replication.json) and [revisions, measured distances and locked predictions](2026-12-23-replication-input.json). Run `python3 eval/run.py replication-study` to reproduce the report from those distances. This does not rerun inference.
