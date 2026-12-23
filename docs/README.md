# Documentation

[Get started](getting-started.md) with a working offline example, or [open the live guide](https://ai.apoorvsingh.com/identify/docs/). To build a local copy, run `./build.sh` from the repository root and serve `dist/` over HTTP.

## Choose a path

- [Release report](report.md) summarizes held-out results, failure cases and next steps.
- [How it works](how-it-works.md) traces the count comparison and optional follow-up tests.
- [Limitations](limitations.md) covers shared tokenizers, routing and uncertain results.
- [Privacy and security](privacy-and-security.md) explains which data leaves your device and what a saved baseline retains.
- [FAQ](faq.md) and [troubleshooting](troubleshooting.md) cover request costs, missing counts and provider errors.
- [Architecture](architecture.md) maps browser entry points, local workers, the CLI and the build.

## Verify or extend the tool

- [Scoring and calibration](scoring-and-calibration.md) and [evaluation](evaluation.md) explain thresholds, fitted rules, held-out results and reproducible checks.
- [Data formats](data-formats.md) covers recorded counts, evidence bundles, profile files and CSV exports.
- [Reference data](reference-data.md) and [adding models](adding-models.md) explain how to pin sources, verify hashes and compare new groups.
- [Research](research.md) connects the methods to the literature.
- [Development](development.md) covers setup, tests, builds and release checks.

## Run a comparison

See [Local CLI and drift checks](cli.md) to collect, compare and export two runs.

See [Signal profiles](cli.md#compare-signal-profiles) to compare a target with two compatible references using token probabilities and answer checks.

See [Adaptive Python](adaptive.md) for early stopping, report replay and the measured cost comparison.

See [Compare chat templates](chat-templates.md) for a separate test of conversation formatting, tool definitions and assistant continuations. The [paired evaluation](../eval/results/2026-12-23-templates.md) compares controlled and public results.

See [Extended tokenizer references](extended.md) for the offline marker comparison and its limits. The [four-checkpoint study](paired-study.md) shows what the extra calls resolved in a held-out comparison.

See [Tokenizer playground](playground.md) to compare three tokenizers locally without a model endpoint.

See [Compare models and trace declared parents](model-comparison.md) for vocabulary overlap, template counts and model card evidence.

## Script settings

| Setting | What to provide |
| --- | --- |
| `BASE_URL` | The API base URL ending in `/v1` |
| `MODEL` | A model identifier accepted by the configured endpoint |
| `API_KEY` | Your API key, or leave it unset to use the hidden prompt |

For a fixed comparison, generate a Bash or Python script in the app, review it, and run it locally. The script makes 13 API calls, covering one baseline and 12 probes. Paste the complete line beginning with `IDENTIFY v1` into the app. The browser scores only the counts.

## Troubleshooting

- **The endpoint rejects a request.** Check the `/v1` suffix, the model identifier, and whether the key has access to that model.
- **The app cannot read the result.** Copy the entire `IDENTIFY v1` or `IDENTIFY v2` line from a completed run. Exclude shell prompts, surrounding logs, and code fences.
- **Several results look similar.** Models may share a tokenizer. Review the [interpretation limits](../research/INDEX.md) before drawing conclusions.

See [Custom references](custom-references.md) to compare your own token counts and export a reusable profile. See the [project overview](../README.md) for build and test commands.

See [Offline evaluation](evaluation.md) to test a reference against labeled cases.

See [Accessibility and page weight](accessibility.md) for the local browser audit and its limits.

## Signal methods

- [Tokenizer fingerprinting](signals/tokenizer.md) works through all 12 deltas in a saved set.
- [Extended vocabulary](signals/extended-vocabulary.md) explains marker controls and when they narrow the candidate list.
- [Conversation templates](signals/chat-template.md) separates fixed offsets from changes in message structure.
- [Probability](signals/probability.md) works through next-token distances on shared alternatives.
- [Behavior](signals/behavioural.md) distinguishes agreement on answers from agreement on checks.
- [Performance](signals/performance.md) explains why timing gets zero weight.
