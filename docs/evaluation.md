# Offline evaluation

Use this harness to measure group identification on labeled examples. The browser does not load the harness or its results. Run the synthetic suite from the repository root with `python3 -B -m unittest discover -s eval`. It uses local fixtures and requires no model downloads.

## Reproduce both studies in one command

From the repository root with Python 3.11 or later, run

```sh
python3 eval/replay_reports.py
```

The [replay checker](../eval/replay_reports.py) copies the lab code and the two measured input files into a temporary directory, rebuilds both reports and checks their Markdown and JSON bytes against the originals. This verifies the analysis without downloading models, calling endpoints or overwriting reports.

### Held-out results

Each study tested two known checkpoints and one unseen checkpoint. The middle columns count correct accepted matches among the two known checkpoints and show what happened to the unseen checkpoint. Expected calibration error (ECE) uses the top prediction before rejection on all three cases. The unknown counts as an incorrect prediction. A lower ECE can coexist with more abstentions.

| Study | Signal | Correct known / 2 | Unknown | ECE |
| --- | --- | ---: | --- | ---: |
| [First transfer](../eval/results/2026-12-23-study.md) | Probability | 2 | Rejected | 0.3333 |
| [First transfer](../eval/results/2026-12-23-study.md) | Behavior | 0 | Rejected | 0.1667 |
| [First transfer](../eval/results/2026-12-23-study.md) | Combined | 0 | Rejected | 0.1667 |
| [First transfer](../eval/results/2026-12-23-study.md) | Tokenizer | 1 | Accepted | 0.1667 |
| [Replication](../eval/results/2026-12-23-replication.md) | Tokenizer | 1 | Accepted | 0.1667 |
| [Replication](../eval/results/2026-12-23-replication.md) | Probability | 2 | Rejected | 0.1781 |
| [Replication](../eval/results/2026-12-23-replication.md) | Behavior | 0 | Rejected | 0.1116 |
| [Replication](../eval/results/2026-12-23-replication.md) | Combined | 2 | Rejected | 0.1724 |

The [first combined rule](../eval/results/2026-12-23-study.md) relied on behavior alone after fitting. It rejected both known targets. The [follow-up](../eval/results/2026-12-23-replication.md) fixed equal weights before testing on a different family. Its two known targets repeated every comparable probability row exactly. The fitted threshold required zero distance. Neither study estimates reliability on a changing remote service. [Timing](../eval/results/2026-12-23-timing.md) was tested separately for repeatability and received zero weight.

## Freeze a plan before collecting counts

Choose a tuning split for development and a separate blind split for final evaluation. Include known groups and unknown controls in each. Keep related checkpoints together. Verify lineage and group membership independently, including whether an unknown control could share a known tokenizer. Keep the answer key with the evaluator.

```sh
python3 eval/run.py freeze-verified plan.json reference.json manifest.json sources.json report.json
```

Record the printed SHA-256 separately. Keep all five files unchanged. For synthetic fixtures only, use `freeze plan.json reference.json manifest.json` in place of the verified subcommand and its arguments.

- The plan is a JSON array. Give each run a unique opaque `alias`, a `checkpoint`, a `split` of `tune` or `blind`, a `truth` of a group name or JSON null, and a `set` of 12 indices in reference order. Record opaque `model_id`, `system` and `template` identifiers, a `quantization` string, a nonnegative `repeat` number and a nonempty `sampling` object of positive numbers. Temperature may be zero.
- Verified cases also require `source_repo`, `lineage`, `tokenizer_lineage`, `provenance` set to `verified`, and `compatible_members`. Use zero-based indices into the group's alphabetically sorted repository names. Use an empty array for unknown controls.
- The reference supplies `prefix`, `suffix`, `probes`, `sets` and `groups`. Each group has a unique name, expected delta values and, for verified cases, a models list. The controlled report binds to the reference via `reference_sha256` or matching revision. Include `reference_revision` for a versioned reference.
- Supply a sources array with each repository's `repo`, 40-digit hexadecimal commit `revision` and a `files` object mapping relative paths to SHA-256 digests. The harness validates metadata and hashes the supplied documents. Independently check the source bytes and the correctness of the declared relationships. See [the freeze tests](../eval/test_freeze.py) for fixtures.

## Collect and account for requests

For each case, send the prefix immediately followed by the suffix, then insert each of the 12 probes between them in turn. Use fresh conversations. Save the prompt token count for each request. Keep prompts, credentials and response text out of prediction files.

The optional Python helper `collect.collect(port, reference, scheduled, audit=callback)` in [collect.py](../eval/collect.py) targets an authorized loopback chat server. It expects three distinct aliases and uses only the first set in an array of reference sets. Check that the frozen plan matches that set and the helper's fixed settings, including the default model alias, zero temperature and one output token. It stops on the first error without retries and returns no partial batch. The callback receives aggregate attempt, send, receive and validation counts plus the stage, reason and request ordinal. An attempted request need not have reached the server.

For records with a `routes` field, [accounting.py](../eval/accounting.py) provides `summarize(rows, scheduled)`. Use an empty object for ordinary runs or supply both chat and raw observations as shown in [the accounting tests](../eval/test_accounting.py). It checks recorded request totals and counts invalid samples, rejections and quarantined runs separately. Missing runs remain visible. Attempts from an aborted batch require a separate audit log.

## Replay a complete split

Create one JSON object per line in predictions.jsonl. For example, an abstaining auxiliary signal might produce this synthetic row.

```json
{"alias":"case01","counts":[4,5,6,7,8,9,5,6,7,8,9,5,6],"requests":13,"signals":{"extra":[]}}
```

Include total request attempts. Use the same signal names in every row, each with an ordered array of distinct group names. Omit signals entirely for a baseline run. Freeze all thresholds and predictors before blind collection.

```sh
python3 eval/run.py replay manifest.json "$PIN" reference.json tune predictions.jsonl results
```

Set PIN to the saved digest. Repeat with `blind` and its own predictions. Replay rejects missing or duplicated aliases. Never fill gaps with artificial abstentions. The timestamped JSON and Markdown reports cover only the selected split.

The tokenizer ranks groups by exact delta matches, breaking ties by total absolute error and then reference order. It abstains below nine matches. Combined rankings sum reciprocal ranks across participating signals. A tie broken by order provides no evidence for distinguishing individual models.

Top-1 and top-3 count an abstention as correct for an unknown case. Unknown correctness uses only unknown cases as its denominator. Optional `confidence` values estimate the probability that each signal's first decision is correct, including abstentions. Expected calibration error uses ten equal-width bins and only supplied probabilities. Check the calibrated case count in JSON. Repeated measurements increase the row count without increasing the number of independent checkpoints.

## Comparing two runs

Use `compare(cases, split, baseline, candidate, groups)` in [paired.py](../eval/paired.py) after verifying the frozen manifest and reference. Pass the full case list and a list of group names. Each arm uses accounting records with an additional `ranking` array. Baseline rows must have empty routes. Both arms must use identical ordinary counts for each shared alias. See [synthetic examples](../eval/test_paired.py).

Accounting covers every submitted row in each arm. Accuracy and mean request cost use only aliases present in both arms. Read the missing counts and complete checkpoint count first. A missing difficult case can inflate a paired score. An undefined ratio appears as null. When both arms replay the same measurements, their request costs describe separate strategies. Adding those costs would double-count shared requests.

The review flag requires complete blind coverage, known and unknown cases, no invalid or quarantined measurements and no individual top-1 losses. Improvements elsewhere cannot cancel a loss. The flag does not verify the source of a ranking, prove that every intended panel ran, measure member-level resolution or authorize a release.

## Checking three repeats per checkpoint

Use `summarize_classes(cases, split, baseline, candidate, groups)` from [classes.py](../eval/classes.py) with the same inputs as the paired comparison. Each checkpoint in the selected split must have exactly three scheduled aliases with repeat numbers 0, 1 and 2.

Read the known and unknown tables separately. For known checkpoints, a correct decision ranks the labeled group first. For unknown checkpoints, a correct decision abstains. Each repeat records the transition from baseline correctness to candidate correctness. If either observation is absent, the transition is missing. Only complete pairs contribute to correct counts. Only fully paired checkpoints contribute to three-of-three correctness and first-decision consistency. A system can make the same wrong decision three times.

These totals describe the selected checkpoints. Repeats test consistency. They do not add independent examples. See [the synthetic examples](../eval/test_classes.py) for how to represent omitted measurements and abstentions.

## Validating a local chat response

The standalone [MLX response validator](../eval/mlx_schema.py) checks a single nonstreaming JSON response body for an isolated lab adapter. It does not make requests. The existing collector and browser keep their original behavior.

Call `validate(body)` with UTF-8 bytes after independently checking transport success, headers and body completeness. It returns the prompt token count and either `text` or `empty`. The default rejects a null response. A new study can preregister `validate(body, mode="count-v1")` for every request if its pinned adapter serializes missing generated text as explicit JSON null. The additional result category `null` means that text was unavailable. It provides no evidence of successful text generation.

The validator expects the local model alias `default_model`, one assistant choice, a finish reason of `stop` or `length`, at most one completion token and internally consistent usage totals. It rejects absent content, tool or refusal fields, log probabilities, unknown fields and malformed JSON. See [the schema tests](../eval/test_mlx_schema.py) for the exact envelope and boundaries.

Choose the mode before collecting any observations. Record nulls and rejected attempts separately. Keep incomplete vectors out of scoring and retain their scheduled counts in coverage reports. Never switch modes to rescue a failed run.

## Reproduce the shared-tokenizer studies

Run these commands from the repository root with Python 3.11 or later.

```sh
python3 eval/run.py paired-study
python3 eval/run.py replication-study
```

These commands regenerate dated reports from measured distances, not fresh inference. The [first transfer](../eval/results/2026-12-23-study.md) selected a behavior-only model and failed on the held-out family. The [separate replication](../eval/results/2026-12-23-replication.md) froze equal weights before measurement and applied a block vote. It matched both known checkpoints and rejected one unknown, tying probability alone. See the [first calibration bins](../eval/results/2026-12-23-study.json), [replication bins](../eval/results/2026-12-23-replication.json), [timing study](../eval/results/2026-12-23-timing.md), [probability methodology](../research/confidence-protocol.md) and [behavioral methods](../research/behavior.md).

The [chat command](cli.md#compare-signal-profiles) measures similarity under a different protocol. The laboratory results do not calibrate it.
